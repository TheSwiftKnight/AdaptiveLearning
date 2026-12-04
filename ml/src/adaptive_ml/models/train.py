"""Fit independent models on validated outer folds and publish complete runs."""

import os
import platform
import subprocess
from copy import deepcopy
from importlib.metadata import version
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from ..data.ingest import fingerprint
from ..data.metadata import repository_root
from ..data.split import load_splits
from ..features.artifacts import response_key
from .artifacts import (ARTIFACT_VERSION, artifact_path, input_contract, load_fold_model,
                        model_training_identity, oof_fingerprint, publish_directory, raw_sha256,
                        training_identity_fields, write_json, write_jsonl)
from .config import validate_config, validate_eligibility
from .inputs import TrainingInputs, probabilities, probability, project_matrix, target_value, targets
from .irt import MODEL_ID as IRT_MODEL_ID
from .registry import model_specs, package_versions
from .xgboost_models import MODEL_FEATURE_SETS


def validate_oof(predictions, split):
    """Validate each model against the same T5 response/fold and T4 truth index."""
    fields = {"model_id", "fold_id", "session_id", "seq_num", "child_id", "y_true", "p_predicted"}
    expected = {}
    for fold_id in range(split.report["split_configuration"]["actual_n_splits"]):
        for row in split.get_fold(fold_id).test_records:
            expected[response_key(row)] = (fold_id, row["child_id"], target_value(row))
    for model_id, rows in predictions.items():
        seen = set()
        for row in rows:
            if row.keys() - {"diagnostics"} != fields or (
                "diagnostics" in row and type(row["diagnostics"]) is not dict
            ):
                raise ValueError(f"{model_id}: invalid OOF record fields")
            key = response_key(row)
            if type(key[0]) is not str or type(key[1]) is not int or key not in expected:
                raise ValueError(f"{model_id}: unknown OOF response key")
            if key in seen:
                raise ValueError(f"{model_id}: duplicate OOF response key")
            seen.add(key)
            fold_id, child, target = expected[key]
            if row["model_id"] != model_id:
                raise ValueError(f"{model_id}: incorrect OOF model ID")
            if type(row["fold_id"]) is not int or row["fold_id"] != fold_id:
                raise ValueError(f"{model_id}: incorrect OOF fold ID")
            if row["child_id"] != child:
                raise ValueError(f"{model_id}: incorrect OOF child ID")
            if type(row["y_true"]) is not int or row["y_true"] != target:
                raise ValueError(f"{model_id}: incorrect OOF label")
            try:
                probability(row["p_predicted"])
            except ValueError as error:
                raise ValueError(f"{model_id}: {error}") from error
            if model_id == IRT_MODEL_ID:
                _validate_ability(row)
        if seen != expected.keys():
            raise ValueError(f"{model_id}: missing OOF responses")


def _project(spec, records):
    if spec.record_projection is not None:
        return spec.record_projection(records)
    if spec.feature_set is not None:
        return project_matrix(records, spec.feature_set)
    if spec.structured_projection is None:
        raise ValueError("Structured model requires an input projection")
    return spec.structured_projection(tuple(dict(row["features"]) for row in records))


def _predict_fold(model, spec, records):
    if spec.sequential_replay is not None:
        predictions, replay_diagnostics = spec.sequential_replay(model, records)
        values, diagnostics = zip(*predictions, strict=True)
        return probabilities(values, len(records)), diagnostics, replay_diagnostics
    return probabilities(model.predict(_project(spec, records)), len(records)), None, {}


def _validate_ability(row):
    diagnostics = row.get("diagnostics", {})
    if diagnostics.keys() != {"theta_before", "se_before"} or any(
        type(value) not in (int, float) or not isfinite(value) for value in diagnostics.values()
    ) or diagnostics["se_before"] < 0:
        raise ValueError(f"{IRT_MODEL_ID}: invalid OOF ability diagnostics")
    if row["seq_num"] == 1 and diagnostics != {"theta_before": 0.0, "se_before": 1.0}:
        raise ValueError(f"{IRT_MODEL_ID}: invalid OOF cold-start ability")


def _environment(packages):
    try:
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repository_root(), text=True,
            stderr=subprocess.DEVNULL, timeout=5,
        ).strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        revision = "Unknown"
    return {
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "package_versions": {"scikit-learn": version("scikit-learn"), **packages},
        "os": platform.platform(),
        "machine": platform.machine() or "Unknown",
        "processor": platform.processor() or "Unknown",
        "logical_cpus": os.cpu_count() or "Unknown",
        "git_revision": revision,
        "thread_environment": {name: os.getenv(name, "Unknown") for name in (
            "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "BLIS_NUM_THREADS",
        )},
    }


def _fit_fold(stage, spec, partition, identity):
    model = spec.factory(deepcopy(identity["configuration"]), identity["seed"])
    train_rows, test_rows, train_children, test_children = partition
    y_train = targets(train_rows)
    labels = {"correct": int(y_train.sum()), "incorrect": len(y_train) - int(y_train.sum())}
    started = perf_counter()
    diagnostics = model.fit(TrainingInputs(_project(spec, train_rows), y_train,
                                          tuple(row["child_id"] for row in train_rows), identity["fold_id"]))
    duration = perf_counter() - started
    if type(diagnostics) is not dict:
        raise ValueError("Model fit diagnostics must be a JSON object")
    fit_warnings = diagnostics.get("warnings", [])
    if type(fit_warnings) is not list or any(type(warning) is not str for warning in fit_warnings):
        raise ValueError("Model fit warnings must be a list of strings")
    values, ability, replay_diagnostics = _predict_fold(model, spec, test_rows)
    diagnostics.update(replay_diagnostics)
    rows = [
        {"model_id": spec.model_id, "fold_id": identity["fold_id"],
         "session_id": row["session_id"], "seq_num": row["seq_num"], "child_id": row["child_id"],
         "y_true": target_value(row), "p_predicted": value}
        for row, value in zip(test_rows, values, strict=True)
    ]
    if ability is not None:
        for row, estimate in zip(rows, ability, strict=True):
            row["diagnostics"] = estimate
    fold_path = f"{spec.model_id}/fold_{identity['fold_id']}"
    if Path(spec.codec.filename).name != spec.codec.filename or spec.codec.filename == "fold_manifest.json":
        raise ValueError("Invalid codec filename")
    relative = f"{fold_path}/{spec.codec.filename}"
    artifact = artifact_path(stage, relative)
    artifact.parent.mkdir(parents=True)
    spec.codec.save(model, artifact)
    artifact = artifact_path(stage, relative)
    counts = {"train_child_count": len(train_children), "test_child_count": len(test_children),
              "train_response_count": len(train_rows), "test_response_count": len(test_rows)}
    manifest = {
        **identity, **counts, "training_diagnostics": diagnostics,
        "model_training_identity": model_training_identity(spec, identity, diagnostics),
        "artifact_path": relative, "artifact_raw_sha256": raw_sha256(artifact),
    }
    manifest_relative = f"{fold_path}/fold_manifest.json"
    write_json(stage / manifest_relative, manifest)
    report = {"fold_id": identity["fold_id"], **counts, "train_label_distribution": labels,
              "seed": identity["seed"], "training_duration_seconds": duration,
              "training_diagnostics": diagnostics, "fold_manifest_path": manifest_relative,
              "model_artifact_path": relative}
    return rows, manifest, report, fit_warnings


def _execute(stage, split, config, specs, packages, test_registry):
    config_doc = config.document()
    ids = config_doc["models"]
    # Preserve the existing order for other models and honor the requested XGBoost order.
    execution_ids = ([model_id for model_id in ids if model_id not in MODEL_FEATURE_SETS]
                     + [model_id for model_id in config.models if model_id in MODEL_FEATURE_SETS])
    split_config = split.report["split_configuration"]
    fold_count = split_config["actual_n_splits"]
    provenance = dict(split.report["input_provenance"])
    t5_input_hashes = provenance.pop("input_artifact_sha256")
    dataset_id = provenance["feature_dataset_fingerprint"]
    split_id = split.report["fingerprints"]["split_fingerprint"]
    test_only = test_registry is not None
    predictions = {model_id: [] for model_id in ids}
    fold_reports = {model_id: [] for model_id in ids}
    fold_identities = {model_id: [] for model_id in ids}
    model_warnings = {model_id: [] for model_id in ids}
    hashes = {}
    for fold_id in range(fold_count):
        partition = split.get_fold(fold_id)
        for model_id in execution_ids:
            try:
                spec = specs[model_id]
                identity = training_identity_fields(
                    spec, fold_id, dataset_id, split_id, config_doc, config.fold_seed(fold_id), packages[model_id],
                )
                rows, manifest, report, fit_warnings = _fit_fold(stage, spec, partition, identity)
                predictions[model_id].extend(rows)
                model_warnings[model_id].extend({"fold_id": fold_id, "message": warning} for warning in fit_warnings)
                fold_reports[model_id].append(report)
                fold_identities[model_id].append(manifest["model_training_identity"])
                relative = report["fold_manifest_path"]
                hashes[relative] = raw_sha256(stage / relative)
                hashes[manifest["artifact_path"]] = manifest["artifact_raw_sha256"]
            except Exception as error:
                raise ValueError(f"{model_id} fold {fold_id}: {error}") from error
        if MODEL_FEATURE_SETS.keys() <= fold_reports.keys():
            static, optimized = (fold_reports[model_id][-1]["training_diagnostics"]
                                 for model_id in MODEL_FEATURE_SETS)
            fields = ("inner_split_fingerprint", "fallback_reason")
            if any(static[field] != optimized[field] for field in fields):
                raise ValueError(f"XGBoost fold {fold_id}: grouped validation decisions disagree")
    validate_oof(predictions, split)

    oof_ids = {}
    for model_id, rows in predictions.items():
        relative = f"{model_id}/oof_predictions.jsonl"
        write_jsonl(stage / relative, rows)
        hashes[relative] = raw_sha256(stage / relative)
        oof_ids[model_id] = oof_fingerprint(rows)
    write_json(stage / "training_config.json", config_doc)
    hashes["training_config.json"] = raw_sha256(stage / "training_config.json")
    meaning = {
        "schema_version": ARTIFACT_VERSION, "test_only": test_only,
        "configuration_fingerprint": config.fingerprint,
        "feature_dataset_fingerprint": dataset_id, "split_fingerprint": split_id,
        "model_training_identities": fold_identities, "oof_fingerprints": oof_ids,
    }
    manifest = {**meaning, "training_run_fingerprint": fingerprint(meaning), "artifact_raw_sha256": hashes}
    write_json(stage / "manifest.json", manifest)

    for model_id, reports in fold_reports.items():
        offset = 0
        for report in reports:
            fold_id = report["fold_id"]
            try:
                restored = load_fold_model(stage, model_id, fold_id, expected_dataset=dataset_id,
                                           expected_split=split_id, _test_registry=test_registry)
                records = split.get_fold(fold_id).test_records
                actual, ability, replay_diagnostics = _predict_fold(restored, specs[model_id], records)
                expected = predictions[model_id][offset:offset + len(records)]
                tolerances = config_doc["reload_atol"]
                atol = tolerances.get(model_id, tolerances["default"])
                difference = float(np.max(np.abs(np.asarray(actual) - [row["p_predicted"] for row in expected])))
                if difference > atol:
                    raise ValueError(f"Reloaded model predictions differ from saved OOF (max difference {difference}, "
                                     f"tolerance {atol})")
                report.update(reload_verified=True, reload_max_abs_probability_difference=difference,
                              reload_absolute_tolerance=atol)
                if ability is not None:
                    for row, estimate in zip(expected, ability, strict=True):
                        _validate_ability({**row, "diagnostics": estimate})
                    if any(report["training_diagnostics"][key] != value for key, value in replay_diagnostics.items()):
                        raise ValueError("Reloaded model sequential diagnostics differ")
                    for field in ("theta", "se"):
                        key = f"{field}_before"
                        difference = max(abs(estimate[key] - row["diagnostics"][key])
                                         for estimate, row in zip(ability, expected, strict=True))
                        if not difference <= atol:
                            raise ValueError(f"Reloaded model {field} differs from saved OOF (max difference "
                                             f"{difference}, tolerance {atol})")
                        report[f"{field}_reload_max_abs_difference"] = difference
                offset += len(records)
            except Exception as error:
                raise ValueError(f"{model_id} fold {fold_id} reload: {error}") from error

    run = {
        "schema_version": ARTIFACT_VERSION, "purpose": config.purpose, "budget": config.budget,
        "requested_models": ids, "completed_models": ids, "actual_fold_count": fold_count,
        "status": "completed", "configuration_fingerprint": config.fingerprint,
        "comparison_complete": config.purpose == "research", "test_only": test_only,
        "seed_policy": config_doc["seed_policy"],
    }
    report = {
        "run": run,
        "inputs": {**provenance, **split.report["fingerprints"], "split_mode": split_config["split_mode"],
                   "included_session_count": split.report["dataset_summary"]["session_count"],
                   "input_artifact_raw_sha256": {"features": split.feature_raw_sha256, "folds": split.fold_raw_sha256},
                   "t5_build_time_feature_raw_sha256": t5_input_hashes},
        "environment": _environment({key: value for versions in packages.values() for key, value in versions.items()}),
        "models": {
            model_id: {"model_id": model_id, **input_contract(specs[model_id]), "configuration": config_doc,
                       "expected_fold_count": fold_count, "completed_fold_count": len(fold_reports[model_id]),
                       "oof_count": len(predictions[model_id]), "warnings": model_warnings[model_id],
                       "oof_path": f"{model_id}/oof_predictions.jsonl",
                       "fold_manifest_paths": [item["fold_manifest_path"] for item in fold_reports[model_id]],
                       "model_artifact_paths": [item["model_artifact_path"] for item in fold_reports[model_id]]}
            for model_id in ids
        },
        "folds": fold_reports,
        "integrity": dict.fromkeys((
            "oof_complete_coverage", "unique_keys", "labels_match", "child_ids_match", "fold_ids_match",
            "cross_model_alignment", "valid_probabilities", "train_test_isolation", "model_reload_verification",
        ), True),
    }
    if IRT_MODEL_ID in fold_reports:
        report["integrity"]["irt_sequential_integrity"] = all(
            item["training_diagnostics"]["history_boundary_integrity"]
            and item["training_diagnostics"]["predict_before_observe_integrity"]
            for item in fold_reports[IRT_MODEL_ID]
        )
    write_json(stage / "training_report.json", report)
    hashes["training_report.json"] = raw_sha256(stage / "training_report.json")
    write_json(stage / "manifest.json", manifest)
    return run


def run_training(features_dir, folds_dir, config, out, *, _test_registry=None):
    """Validate shared inputs once and publish a new run after complete verification."""
    features_dir, folds_dir = Path(features_dir).resolve(), Path(folds_dir).resolve()
    out = Path(out)
    out = out.parent.resolve() / out.name
    if os.path.lexists(out):
        raise ValueError("Output directory already exists")
    if any(out.is_relative_to(source) for source in (features_dir, folds_dir)):
        raise ValueError("Output directory must be outside the feature and fold directories")
    specs = model_specs(_test_registry)
    validate_config(config, specs, test_run=_test_registry is not None)
    split = load_splits(features_dir, folds_dir)
    validate_eligibility(config, split)
    unavailable = [model_id for model_id in sorted(config.models) if not specs[model_id].implemented]
    if unavailable:
        raise ValueError(f"Requested models not implemented: {', '.join(unavailable)}")
    packages = {model_id: package_versions(specs[model_id]) for model_id in config.models}
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent, prefix=".t6-") as temporary:
        stage = Path(temporary) / "output"
        stage.mkdir()
        report = _execute(stage, split, config, specs, packages, _test_registry)
        publish_directory(stage, out)
    return report
