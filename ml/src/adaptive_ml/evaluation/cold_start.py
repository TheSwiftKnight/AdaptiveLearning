"""Predict the same held-out targets with three fixed same-session prefixes."""

from collections import defaultdict
from math import isfinite

from ..data.ingest import EXPECTED_SEQ
from ..features.artifacts import response_key
from ..features.build import CandidateQuestion, ChildProfile, PriorResponse, SessionContext, build_one
from ..models.artifacts import load_fold_model
from ..models.inputs import probabilities, probability, project_model_inputs
from ..models.irt import MODEL_ID as IRT_MODEL_ID
from ..models.irt import Observation, project_candidates
from ..models.registry import REGISTRY
from .config import COLD_START_K, COLD_START_SEQUENCES
from .sequential import scoped_metrics


STATIC_MODELS = ("per_level_mean", "xgboost_static")


def _frozen_inputs(records, k, include_irt):
    sessions = defaultdict(list)
    for record in records:
        sessions[record["session_id"]].append(record)
    targets, features, irt_inputs = [], [], []
    for session in sessions.values():
        ordered = sorted(session, key=lambda row: row["seq_num"])
        if [row["seq_num"] for row in ordered] != sorted(EXPECTED_SEQ):
            raise ValueError("Cold-start requires a complete held-out session")

        def question(row):
            values = row["features"]
            context = SessionContext(row["session_id"], row["child_id"], row["bank_version"], 1, "R1")
            return CandidateQuestion(context, row["question_id"], values["question_difficulty"],
                                     row["question_type"], values["n_options"], row["seq_num"])

        prefix = ordered[:k]
        history = tuple(PriorResponse(question(row), row["target"]["is_correct"], **row["observation"])
                        for row in prefix)
        candidates = [row for row in ordered if row["seq_num"] in COLD_START_SEQUENCES]
        for row in candidates:
            candidate = question(row)
            profile = ChildProfile(candidate.context, row["features"]["age_month"])
            features.append({"features": build_one(profile, history, candidate, mode="frozen_prefix")})
        if include_irt:
            irt_history = tuple(Observation(item, row["target"]["is_correct"])
                                for item, row in zip(project_candidates(prefix), prefix, strict=True))
            irt_inputs.extend((candidate, irt_history) for candidate in project_candidates(candidates))
        targets.extend(candidates)
    return targets, features, irt_inputs


def _predict_fold(inputs, training_dir, fold_id, load_model=None):
    partition = inputs.split.get_fold(fold_id)
    manifest = inputs.manifest
    models = {
        model_id: load_model(model_id, fold_id) if load_model is not None else (
            load_fold_model(training_dir, model_id, fold_id,
                                  expected_dataset=manifest["feature_dataset_fingerprint"],
                                  expected_split=manifest["split_fingerprint"]), REGISTRY[model_id])
        for model_id in inputs.models
    }
    for k in COLD_START_K:
        targets, features, irt_inputs = _frozen_inputs(partition.test_records, k, IRT_MODEL_ID in models)
        for model_id, (model, spec) in models.items():
            if model_id == IRT_MODEL_ID:
                values, diagnostics = zip(*(model.predict(candidate, history)
                                            for candidate, history in irt_inputs), strict=True)
            else:
                values = model.predict(project_model_inputs(spec, features))
                diagnostics = ({"theta_before": None, "se_before": None},) * len(targets)
            for row, value, ability in zip(targets, probabilities(values, len(targets)), diagnostics, strict=True):
                yield {
                    "scenario": "cold-start", "k": k, "model_id": model_id, "fold_id": fold_id,
                    "session_id": row["session_id"], "seq_num": row["seq_num"], "child_id": row["child_id"],
                    "level": row["features"]["question_difficulty"], "y_true": int(row["target"]["is_correct"]),
                    "p_predicted": value, **ability,
                }


def _validate_predictions(rows, responses, models):
    expected = {(row.session_id, row.seq_num): (row.fold_id, row.child_id, row.level, row.label)
                for row in responses}
    indexed = {(k, model): {} for k in COLD_START_K for model in models}
    for row in rows:
        k, model = row["k"], row["model_id"]
        group = indexed.get((k, model))
        key = response_key(row)
        if group is None or row["scenario"] != "cold-start" or key not in expected or key in group:
            raise ValueError("Unexpected or duplicate cold-start prediction key")
        if (row["fold_id"], row["child_id"], row["level"], row["y_true"]) != expected[key]:
            raise ValueError("Cold-start prediction must match the held-out fold, child, level and label")
        theta, se = row["theta_before"], row["se_before"]
        if model == IRT_MODEL_ID:
            if not all(type(value) in (int, float) and isfinite(value) for value in (theta, se)) or se < 0:
                raise ValueError("Invalid cold-start IRT ability")
            if k == 0 and (theta, se) != (0.0, 1.0):
                raise ValueError("Empty cold-start IRT history must use the prior")
        elif (theta, se) != (None, None):
            raise ValueError("Unexpected cold-start ability for a non-IRT model")
        group[key] = probability(row["p_predicted"])

    if any(group.keys() != expected.keys() for group in indexed.values()):
        raise ValueError("Incomplete cold-start prediction coverage")
    for model in set(STATIC_MODELS).intersection(models):
        if any(indexed[k, model] != indexed[0, model] for k in COLD_START_K[1:]):
            raise ValueError(f"{model}: cold-start probabilities changed across prefixes")
    return {k: {model: tuple(indexed[k, model][key] for key in expected) for model in models}
            for k in COLD_START_K}


def cold_start_tables(inputs, training_dir, *, load_model=None):
    fold_count = inputs.training_report["run"]["actual_fold_count"]
    responses = tuple(row for row in inputs.responses if row.seq_num in COLD_START_SEQUENCES)
    predictions = [row for fold_id in range(fold_count)
                   for row in _predict_fold(inputs, training_dir, fold_id, load_model)]
    aligned = _validate_predictions(predictions, responses, inputs.models)
    metrics = []
    for k, by_model in aligned.items():
        scoped, _, _, _ = scoped_metrics(responses, by_model, fold_count, k=k)
        metrics.extend(scoped)
    return {"cold_start_predictions.jsonl": predictions, "cold_start_metrics.jsonl": metrics}, responses, aligned
