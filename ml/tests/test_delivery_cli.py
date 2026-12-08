import json
import subprocess
import sys

import pytest

from adaptive_ml import cli
from adaptive_ml.delivery import parity
from adaptive_ml.models.registry import REGISTRY
from conftest import CURRENT_BANK, ROOT
from test_split import _pipeline


CONFIG = ROOT / "ml/configs/training_smoke.json"
VERIFIER = ROOT / "ml/scripts/_verify-pipeline.py"
ROUNDS = ["--xgboost-rounds", "xgboost_static=2", "--xgboost-rounds", "xgboost_optimized=3"]


def _refit(features, output, models, *, config=CONFIG, purpose="engineering"):
    return ["refit", "--input", str(features), "--out", str(output), "--config", str(config),
            "--purpose", purpose, "--models", *models]


def _run_receipt(args, capsys):
    assert cli.main(args) == 0
    return json.loads(capsys.readouterr().out)


def test_synthetic_cli_all_models_and_independent_repeat(tmp_path, capsys):
    features = _pipeline(tmp_path, children=5)
    capsys.readouterr()
    logs = tmp_path / "logs"
    logs.mkdir()
    primary = tmp_path / "engineering-bundle-smoke"
    repeated = tmp_path / "engineering-bundle-repeat-smoke"
    receipt = _run_receipt(_refit(features, primary, REGISTRY) + ROUNDS, capsys)
    (logs / "Refit-smoke.log").write_text(json.dumps(receipt), encoding="utf-8")
    binding = ["--input", str(primary), "--expected-model-version", receipt["model_version"], "--trusted-local"]
    for command, stage in (("validate-bundle", "Validate-Bundle"), ("reload-bundle", "Reload-Bundle")):
        outcome = _run_receipt([command, *binding], capsys)
        (logs / f"{stage}-smoke.log").write_text(json.dumps(outcome), encoding="utf-8")
    subprocess.run([sys.executable, str(VERIFIER), "bundle", str(tmp_path), "smoke"], check=True)
    assert _run_receipt(_refit(features, repeated, REGISTRY) + ROUNDS, capsys) == receipt
    subprocess.run([sys.executable, str(VERIFIER), "bundle-repeat", str(primary), str(repeated)], check=True)


def test_fixture_cli_subset_and_reload_guards(tmp_path, capsys):
    features = _pipeline(tmp_path, children=1, source_kind="fixture")
    capsys.readouterr()
    out = tmp_path / "bundle"
    refit = _refit(features, out, ["per_level_mean"]) + ["--bank", str(CURRENT_BANK)]
    receipt = _run_receipt(refit, capsys)
    assert receipt["models"] == ["per_level_mean"]
    assert receipt["formal_research_eligible"] is False
    before = (out / "manifest.json").read_bytes()
    with pytest.raises(SystemExit, match="2"):
        cli.main(refit)
    assert "Bundle output already exists" in capsys.readouterr().err
    assert (out / "manifest.json").read_bytes() == before
    args = ["reload-bundle", "--input", str(out), "--bank", str(CURRENT_BANK)]
    for version, flags, error in (
        (receipt["model_version"], [], "trusted_local"),
        ("t8-eng-" + "0" * 64, ["--trusted-local"], "model_version"),
    ):
        with pytest.raises(SystemExit, match="2"):
            cli.main([*args, "--expected-model-version", version, *flags])
        assert error in capsys.readouterr().err
    args += ["--expected-model-version", receipt["model_version"], "--trusted-local"]
    assert _run_receipt(args, capsys)["models"] == receipt["models"]
    with (out / "training_summary.json").open("ab") as file:
        file.write(b" ")
    with pytest.raises(SystemExit, match="2"):
        cli.main(args)
    assert "SHA-256" in capsys.readouterr().err


@pytest.mark.parametrize(("models", "flags", "purpose", "error"), [
    (["per_level_mean"], [], "research", "Research refit requires refit-approved"),
    (["unknown"], [], "engineering", "Unknown model ID"),
    (["xgboost_static"], [], "engineering", "exactly the requested XGBoost"),
    (["xgboost_static"], ["--xgboost-rounds", "xgboost_static=0"], "engineering", "boosting rounds"),
    (["xgboost_static"], ROUNDS[:2] * 2, "engineering", "Duplicate XGBoost rounds"),
    (["xgboost_static"], ["--xgboost-rounds", "xgboost_static=1.5"], "engineering", "MODEL_ID=INTEGER"),
])
def test_cli_rejects_invalid_requests_before_refit(tmp_path, capsys, models, flags, purpose, error):
    output = tmp_path / "bundle"
    with pytest.raises(SystemExit, match="2"):
        cli.main(_refit(tmp_path / "unused", output, models, purpose=purpose) + flags)
    assert error in capsys.readouterr().err
    assert not output.exists()


def test_cli_rejects_unapproved_configuration_and_real_source(tmp_path, capsys):
    path = tmp_path / "config.json"
    document = json.loads(CONFIG.read_bytes())
    document["model_settings"]["xgboost_static"]["max_rounds"] += 1
    path.write_text(json.dumps(document), encoding="utf-8")
    output = tmp_path / "bundle"
    features = _pipeline(tmp_path, children=1, source_kind="real")
    for config, message in ((path, "approved settings"), (CONFIG, "requires synthetic or fixture")):
        with pytest.raises(SystemExit, match="2"):
            cli.main(_refit(features, output, ["per_level_mean"], config=config))
        assert message in capsys.readouterr().err
        assert not output.exists()


def test_cli_parity_failure_prevents_publication(tmp_path, capsys, monkeypatch):
    features = _pipeline(tmp_path, children=1, source_kind="fixture")
    output = tmp_path / "bundle"

    def reject(*args):
        raise ValueError("Prediction parity failed")

    monkeypatch.setattr(parity, "verify_prediction_parity", reject)
    with pytest.raises(SystemExit, match="2"):
        cli.main(_refit(features, output, ["per_level_mean"]))
    assert "Prediction parity failed" in capsys.readouterr().err
    assert not output.exists()
