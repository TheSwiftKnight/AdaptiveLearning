"""Validate the entire T6 training run and align its OOF rows by response key."""

import json
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from pathlib import Path

from ..data.ingest import canonical
from ..data.split import SplitResult, load_splits
from ..features.artifacts import response_key
from ..models.artifacts import (ARTIFACT_VERSION, artifact_path, input_contract, oof_fingerprint,
                                verify_fold_artifact, verify_fold_run_binding, verify_training_run_identity)
from ..models.config import TrainingConfig, _unique_object, validate_config, validate_eligibility
from ..models.inputs import target_value
from ..models.irt import MODEL_ID as IRT_MODEL_ID
from ..models.registry import REGISTRY
from ..models.train import validate_oof
from .config import validate_evaluation_config


@dataclass(frozen=True)
class Response:
    session_id: str
    seq_num: int
    child_id: str
    fold_id: int
    level: int
    label: int


@dataclass(frozen=True)
class EvaluationInputs:
    split: SplitResult
    training_config: TrainingConfig
    manifest: dict
    training_report: dict
    models: tuple[str, ...]
    responses: tuple[Response, ...]
    probabilities: dict


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _same(actual, expected, message):
    _require(canonical(actual) == canonical(expected), message)


def _document(data):
    value = json.loads(data, object_pairs_hook=_unique_object)
    _require(type(value) is dict, "Expected a JSON object in training artifacts")
    return value


def _read_bound(root, path, hashes):
    data = artifact_path(root, path).read_bytes()
    _require(sha256(data).hexdigest() == hashes[path], f"Artifact raw SHA-256 mismatch: {path}")
    return data


def _training_config(document, split):
    _require({"purpose", "budget", "master_seed", "models", "schema_version"} <= document.keys()
             and type(document["models"]) is list, "Invalid resolved training configuration")
    config = TrainingConfig(document["purpose"], document["budget"], document["master_seed"],
                            tuple(document["models"]), document["schema_version"])
    validate_config(config, REGISTRY, test_run=False)
    validate_eligibility(config, split)
    _same(document, config.document(), "Resolved training configuration disagrees with the T6 contract")
    return config


def _inventory(root, manifest, ids, fold_count):
    paths = {"training_config.json", "training_report.json"}
    for model in ids:
        paths.add(f"{model}/oof_predictions.jsonl")
        for fold_id in range(fold_count):
            folder = f"{model}/fold_{fold_id}"
            paths.update((f"{folder}/fold_manifest.json", f"{folder}/{REGISTRY[model].codec.filename}"))
    hashes = manifest["artifact_raw_sha256"]
    _require(type(hashes) is dict, "Invalid training artifact inventory")
    for relative in hashes:
        artifact_path(root, relative)
    _require(hashes.keys() == paths, "Incorrect declared training artifact inventory")
    actual = {path.relative_to(root).as_posix() for path in root.rglob("*") if not path.is_dir()}
    _require(actual == paths | {"manifest.json"}, "Training artifacts are missing or unexpected on disk")
    return hashes


def _validate_run_report(report, split, config):
    fold_count = split.report["split_configuration"]["actual_n_splits"]
    ids = sorted(config.models)
    expected = {
        "schema_version": ARTIFACT_VERSION, "purpose": config.purpose, "budget": config.budget,
        "requested_models": ids, "completed_models": ids, "actual_fold_count": fold_count,
        "status": "completed", "configuration_fingerprint": config.fingerprint,
        "comparison_complete": config.purpose == "research", "test_only": False,
        "seed_policy": config.document()["seed_policy"],
    }
    _same(report["run"], expected, "Training report run summary disagrees with validated inputs")
    provenance = dict(split.report["input_provenance"])
    t5_hashes = provenance.pop("input_artifact_sha256")
    _same(report["inputs"], {
        **provenance, **split.report["fingerprints"],
        "split_mode": split.report["split_configuration"]["split_mode"],
        "included_session_count": split.report["dataset_summary"]["session_count"],
        "input_artifact_raw_sha256": {"features": split.feature_raw_sha256, "folds": split.fold_raw_sha256},
        "t5_build_time_feature_raw_sha256": t5_hashes,
    }, "Training report input bindings disagree with supplied artifacts")
    _require(all(type(report[key]) is dict and report[key].keys() == set(ids) for key in ("models", "folds")),
             "Training report model coverage mismatch")
    expected_flags = dict.fromkeys((
        "oof_complete_coverage", "unique_keys", "labels_match", "child_ids_match", "fold_ids_match",
        "cross_model_alignment", "valid_probabilities", "train_test_isolation", "model_reload_verification",
    ), True)
    if IRT_MODEL_ID in ids:
        expected_flags["irt_sequential_integrity"] = True
    _same(report["integrity"], expected_flags, "Inconsistent training report integrity flags")


def _nonnegative(value, maximum=None):
    return (type(value) in (int, float) and isfinite(value) and value >= 0
            and (maximum is None or value <= maximum))


def _validate_fold_report(item, manifest, config, partition, model, fold_id):
    diagnostics = manifest["training_diagnostics"]
    _require(type(diagnostics) is dict, f"{model} fold {fold_id}: invalid training diagnostics")
    counts = {"train_child_count": len(partition.train_children), "test_child_count": len(partition.test_children),
              "train_response_count": len(partition.train_records), "test_response_count": len(partition.test_records)}
    _same({key: manifest[key] for key in counts}, counts, "Fold manifest support counts disagree with T5")
    path = f"{model}/fold_{fold_id}/fold_manifest.json"
    correct = sum(map(target_value, partition.train_records))
    tolerances = config.document()["reload_atol"]
    tolerance = tolerances.get(model, tolerances["default"])
    expected = {
        "fold_id": fold_id, **counts, "seed": config.fold_seed(fold_id),
        "train_label_distribution": {"correct": correct, "incorrect": len(partition.train_records) - correct},
        "fold_manifest_path": path, "model_artifact_path": manifest["artifact_path"],
        "training_diagnostics": diagnostics, "reload_verified": True, "reload_absolute_tolerance": tolerance,
    }
    numeric = {"training_duration_seconds": None, "reload_max_abs_probability_difference": tolerance}
    if model == IRT_MODEL_ID:
        numeric.update(theta_reload_max_abs_difference=tolerance, se_reload_max_abs_difference=tolerance)
        _require(diagnostics.get("history_boundary_integrity") is True
                 and diagnostics.get("predict_before_observe_integrity") is True, "Invalid IRT replay diagnostics")
    _same({key: value for key, value in item.items() if key not in numeric}, expected,
          f"{model} fold {fold_id}: inconsistent training report")
    _require(all(_nonnegative(item.get(key), maximum) for key, maximum in numeric.items()),
             f"{model} fold {fold_id}: invalid reported reload diagnostics")
    _same(manifest["seed"], expected["seed"], f"{model} fold {fold_id}: seed mismatch")
    return path


def align_oof(predictions, split, expected_models):
    """Join validated OOF predictions to sorted T4 targets and T5 assignments."""
    _require(predictions.keys() == set(expected_models), "OOF model coverage mismatch")
    validate_oof(predictions, split)
    assignments = {response_key(row): row["test_fold"] for row in split.response_folds}
    fold_count = split.report["split_configuration"]["actual_n_splits"]
    targets = {response_key(row): row for fold_id in range(fold_count)
               for row in split.get_fold(fold_id).test_records}
    keys = sorted(targets)
    responses = tuple(Response(session, seq, targets[session, seq]["child_id"], assignments[session, seq],
                               targets[session, seq]["features"]["question_difficulty"],
                               target_value(targets[session, seq])) for session, seq in keys)
    aligned = {}
    for model, rows in sorted(predictions.items()):
        if model != IRT_MODEL_ID:
            _require(all("diagnostics" not in row for row in rows), f"{model}: unexpected OOF diagnostics")
        indexed = {response_key(row): row["p_predicted"] for row in rows}
        aligned[model] = tuple(indexed[key] for key in keys)
    return responses, aligned


def _load_training(split, root, evaluation):
    manifest = _document(artifact_path(root, "manifest.json").read_bytes())
    _require(manifest.keys() == {
        "schema_version", "test_only", "configuration_fingerprint", "feature_dataset_fingerprint",
        "split_fingerprint", "model_training_identities", "oof_fingerprints",
        "training_run_fingerprint", "artifact_raw_sha256",
    }, "Unexpected T6 training manifest fields")
    _require(manifest["schema_version"] == ARTIFACT_VERSION and manifest["test_only"] is False,
             "Evaluation requires production-registry T6 artifacts")
    verify_training_run_identity(manifest)
    dataset = split.report["input_provenance"]["feature_dataset_fingerprint"]
    split_id = split.report["fingerprints"]["split_fingerprint"]
    _require((manifest["feature_dataset_fingerprint"], manifest["split_fingerprint"]) == (dataset, split_id),
             "Training run dataset or split binding mismatch")
    config_bytes = _read_bound(root, "training_config.json", manifest["artifact_raw_sha256"])
    config = _training_config(_document(config_bytes), split)
    if evaluation.purpose == "research" and config.purpose != "research":
        raise ValueError("Research evaluation requires eligible current real Research training")
    _require(config.fingerprint == manifest["configuration_fingerprint"], "Training configuration fingerprint mismatch")
    ids = sorted(config.models)
    selected = tuple(ids if evaluation.models is None else sorted(evaluation.models))
    _require(set(selected) <= set(ids), "Requested evaluation models must belong to the training run")
    fold_count = split.report["split_configuration"]["actual_n_splits"]
    for name in ("model_training_identities", "oof_fingerprints"):
        _require(type(manifest[name]) is dict and manifest[name].keys() == set(ids),
                 f"Training manifest has incomplete {name}")
    _require(all(type(values) is list and len(values) == fold_count
                 for values in manifest["model_training_identities"].values()), "Invalid manifest fold coverage")
    hashes = _inventory(root, manifest, ids, fold_count)
    report = _document(_read_bound(root, "training_report.json", hashes))
    _require(report.keys() == {"run", "inputs", "environment", "models", "folds", "integrity"},
             "Unexpected T6 training report fields")
    _validate_run_report(report, split, config)

    predictions = {}
    for model in ids:
        spec = REGISTRY[model]
        items = report["folds"][model]
        _require(type(items) is list and len(items) == fold_count, f"{model}: incomplete fold report")
        path = f"{model}/oof_predictions.jsonl"
        predictions[model] = [_document(line) for line in _read_bound(root, path, hashes).splitlines()]
        _require(oof_fingerprint(predictions[model]) == manifest["oof_fingerprints"][model],
                 f"{model}: OOF semantic fingerprint mismatch")
        fold_paths, model_paths, warnings = [], [], []
        for fold_id, item in enumerate(items):
            _, fold = verify_fold_artifact(root, spec, fold_id, run=manifest, config_bytes=config_bytes,
                                           expected_dataset=dataset, expected_split=split_id)
            verify_fold_run_binding(manifest, fold)
            _require(report["environment"]["package_versions"].items() >= fold["required_package_versions"].items(),
                     "Training report package versions disagree with the fold manifest")
            fold_paths.append(_validate_fold_report(item, fold, config, split.get_fold(fold_id), model, fold_id))
            model_paths.append(fold["artifact_path"])
            messages = fold["training_diagnostics"].get("warnings", [])
            _require(type(messages) is list and all(type(message) is str for message in messages),
                     f"{model}: invalid fold warnings")
            warnings.extend({"fold_id": fold_id, "message": message} for message in messages)
        _same(report["models"][model], {
            "model_id": model, **input_contract(spec), "configuration": config.document(),
            "expected_fold_count": fold_count, "completed_fold_count": fold_count,
            "oof_count": len(predictions[model]), "warnings": warnings, "oof_path": path,
            "fold_manifest_paths": fold_paths, "model_artifact_paths": model_paths,
        }, f"{model}: inconsistent training report model summary")

    responses, aligned = align_oof(predictions, split, ids)
    return EvaluationInputs(split, config, manifest, report, selected, responses,
                            {model: aligned[model] for model in selected})


def load_evaluation_inputs(features_dir, folds_dir, training_dir, config):
    validate_evaluation_config(config)
    split = load_splits(features_dir, folds_dir)
    try:
        return _load_training(split, Path(training_dir).resolve(), config)
    except (AttributeError, KeyError, TypeError, OverflowError) as error:
        raise ValueError(f"Invalid training artifact structure: {error}") from error
