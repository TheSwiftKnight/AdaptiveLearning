from dataclasses import replace
from itertools import count
from shutil import copytree

import pytest

from adaptive_ml.data.split import load_splits
from adaptive_ml.models.artifacts import (ARTIFACT_VERSION, artifact_path, load_fold_model,
                                         oof_fingerprint, raw_sha256, write_json)
from adaptive_ml.models.config import TrainingConfig
from adaptive_ml.models.inputs import project_matrix
from adaptive_ml.models.train import run_training
from training_support import MODEL_IDS, REGISTRY, read_json, read_jsonl, training_inputs


@pytest.fixture
def run(tmp_path, training_inputs):
    out = tmp_path / "out"
    config = TrainingConfig("engineering", "smoke", 42, MODEL_IDS)
    run_training(*training_inputs, config, out, _test_registry=REGISTRY)
    return out


def reload_model(out, **overrides):
    manifest = read_json(out / "manifest.json")
    binding = {"expected_dataset": manifest["feature_dataset_fingerprint"],
               "expected_split": manifest["split_fingerprint"], "_test_registry": REGISTRY}
    return load_fold_model(out, "test_static", 0, **{**binding, **overrides})


def test_manifest_and_reload(run, training_inputs):
    root = read_json(run / "manifest.json")
    fold = read_json(run / "test_static/fold_0/fold_manifest.json")
    assert root["schema_version"] == fold["schema_version"] == ARTIFACT_VERSION
    assert root["test_only"] is True and fold["serialization_format"] == "test-probability-json-v1"
    assert fold["seed"] == 42 and fold["feature_dimension"] == 10
    assert set(root["artifact_raw_sha256"]) == {
        path.relative_to(run).as_posix() for path in run.rglob("*") if path.is_file() and path.name != "manifest.json"}
    assert all(raw_sha256(run / name) == digest for name, digest in root["artifact_raw_sha256"].items())
    model = reload_model(run)
    rows = read_jsonl(run / "test_static/oof_predictions.jsonl")
    matrix = project_matrix(load_splits(*training_inputs).get_fold(0).test_records, "static")
    assert model.predict(matrix).tolist() == [row["p_predicted"] for row in rows if row["fold_id"] == 0]
    assert root["oof_fingerprints"]["test_static"] == oof_fingerprint(rows) == oof_fingerprint(rows[::-1])
    with pytest.raises(ValueError, match="No implemented model codec"):
        reload_model(run, _test_registry=None)


@pytest.mark.parametrize("key", ["expected_dataset", "expected_split"])
def test_expected_binding(run, key):
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        reload_model(run, **{key: "wrong"})


@pytest.mark.parametrize("mutation,error", [
    ({"serialization_format": "pickle"}, "serialization format"),
    ({"artifact_path": "../elsewhere"}, "Invalid artifact relative path"),
    ({"artifact_path": "C:/outside"}, "Invalid artifact relative path"),
    ({"artifact_path": "test_static/fold_1/test_model.json"}, "disagrees"),
    ({"model_id": "test_optimized"}, "model, fold, or schema"),
    ({"schema_version": "unknown"}, "model, fold, or schema"),
    ({"fold_id": False}, "model, fold, or schema"),
    ({"required_package_versions": {"numpy": "0"}}, "Incompatible model package versions"),
    ({"seed": 13}, "training identity mismatch"),
    ({"training_diagnostics": {}}, "manifest raw SHA-256 mismatch"),
])
def test_reject_modified_fold_manifest(run, mutation, error):
    path = run / "test_static/fold_0/fold_manifest.json"
    write_json(path, {**read_json(path), **mutation})
    with pytest.raises(ValueError, match=error):
        reload_model(run)


@pytest.mark.parametrize("missing", [False, True])
def test_modified_or_missing_serialized_file(run, missing):
    path = run / "test_static/fold_0/test_model.json"
    if missing:
        path.unlink()
        error = FileNotFoundError
    else:
        path.write_bytes(path.read_bytes() + b" ")
        error = ValueError
    with pytest.raises(error):
        reload_model(run)


def test_link_outside_run_rejected(run):
    # Use a directory junction on Windows so Developer Mode is unnecessary.
    import os
    import subprocess

    outside = run.parent / "outside"
    outside.mkdir()
    link = run / "link"
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True)
    else:
        link.symlink_to(outside, target_is_directory=True)
    try:
        with pytest.raises(ValueError, match="escapes the run directory"):
            artifact_path(run, "link/file.json")
    finally:
        if os.name == "nt":
            link.rmdir()
        else:
            link.unlink()


def test_semantic_identity_ignores_timing_and_output_directory(run, tmp_path, training_inputs, monkeypatch):
    ticks = count(step=3)
    monkeypatch.setattr("adaptive_ml.models.train.perf_counter", lambda: next(ticks))
    out = tmp_path / "different"
    config = TrainingConfig("engineering", "smoke", 42, tuple(reversed(MODEL_IDS)))
    run_training(*training_inputs, config, out, _test_registry=REGISTRY)
    first, second = (read_json(path / "manifest.json") for path in (run, out))
    assert first["training_run_fingerprint"] == second["training_run_fingerprint"]
    assert first["model_training_identities"] == second["model_training_identities"]
    assert first["artifact_raw_sha256"]["training_report.json"] != second["artifact_raw_sha256"]["training_report.json"]
    third = tmp_path / "new-seed"
    run_training(*training_inputs, replace(config, master_seed=43), third, _test_registry=REGISTRY)
    assert first["training_run_fingerprint"] != read_json(third / "manifest.json")["training_run_fingerprint"]


def test_training_records_actual_and_t5_build_time_raw_hashes_separately(tmp_path, training_inputs):
    features = copytree(training_inputs[0], tmp_path / "features")
    path = features / "features.jsonl"
    path.write_bytes(b"\r\n".join(reversed(path.read_bytes().splitlines())) + b"\r\n")
    out = tmp_path / "run"
    config = TrainingConfig("engineering", "full", 42, MODEL_IDS)
    run_training(features, training_inputs[1], config, out, _test_registry=REGISTRY)
    inputs = read_json(out / "training_report.json")["inputs"]
    assert inputs["input_artifact_raw_sha256"]["features"][path.name] == raw_sha256(path)
    assert inputs["t5_build_time_feature_raw_sha256"][path.name] == raw_sha256(training_inputs[0] / path.name)
    assert inputs["input_artifact_raw_sha256"]["features"][path.name] != inputs["t5_build_time_feature_raw_sha256"][path.name]
