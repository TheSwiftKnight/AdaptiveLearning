"""Run deterministic candidate search using a single outer training partition."""

from dataclasses import replace
from math import prod
from typing import NamedTuple

import numpy as np
from ..data.group_kfold import ALGORITHM, PortableGroupKFold

from ..data.ingest import fingerprint
from ..evaluation.metrics import additive_scores
from ..models.config import UINT32
from ..models.inputs import TrainingInputs, probabilities, project_model_inputs, targets
from .config import SEARCH_FAMILY_OFFSETS


SCORE_KEYS = {"sequential_brier": "brier_score", "sequential_log_loss": "log_loss"}


def parameter_candidates(policy, family):
    """Sample indices from the product without materializing a potentially large grid."""
    dimensions = tuple(sorted(policy.spaces[family].items()))
    size = prod(len(values) for _, values in dimensions)
    budget = policy.max_trials_per_feature_set
    if policy.strategy == "grid" and size > budget:
        raise ValueError(f"Grid for {family} exceeds max_trials_per_feature_set")
    if size <= budget:
        indices = range(size)
    else:
        seed = (policy.seed + SEARCH_FAMILY_OFFSETS[family]) % UINT32
        rng = np.random.Generator(np.random.PCG64(seed))
        indices = sorted(map(int, rng.choice(size, size=budget, replace=False, shuffle=False)))
    result = []
    for index in indices:
        parameters = {}
        for name, values in reversed(dimensions):
            index, offset = divmod(index, len(values))
            parameters[name] = values[offset]
        result.append(dict(sorted(parameters.items())))
    return tuple(result)


class InnerPartition(NamedTuple):
    train: np.ndarray
    validation: np.ndarray


def inner_partitions(records, count):
    groups = tuple(row["child_id"] for row in records)
    if len(set(groups)) < count:
        raise ValueError(f"Outer train has fewer than {count} children for inner GroupKFold")
    cover = np.zeros(len(records), dtype=int)
    assignments, partitions = {}, []
    splitter = PortableGroupKFold(n_splits=count)
    for fold, (train, validation) in enumerate(splitter.split(range(len(records)), groups=groups)):
        train_children = {groups[index] for index in train}
        validation_children = {groups[index] for index in validation}
        if (train_children & validation_children
                or not np.array_equal(np.sort(np.concatenate((train, validation))), np.arange(len(records)))):
            raise ValueError("Inner GroupKFold isolation failure")
        for child in validation_children:
            if child in assignments:
                raise ValueError("Child is assigned to multiple inner validation folds")
            assignments[child] = fold
        cover[validation] += 1
        partitions.append(InnerPartition(train, validation))
    if not np.all(cover == 1) or assignments.keys() != set(groups):
        raise ValueError("Inner GroupKFold coverage failure")
    binding = {
        "algorithm": ALGORITHM,
        "outer_train_fingerprint": fingerprint(records),
        "child_assignments": [{"child_id": child, "validation_fold": fold}
                              for child, fold in sorted(assignments.items())],
        "response_assignments": [{"session_id": row["session_id"], "seq_num": row["seq_num"],
                                  "child_id": row["child_id"],
                                  "validation_fold": assignments[row["child_id"]]}
                                 for row in records],
    }
    return tuple(partitions), binding


def projection_spec(spec, projection):
    if projection is None:
        return spec

    def project(records):
        return np.asarray([projection.project(row["features"]) for row in records], dtype=np.float64).reshape(
            len(records), len(projection.names),
        )

    return replace(spec, record_projection=project)


def fit_model(spec, configuration, seed, inputs, projection, rounds):
    extra = {} if projection is None else {"ordered_features": projection.names}
    model = spec.factory(configuration, seed, **extra)
    diagnostics = model.fit(inputs) if rounds is None else model.fit_fixed_rounds(inputs, rounds=rounds)
    return model, diagnostics


def candidate_configuration(training, model_id, parameters):
    configuration = training.document()
    estimator = configuration["model_settings"][model_id]["estimator"]
    # XGBoost rounds travel through the existing fixed-round fitting path.
    estimator.update({key: value for key, value in parameters.items()
                      if key != "n_estimators" or not model_id.startswith("xgboost_")})
    rounds = parameters.get("n_estimators") if model_id.startswith("xgboost_") else None
    return configuration, rounds


def _measures(labels, predictions):
    return {name: float(values.mean()) for name, values in additive_scores(labels, predictions).items()
            if name in SCORE_KEYS.values()}


def select_candidate(spec, config, outer_fold, records, partitions, parameter_grid, record, progress):
    """Fit and score using only the supplied outer train records and inner indices."""
    policy = config.tuning
    labels = targets(records)
    groups = np.asarray([row["child_id"] for row in records], dtype=object)
    best = None
    for projection in config.feature_sets[spec.model_id]:
        matrix = project_model_inputs(projection_spec(spec, projection), records)
        for parameters in parameter_grid:
            candidate = {"feature_names": list(projection.names), "parameters": parameters}
            candidate_id = fingerprint(candidate)
            configuration, rounds = candidate_configuration(config.training, spec.model_id, parameters)
            predictions = np.empty(len(records), dtype=np.float64)
            fold_scores = []
            for inner_fold, (train, validation) in enumerate(partitions):
                seed = (policy.seed + outer_fold + inner_fold + 1) % UINT32
                context = {"outer_fold": outer_fold, "model_id": spec.model_id, "candidate_id": candidate_id,
                           "inner_fold": inner_fold, "seed": seed}
                progress.start("inner_fit", **context, **candidate)
                inputs = TrainingInputs(matrix[train], labels[train], tuple(groups[train]), inner_fold)
                model, diagnostics = fit_model(spec, configuration, seed, inputs, projection, rounds)
                progress.finish(fit=True)
                progress.start("inner_score", **context, **candidate)
                predictions[validation] = probabilities(model.predict(matrix[validation]), len(validation))
                fold_scores.append({
                    "inner_fold": inner_fold, "seed": seed, "validation_response_count": len(validation),
                    "train_response_count": len(train), "train_child_count": len(set(groups[train])),
                    "validation_child_count": len(set(groups[validation])),
                    "metrics": _measures(labels[validation], predictions[validation]),
                    "warnings": diagnostics.get("warnings", []),
                })
                progress.finish()
            progress.start("candidate_score", outer_fold=outer_fold, model_id=spec.model_id,
                           candidate_id=candidate_id, **candidate)
            metrics = _measures(labels, predictions)
            score = metrics[SCORE_KEYS[policy.primary_metric]]
            key = policy.rank_key(score, projection.names, parameters)
            result = {**candidate, "candidate_id": candidate_id, "score": score, "pooled_metrics": metrics,
                      "response_count": len(labels), "inner_folds": fold_scores}
            record(result)
            if best is None or key < best[0]:
                best = (key, result)
            progress.finish()
    if best is None:
        raise ValueError(f"No candidates for {spec.model_id}")
    return best[1]
