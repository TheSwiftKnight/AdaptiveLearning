import json
from concurrent.futures import ThreadPoolExecutor
from shutil import copytree
from threading import Barrier

import pytest

from adaptive_ml import cli
from adaptive_ml.models.artifacts import publish_directory
from conftest import ROOT
from training_support import MODEL_IDS, REGISTRY, failing_registry, read_json, training_inputs


FULL = ROOT / "ml/configs/training_full.json"
SMOKE = FULL.with_name("training_smoke.json")


@pytest.fixture
def test_config(tmp_path):
    config = {**read_json(SMOKE), "models": list(MODEL_IDS)}
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    return path


def argv(inputs, out, config=FULL):
    features, folds = inputs
    return ["train", "--input", str(features), "--folds", str(folds), "--config", str(config),
            "--purpose", "engineering", "--out", str(out)]


def test_train_help_and_required_args(capsys):
    with pytest.raises(SystemExit) as stopped:
        cli.main(["train", "--help"])
    assert stopped.value.code == 0
    help_text = capsys.readouterr().out
    assert all(option in help_text for option in ("--input", "--folds", "--config", "--purpose", "--out", "--models"))
    with pytest.raises(SystemExit) as stopped:
        cli.main(["train"])
    assert stopped.value.code == 2 and "required" in capsys.readouterr().err


@pytest.mark.parametrize("case,message", [
    ("config", "unknown or missing keys"),
    ("features", "Unknown T4 source kind"),
    ("folds", "fingerprint"),
    ("unknown", "Unknown model ID"),
    ("duplicate", "Duplicate model ID"),
    ("test-only", "Unknown model ID"),
    ("existing", "already exists"),
    ("nested-features", "outside the feature and fold directories"),
    ("nested-folds", "outside the feature and fold directories"),
])
def test_public_validation(tmp_path, training_inputs, case, message, capsys):
    features, folds = training_inputs
    config = FULL
    extra = []
    out = tmp_path / "out"
    if case == "config":
        config = tmp_path / "bad.json"
        config.write_text("{}")
    if case == "features":
        features = copytree(features, tmp_path / "bad-features")
        path = features / "feature_report.json"
        path.write_text(json.dumps({**read_json(path), "source_kind": "unknown"}))
    if case == "folds":
        folds = copytree(folds, tmp_path / "bad-folds")
        path = folds / "split_report.json"
        path.write_text(json.dumps({**read_json(path), "fingerprints": {}}))
    if case in {"unknown", "duplicate", "test-only"}:
        models = {"unknown": ["invalid"], "duplicate": ["per_level_irt"] * 2, "test-only": ["test_static"]}[case]
        extra = ["--models", *models]
    if case == "existing":
        out.mkdir()
        (out / "keep").write_text("original")
    if case.startswith("nested"):
        out = (features if case == "nested-features" else folds) / "nested" / "out"
    with pytest.raises(SystemExit) as stopped:
        cli.main(argv((features, folds), out, config) + extra)
    assert stopped.value.code == 2 and message in capsys.readouterr().err
    if case == "existing":
        assert (out / "keep").read_text() == "original"
    else:
        assert not out.exists()
    assert not list(tmp_path.glob(".t6-*"))


def test_success_only_via_injection(tmp_path, training_inputs, test_config, capsys, monkeypatch):
    out = tmp_path / "out"
    real_publish = publish_directory

    def inspect(stage, target):
        assert not target.exists()
        assert read_json(stage / "training_report.json")["integrity"]["model_reload_verification"]
        real_publish(stage, target)

    monkeypatch.setattr("adaptive_ml.models.train.publish_directory", inspect)
    args = argv(training_inputs, out, test_config) + ["--models", "test_static"]
    with pytest.raises(SystemExit):
        cli.main(args)
    assert "Unknown model ID" in capsys.readouterr().err
    assert cli.main(args, _test_registry=failing_registry(None)) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["completed_models"] == ["test_static"] and result["test_only"]
    assert read_json(out / "training_report.json")["models"]["test_static"]["warnings"][0]["fold_id"] == 0
    assert not list(tmp_path.glob(".t6-*"))


@pytest.mark.parametrize("purpose,message", [
    ("engineering", None),
    ("research", "eligible current real data"),
])
def test_default_model_list_is_never_silently_reduced(tmp_path, training_inputs, capsys, purpose, message):
    out = tmp_path / "out"
    args = argv(training_inputs, out)
    args[args.index("--purpose") + 1] = purpose
    if message is None:
        assert cli.main(argv(training_inputs, out, SMOKE)) == 0
        report = read_json(out / "training_report.json")
        assert len(report["run"]["completed_models"]) == 6
        assert all(report["integrity"].values())
        assert all(model["oof_count"] == 50 for model in report["models"].values())
        return
    with pytest.raises(SystemExit) as stopped:
        cli.main(args)
    assert stopped.value.code == 2 and message in capsys.readouterr().err
    assert not out.exists() and not list(tmp_path.glob(".t6-*"))


@pytest.mark.parametrize("operation", ["fit", "predict", "serialize", "reload"])
def test_failed_fold_cleanup(tmp_path, training_inputs, test_config, capsys, operation):
    out = tmp_path / "out"
    with pytest.raises(SystemExit) as stopped:
        cli.main(argv(training_inputs, out, test_config), _test_registry=failing_registry(operation))
    diagnostic = capsys.readouterr()
    assert stopped.value.code == 2 and "test_optimized fold 1" in diagnostic.err and not diagnostic.out
    assert not out.exists() and not list(tmp_path.glob(".t6-*"))


def test_concurrent_training_keeps_one_complete_result(tmp_path, training_inputs, test_config, monkeypatch):
    out = tmp_path / "out"
    barrier = Barrier(2, timeout=10)

    def racing_publish(stage, target):
        barrier.wait()
        publish_directory(stage, target)

    monkeypatch.setattr("adaptive_ml.models.train.publish_directory", racing_publish)

    def run():
        try:
            return cli.main(argv(training_inputs, out, test_config), _test_registry=REGISTRY)
        except SystemExit as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(lambda _: run(), range(2))) == [0, 2]
    assert read_json(out / "training_report.json")["run"]["status"] == "completed"
    assert not list(tmp_path.glob(".t6-*"))


def test_late_empty_target_is_preserved(tmp_path, training_inputs, test_config, monkeypatch):
    out = tmp_path / "out"

    def racing_publish(stage, target):
        target.mkdir()
        publish_directory(stage, target)

    monkeypatch.setattr("adaptive_ml.models.train.publish_directory", racing_publish)
    with pytest.raises(SystemExit) as stopped:
        cli.main(argv(training_inputs, out, test_config), _test_registry=REGISTRY)
    assert stopped.value.code == 2
    assert out.is_dir() and not list(out.iterdir())
    assert not list(tmp_path.glob(".t6-*"))
