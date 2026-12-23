"""Train and atomically publish the six-model T10 Nested Group CV run."""

import os
from collections import Counter
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter

import numpy as np

from ..data.ingest import canonical, fingerprint
from ..data.split import load_splits
from ..models.artifacts import oof_fingerprint, publish_directory, raw_sha256, write_json, write_jsonl
from ..models.config import UINT32, validate_config, validate_eligibility
from ..models.inputs import TrainingInputs, project_model_inputs, target_value, targets
from ..models.registry import REGISTRY, package_versions
from ..models.train import _environment, _predict_fold, validate_oof
from .artifacts import ARTIFACT_VERSION, _load_bound_fold, fold_directory, fold_fingerprint, run_fingerprint
from .config import TABULAR_MODELS, ExperimentConfig
from .features import FeatureProjection
from .search import (candidate_configuration, fit_model, inner_partitions, parameter_candidates,
                     projection_spec, select_candidate)


def _append(path, row):
    with path.open("ab") as stream:
        stream.write(canonical(row) + b"\n")


class _Progress:
    def __init__(self, stage, callback):
        self.stage = stage
        self.callback = callback
        self.started = self.phase_started = perf_counter()
        self.work = {"phase": "preflight"}
        self.completed_fits = 0
        self.planned_fits = None
        self.seconds = Counter()
        self.completed = Counter()

    def start(self, phase, **details):
        self.phase_started = perf_counter()
        self.work = {"phase": phase, **details}

    def finish(self, *, fit=False):
        elapsed = perf_counter() - self.phase_started
        phase = self.work["phase"]
        self.seconds[phase] += elapsed
        self.completed[phase] += 1
        self.completed_fits += int(fit)
        event = {**self.work, "status": "completed", "elapsed_seconds": elapsed,
                 "run_elapsed_seconds": perf_counter() - self.started,
                 "completed_fits": self.completed_fits, "planned_fits": self.planned_fits}
        _append(self.stage / "progress.jsonl", event)
        if self.callback is not None:
            self.callback(event)

    def fail(self, error):
        event = {**self.work, "status": "failed", "elapsed_seconds": perf_counter() - self.phase_started,
                 "run_elapsed_seconds": perf_counter() - self.started, "completed_fits": self.completed_fits,
                 "planned_fits": self.planned_fits, "error_type": type(error).__name__, "error": str(error)}
        write_json(self.stage / "failure.json", event)
        _append(self.stage / "progress.jsonl", event)

    def cost(self):
        return {"planned_fits": self.planned_fits, "completed_fits": self.completed_fits,
                "completed_operations": dict(self.completed), "seconds_by_phase": dict(self.seconds),
                "elapsed_seconds": perf_counter() - self.started}


def _fit_outer(stage, spec, partition, config, fold, bindings, inner_id, packages, selection, progress):
    model_id = spec.model_id
    projection = None
    rounds = None
    if selection is None:
        configuration = config.training.document()
        seed = config.training.fold_seed(fold)
    else:
        projection = FeatureProjection(tuple(selection["feature_names"]))
        configuration, rounds = candidate_configuration(config.training, model_id, selection["parameters"])
        seed = (config.tuning.seed + fold) % UINT32
    fitted_spec = projection_spec(spec, projection)
    train, test, train_children, test_children = partition
    progress.start("outer_refit", outer_fold=fold, model_id=model_id, seed=seed)
    inputs = TrainingInputs(project_model_inputs(fitted_spec, train), targets(train),
                            tuple(row["child_id"] for row in train), fold)
    model, diagnostics = fit_model(spec, configuration, seed, inputs, projection, rounds)
    progress.finish(fit=True)
    progress.start("outer_predict", outer_fold=fold, model_id=model_id)
    values, abilities, replay = _predict_fold(model, fitted_spec, test)
    diagnostics.update(replay)
    rows = [
        {"model_id": model_id, "fold_id": fold, "session_id": row["session_id"], "seq_num": row["seq_num"],
         "child_id": row["child_id"], "y_true": target_value(row), "p_predicted": value}
        for row, value in zip(test, values, strict=True)
    ]
    if abilities is not None:
        for row, ability in zip(rows, abilities, strict=True):
            row["diagnostics"] = ability
    progress.finish()

    progress.start("serialize", outer_fold=fold, model_id=model_id)
    prefix = fold_directory(model_id, fold)
    relative = f"{prefix}/{spec.codec.filename}"
    artifact = stage / relative
    spec.codec.save(model, artifact)
    search_path = stage / prefix / "search.jsonl"
    manifest = {
        "schema_version": ARTIFACT_VERSION, "model_id": model_id, "fold_id": fold, **bindings,
        "inner_split_fingerprint": inner_id, "input_contract": spec.input_contract,
        "ordered_feature_names": None if projection is None else list(projection.names),
        "selection": selection, "configuration": configuration, "seed": seed,
        "search_raw_sha256": None if selection is None else raw_sha256(search_path),
        "boosting_rounds": rounds, "serialization_format": spec.codec.format,
        "implementation_version": spec.implementation_version, "required_package_versions": packages,
        "train_child_count": len(train_children), "test_child_count": len(test_children),
        "train_response_count": len(train), "test_response_count": len(test),
        "training_diagnostics": diagnostics, "artifact_path": relative, "artifact_raw_sha256": raw_sha256(artifact),
    }
    manifest["fold_fingerprint"] = fold_fingerprint(manifest)
    write_json(stage / prefix / "fold_manifest.json", manifest)
    progress.finish()
    return rows, manifest["fold_fingerprint"]


def _check_reload(stage, split, config, run, predictions, progress):
    tolerances = config.training.document()["reload_atol"]
    checks = {}
    for model_id, rows in predictions.items():
        checks[model_id] = []
        offset = 0
        for fold in range(run["outer_fold_count"]):
            progress.start("reload", outer_fold=fold, model_id=model_id)
            records = split.get_fold(fold).test_records
            expected = rows[offset:offset + len(records)]
            restored = _load_bound_fold(stage, model_id, fold, run)
            values, ability, replay = restored.predict_records(records)
            atol = tolerances.get(model_id, tolerances["default"])
            differences = {"p_predicted": max(abs(value - row["p_predicted"])
                                              for value, row in zip(values, expected, strict=True))}
            if ability is not None:
                for key in ("theta_before", "se_before"):
                    differences[key] = max(abs(value[key] - row["diagnostics"][key])
                                           for value, row in zip(ability, expected, strict=True))
                if any(restored.manifest["training_diagnostics"][key] != value for key, value in replay.items()):
                    raise ValueError("Reloaded IRT sequential diagnostics differ")
            if not all(np.isfinite(value) and value <= atol for value in differences.values()):
                raise ValueError(f"Reloaded model differs from OOF: {differences}, tolerance {atol}")
            checks[model_id].append({"fold_id": fold, "max_abs_difference": differences, "absolute_tolerance": atol})
            offset += len(records)
            progress.finish()
    return checks


def _execute(stage, split, config, packages, progress):
    tuning = config.tuning
    models = tuple(sorted(REGISTRY))
    grids = {family: parameter_candidates(tuning, family) for family in sorted(set(TABULAR_MODELS.values()))}
    trials = {model: len(config.feature_sets[model]) * len(grids[family]) for model, family in TABULAR_MODELS.items()}
    fold_count = tuning.outer_folds
    progress.planned_fits = fold_count * (sum(trials.values()) * tuning.inner_folds + len(models))
    bindings = {
        "configuration_fingerprint": config.fingerprint,
        "feature_dataset_fingerprint": split.report["input_provenance"]["feature_dataset_fingerprint"],
        "split_fingerprint": split.report["fingerprints"]["split_fingerprint"],
    }
    progress.finish()
    (stage / "inner_splits").mkdir()
    predictions = {model: [] for model in models}
    model_fingerprints = {model: [] for model in models}
    inner_fingerprints = []

    # Validate every inner partition before spending time on candidate fits.
    inner_splits = []
    for fold in range(fold_count):
        progress.start("inner_split", outer_fold=fold)
        outer = split.get_fold(fold)
        parts, document = inner_partitions(outer.train_records, tuning.inner_folds)
        document.update(outer_fold=fold, split_fingerprint=bindings["split_fingerprint"],
                        configuration_fingerprint=bindings["configuration_fingerprint"])
        inner_fingerprints.append(fingerprint(document))
        write_json(stage / "inner_splits" / f"fold_{fold}.json", document)
        inner_splits.append(parts)
        progress.finish()

    for fold, parts in enumerate(inner_splits):
        outer = split.get_fold(fold)
        for model_id in models:
            spec = REGISTRY[model_id]
            prefix = stage / fold_directory(model_id, fold)
            prefix.mkdir(parents=True)
            selection = None
            if model_id in TABULAR_MODELS:
                def record(candidate):
                    _append(prefix / "search.jsonl", candidate)

                selection = select_candidate(spec, config, fold, outer.train_records, parts,
                                             grids[TABULAR_MODELS[model_id]], record, progress)
            rows, identity = _fit_outer(stage, spec, outer, config, fold, bindings, inner_fingerprints[fold],
                                        packages[model_id], selection, progress)
            predictions[model_id].extend(rows)
            model_fingerprints[model_id].append(identity)

    progress.start("oof_validation")
    validate_oof(predictions, split)
    for model_id, rows in predictions.items():
        write_jsonl(stage / model_id / "oof_predictions.jsonl", rows)
    write_json(stage / "experiment_config.json", config.document())
    run = {
        "schema_version": ARTIFACT_VERSION, "status": "completed", "purpose": config.training.purpose,
        "formal_research_eligible": config.training.purpose == "research", "mode": "tuned", "models": list(models),
        "outer_fold_count": fold_count, **bindings, "inner_split_fingerprints": inner_fingerprints,
        "fold_fingerprints": model_fingerprints,
        "oof_fingerprints": {model_id: oof_fingerprint(rows) for model_id, rows in predictions.items()},
        "artifact_raw_sha256": {path.relative_to(stage).as_posix(): raw_sha256(path)
                                for path in stage.rglob("*") if path.is_file() and path.name != "progress.jsonl"},
    }
    run["run_fingerprint"] = run_fingerprint(run)
    progress.finish()
    checks = _check_reload(stage, split, config, run, predictions, progress)
    if progress.completed_fits != progress.planned_fits:
        raise ValueError("Completed fit count differs from the search plan")
    report = {
        "run_fingerprint": run["run_fingerprint"], "inputs": split.report["input_provenance"],
        "input_artifact_raw_sha256": {"features": split.feature_raw_sha256, "folds": split.fold_raw_sha256},
        "candidates_per_outer_fold": trials, "cost": progress.cost(), "reload_checks": checks,
        "oof_counts": {model_id: len(rows) for model_id, rows in predictions.items()},
        "environment": _environment({name: value for model in packages.values() for name, value in model.items()}),
    }
    write_json(stage / "run_report.json", report)
    for relative in ("run_report.json", "progress.jsonl"):
        run["artifact_raw_sha256"][relative] = raw_sha256(stage / relative)
    write_json(stage / "manifest.json", run)
    return report


def run_nested_training(features_dir, folds_dir, config, out, *, progress=None):
    """Run Nested CV and publish a new verified directory.

    The optional progress callback receives completed operation events. A failed
    run retains its staging directory, partial search logs and failure.json.
    """
    if (type(config) is not ExperimentConfig or config.training.purpose != config.evaluation.purpose
            or set(config.training.models) != REGISTRY.keys()):
        raise ValueError("Nested training requires matching purposes and an experiment with all six models")
    validate_config(config.training, REGISTRY, test_run=False)
    features_dir, folds_dir = Path(features_dir).resolve(), Path(folds_dir).resolve()
    out = Path(out)
    out = out.parent.resolve() / out.name
    if os.path.lexists(out):
        raise ValueError("Output directory already exists")
    if any(out.is_relative_to(source) for source in (features_dir, folds_dir)):
        raise ValueError("Output directory must be outside the feature and fold directories")
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(mkdtemp(dir=out.parent, prefix=".t10-"))
    tracker = _Progress(stage, progress)
    try:
        split = load_splits(features_dir, folds_dir)
        validate_eligibility(config.training, split)
        if split.report["split_configuration"]["actual_n_splits"] != config.tuning.outer_folds:
            raise ValueError("Experiment outer fold count must match the validated T5 assignments")
        packages = {model_id: package_versions(spec) for model_id, spec in REGISTRY.items()}
        report = _execute(stage, split, config, packages, tracker)
        tracker.start("publish")
        publish_directory(stage, out)
        return report
    except (Exception, KeyboardInterrupt) as error:
        try:
            tracker.fail(error)
        except OSError as diagnostic_error:
            error.add_note(f"Could not write Nested CV diagnostics: {diagnostic_error}")
        if isinstance(error, KeyboardInterrupt):
            raise
        raise ValueError(f"Nested training failed during {tracker.work['phase']}; diagnostics at {stage}: {error}") from error
