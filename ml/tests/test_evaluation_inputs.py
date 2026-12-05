import shutil

import pytest

from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.data.split import load_splits
from adaptive_ml.evaluation.config import EvaluationConfig
from adaptive_ml.evaluation.inputs import align_oof, load_evaluation_inputs
from adaptive_ml.models.artifacts import raw_sha256, write_json, write_jsonl
from adaptive_ml.models.config import TrainingConfig
from adaptive_ml.models.train import run_training
from training_support import pipeline, read_json, read_jsonl


MEAN = "per_level_mean"
LOGISTIC = "logistic_regression"
CONFIG = EvaluationConfig("full", "engineering", (MEAN,))


@pytest.fixture(scope="module")
def training_run(tmp_path_factory):
    return make_run(tmp_path_factory.mktemp("evaluation-inputs"))


def make_run(root, *, children=5, models=(MEAN, LOGISTIC), mode="formal"):
    features, folds = pipeline(root, children=children, mode=mode)
    training = root / "training"
    run_training(features, folds, TrainingConfig("engineering", "smoke", 42, models), training)
    return features, folds, training


def test_training_inputs_cover_all_declared_models(training_run):
    loaded = load_evaluation_inputs(*training_run, CONFIG)
    assert loaded.models == (MEAN,)
    assert set(loaded.manifest["oof_fingerprints"]) == {MEAN, LOGISTIC}
    assert len(loaded.responses) == len(loaded.probabilities[MEAN]) == 50


def _update_manifest(run, relative, *, rebind=False):
    path = run / "manifest.json"
    manifest = read_json(path)
    manifest["artifact_raw_sha256"][relative] = raw_sha256(run / relative)
    if rebind:
        manifest["training_run_fingerprint"] = fingerprint({
            key: value for key, value in manifest.items()
            if key not in ("artifact_raw_sha256", "training_run_fingerprint")
        })
    write_json(path, manifest)


@pytest.mark.parametrize(("defect", "message"), [
    ("model", "missing or unexpected"), ("fold", "missing or unexpected"), ("oof", "missing or unexpected"),
    ("oof_bytes", "raw SHA-256"), ("oof_semantic", "OOF semantic fingerprint"),
    ("model_bytes", "raw SHA-256"), ("fold_manifest", "raw SHA-256"),
    ("report", "input bindings"), ("config", "T6 contract"),
    ("relative", "relative path"), ("identity", "Training run fingerprint"),
    ("registry", "production-registry"),
])
def test_training_run_integrity(training_run, tmp_path, defect, message):
    features, folds, original = training_run
    run = shutil.copytree(original, tmp_path / "run")
    model = run / LOGISTIC
    manifest_path = run / "manifest.json"
    fold = model / "fold_0"
    oof = model / "oof_predictions.jsonl"
    if defect == "model":
        shutil.rmtree(model)
    elif defect == "fold":
        shutil.rmtree(fold)
    elif defect == "oof":
        oof.unlink()
    elif defect == "oof_bytes":
        oof.write_bytes(b"\r\n".join(reversed(oof.read_bytes().splitlines())) + b"\r\n")
    elif defect == "oof_semantic":
        rows = read_jsonl(oof)
        rows[0]["p_predicted"] = 0.0
        write_jsonl(oof, rows)
        _update_manifest(run, f"{LOGISTIC}/oof_predictions.jsonl")
    elif defect == "model_bytes":
        path = fold / "pipeline.joblib"
        path.write_bytes(path.read_bytes() + b" ")
    elif defect == "fold_manifest":
        path = fold / "fold_manifest.json"
        path.write_bytes(path.read_bytes() + b" ")
    elif defect == "report":
        name = "training_report.json"
        document = read_json(run / name)
        document["inputs"]["included_session_count"] += 1
        write_json(run / name, document)
        _update_manifest(run, name)
    elif defect == "config":
        name = "training_config.json"
        document = read_json(run / name)
        document["policies"]["failure"] = "skip"
        write_json(run / name, document)
        _update_manifest(run, name)
    else:
        manifest = read_json(manifest_path)
        if defect == "identity":
            manifest["training_run_fingerprint"] = "0" * 64
        elif defect == "registry":
            manifest["test_only"] = True
        else:
            manifest["artifact_raw_sha256"]["../pipeline.joblib"] = "0" * 64
        write_json(manifest_path, manifest)
    with pytest.raises(ValueError, match=message):
        load_evaluation_inputs(features, folds, run, CONFIG)


@pytest.mark.parametrize("mismatch", ["features", "folds"])
def test_wrong_dataset_or_split(training_run, tmp_path, mismatch):
    features, folds, run = training_run
    other_features, other_folds = pipeline(tmp_path, children=6)
    with pytest.raises(ValueError, match="dataset identity|dataset or split binding"):
        if mismatch == "features":
            load_evaluation_inputs(other_features, other_folds, run, CONFIG)
        else:
            load_evaluation_inputs(features, other_folds, run, CONFIG)


@pytest.mark.parametrize(("defect", "message"), [
    ("duplicate", "duplicate"), ("missing", "missing"), ("extra", "unknown"), ("child_id", "child ID"),
    ("fold_id", "fold ID"), ("model_id", "model ID"), ("y_true", "label"), ("p_predicted", "Probability"),
])
def test_oof_alignment_rejects_invalid_predictions(training_run, defect, message):
    features, folds, run = training_run
    split = load_splits(features, folds)
    rows = read_jsonl(run / MEAN / "oof_predictions.jsonl")
    if defect == "duplicate":
        rows.append(rows[0])
    elif defect == "missing":
        rows.pop()
    elif defect == "extra":
        rows.append({**rows[0], "session_id": "unknown"})
    else:
        row = rows[0]
        row[defect] = {"child_id": "bad", "fold_id": -1, "model_id": "bad",
                       "y_true": 1 - row["y_true"], "p_predicted": True}[defect]
    with pytest.raises(ValueError, match=message):
        align_oof({MEAN: rows}, split, (MEAN,))


def test_oof_alignment_is_keyed_and_order_independent(training_run):
    features, folds, run = training_run
    split = load_splits(features, folds)
    predictions = {name: read_jsonl(run / name / "oof_predictions.jsonl") for name in (MEAN, LOGISTIC)}
    expected = align_oof(predictions, split, (MEAN, LOGISTIC))
    shuffled = {name: list(reversed(rows)) for name, rows in predictions.items()}
    assert align_oof(shuffled, split, (MEAN, LOGISTIC)) == expected
    with pytest.raises(ValueError, match="model coverage"):
        align_oof({MEAN: predictions[MEAN]}, split, (MEAN, LOGISTIC))
