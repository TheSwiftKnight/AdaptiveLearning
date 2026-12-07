import json

import pytest

from adaptive_ml import cli
from adaptive_ml.experiments import approval, evaluation, nested
from conftest import ROOT


SMOKE = str(ROOT / "ml/configs/experiment_smoke.json")


@pytest.mark.parametrize("profile,expected", [("smoke", 90), ("full", 1630)])
def test_validate_experiment_config(profile, expected, capsys):
    path = ROOT / f"ml/configs/experiment_{profile}.json"
    assert cli.main(["validate-experiment-config", "--config", str(path)]) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["planned_nested_fits"] == expected
    assert receipt["resolved_config"]["baseline"]["training"]["budget"] == profile
    assert receipt["resolved_config"]["formal_research_eligible"] is False


def test_nested_progress_is_separate_and_exclusive(tmp_path, monkeypatch, capsys):
    def run(features, folds, config, out, *, progress):
        assert (features.name, folds.name, out.name) == ("features", "folds", "nested")
        assert config.tuning.inner_folds == 2
        progress({"completed_fits": 0, "planned_fits": 90})
        progress({"completed_fits": 90, "planned_fits": 90})
        return {"run_fingerprint": "nested-fixture"}

    monkeypatch.setattr(nested, "run_nested_training", run)
    progress = tmp_path / "progress.txt"
    args = ["train-nested", "--input", str(tmp_path / "features"), "--folds", str(tmp_path / "folds"),
            "--out", str(tmp_path / "nested"), "--config", SMOKE, "--progress-file", str(progress)]
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out) == {"run_fingerprint": "nested-fixture"}
    assert progress.read_text().splitlines() == ["fits 0 90", "fits 90 90"]
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2
    assert progress.read_text().splitlines() == ["fits 0 90", "fits 90 90"]


def test_compare_and_final_require_explicit_bindings(monkeypatch, capsys):
    def compare(features, folds, baseline, tuned, config, out, **options):
        assert [path.name for path in (features, folds, baseline, tuned, out)] == [
            "features", "folds", "baseline", "tuned", "compared",
        ]
        assert options == {"expected_tuned_fingerprint": "anchor", "mode": "both", "trusted_local": True}
        return {"comparison_fingerprint": "comparison"}

    def final(features, comparison, config, out, **options):
        assert (features.name, comparison.name, out.name) == ("features", "compared", "final")
        assert options == {"model_ids": ["per_level_irt", "random_forest"],
                           "expected_comparison_fingerprint": "comparison"}
        return {"final_tuning_fingerprint": "final"}

    monkeypatch.setattr(evaluation, "run_comparison", compare)
    monkeypatch.setattr(approval, "run_final_tuning", final)
    assert cli.main(["compare-experiment", "--input", "features", "--folds", "folds", "--baseline", "baseline",
                     "--tuned", "tuned", "--trusted-local", "--expected-tuned-fingerprint", "anchor",
                     "--out", "compared", "--config", SMOKE]) == 0
    assert json.loads(capsys.readouterr().out)["comparison_fingerprint"] == "comparison"
    args = ["tune-final", "--input", "features", "--comparison", "compared", "--out", "final", "--config", SMOKE,
            "--expected-comparison-fingerprint", "comparison"]
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2
    assert cli.main(args + ["--models", "per_level_irt", "random_forest"]) == 0
    assert json.loads(capsys.readouterr().out)["final_tuning_fingerprint"] == "final"


def test_approval_request_remains_unsigned_and_never_overwrites(tmp_path, monkeypatch, capsys):
    def request(path, *, expected_final_fingerprint):
        assert path.name == "final" and expected_final_fingerprint == "final-pin"
        return {"schema_version": "t10-manual-approval-v1", "binding": {"models": ["per_level_irt"]}}

    monkeypatch.setattr(approval, "approval_request", request)
    out = tmp_path / "request.json"
    args = ["request-approval", "--final", str(tmp_path / "final"), "--expected-final-fingerprint", "final-pin",
            "--out", str(out)]
    assert cli.main(args) == 0
    result = json.loads(out.read_bytes())
    assert result == json.loads(capsys.readouterr().out) and "decision" not in result
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2
    assert json.loads(out.read_bytes()) == result
