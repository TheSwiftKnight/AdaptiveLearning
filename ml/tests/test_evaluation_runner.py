import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from statistics import stdev
from threading import Barrier
from types import SimpleNamespace

import joblib
import pytest

from adaptive_ml import cli
from adaptive_ml.evaluation import runner
from adaptive_ml.evaluation.comparison import OPTIMIZED, PAIRS, STATIC, xgboost_diagnostics
from adaptive_ml.evaluation.config import EvaluationConfig
from adaptive_ml.evaluation.inputs import Response, load_evaluation_inputs
from adaptive_ml.evaluation.report import BOOTSTRAP_TABLE_KEYS, TABLE_KEYS
from adaptive_ml.evaluation.sequential import sequential_tables
from adaptive_ml.models.artifacts import raw_sha256
from adaptive_ml.models.registry import REGISTRY
from adaptive_ml.models.sklearn_models import SklearnFoldModel
from test_evaluation_inputs import CONFIG, LOGISTIC, MEAN, make_run, training_run
from test_evaluation_metrics import PROFILE
from training_support import read_json, read_jsonl


def _rows(table, **fields):
    return [row for row in table if all(row[key] == value for key, value in fields.items())]


def _example(model_ids=(MEAN, LOGISTIC)):
    return SimpleNamespace(
        models=model_ids,
        responses=(
            Response("s1", 1, "c1", 0, 1, 0), Response("s1", 2, "c1", 0, 3, 0),
            Response("s2", 1, "c2", 1, 1, 0), Response("s3", 1, "c2", 1, 3, 1),
        ),
        probabilities={model: (0.1, 0.4, 0.9, 0.7) if model == MEAN else (0.1, 0.3, 0.8, 0.9)
                       for model in model_ids},
        training_report={"run": {"actual_fold_count": 2}},
    )


def test_pooled_fold_level_and_fold_summary():
    tables, _ = sequential_tables(_example())
    rows = tables["sequential_metrics.jsonl"]

    def metric(scope, scope_id, metric, statistic="point"):
        row, = _rows(rows, model_id=MEAN, scope=scope, scope_id=scope_id, metric=metric, statistic=statistic)
        return row

    assert metric("pooled", None, "roc_auc")["value"] == pytest.approx(2 / 3)
    assert metric("fold", 1, "roc_auc")["value"] == 0
    single = metric("fold", 0, "roc_auc")
    assert (single["row_count"], single["child_count"], single["session_count"]) == (2, 1, 1)
    assert single["value"] is None and single["reason"] == "single_class"
    mean = metric("fold_summary", None, "roc_auc", "mean")
    assert (mean["value"], mean["valid_fold_count"], mean["undefined_fold_count"]) == (0, 1, 1)
    sd = metric("fold_summary", None, "roc_auc", "sample_sd")
    assert sd["value"] is None and sd["reason"] == "insufficient_defined_folds"
    fold_losses = [(0.1**2 + 0.4**2) / 2, (0.9**2 + 0.3**2) / 2]
    assert metric("fold_summary", None, "brier_score", "mean")["value"] == pytest.approx(sum(fold_losses) / 2)
    assert metric("fold_summary", None, "brier_score", "sample_sd")["value"] == pytest.approx(stdev(fold_losses))
    assert metric("level", 1, "brier_score")["value"] == pytest.approx(0.41)
    empty = metric("level", 2, "brier_score")
    assert empty["value"] is None and empty["reason"] == "empty_subset" and empty["row_count"] == 0
    assert {row["scope_id"] for row in _rows(rows, scope="level")} == {1, 2, 3, 4, 5}


def test_point_estimates_use_directed_pairs_and_common_denominator():
    tables, absent = sequential_tables(_example(tuple(REGISTRY)))
    assert not absent and len(set(PAIRS)) == len({frozenset(pair) for pair in PAIRS}) == 10
    paired = tables["paired_comparisons.jsonl"]
    assert len(paired) == 10 * 8 * 7
    pooled = _rows(paired, scope="pooled", right_model_id=MEAN, left_model_id=LOGISTIC)
    brier, = _rows(pooled, metric="brier_score")
    auc, = _rows(pooled, metric="roc_auc")
    slope, = _rows(pooled, metric="calibration_slope")
    assert brier["direction"] == "lower" and brier["row_count"] == 4
    assert brier["delta"] == pytest.approx(brier["left_value"] - brier["right_value"])
    assert auc["direction"] == "higher" and auc["delta"] > 0
    assert slope["direction"] == "ideal" and slope["ideal_value"] == 1
    assert slope["delta"] is None and slope["left_reason"] == "complete_separation"
    assert set(row["scope"] for row in paired) == {"pooled", "fold", "level"}


def test_calibration_histogram_and_child_session_tables():
    tables, absent = sequential_tables(_example())
    assert len(absent) == 9
    bins = _rows(tables["calibration_bins.jsonl"], model_id=MEAN, scope="pooled")
    hist = _rows(tables["probability_histogram.jsonl"], model_id=LOGISTIC, scope="pooled")
    assert sum(row["count"] for row in bins) == 4
    assert len(hist) == 10 and sum(row["count"] for row in hist) == 4
    assert hist[3]["lower_bound"] == 0.3 and hist[3]["count"] == 1
    ece = sum(row["count"] * abs(row["mean_predicted_probability"] - row["observed_positive_rate"])
              for row in bins) / 4
    metric, = _rows(tables["sequential_metrics.jsonl"], model_id=MEAN, scope="pooled", metric="ece")
    assert metric["value"] == pytest.approx(ece)
    assert not _rows(tables["calibration_bins.jsonl"], scope="level", scope_id=2)
    entities = tables["entity_summaries.jsonl"]
    child, = _rows(entities, scope="child", scope_id="c2", model_id=MEAN)
    assert (child["row_count"], child["session_count"], child["child_count"]) == (2, 2, 1)
    assert child["brier_sum"] == pytest.approx(0.9)
    assert child["correct_prediction_count"] == 1
    session, = _rows(entities, scope="session", scope_id="s3", model_id=MEAN)
    assert session["child_id"] == "c2" and session["row_count"] == 1


def _snapshot(paths):
    return {file: raw_sha256(file) for path in paths for file in path.rglob("*") if file.is_file()}


def test_run_is_reproducible_read_only_and_never_fits_or_loads_estimators(training_run, tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Estimator fit/serialization/reload during evaluation")

    monkeypatch.setattr(joblib, "load", unexpected)
    monkeypatch.setattr(joblib, "dump", unexpected)
    monkeypatch.setattr(SklearnFoldModel, "fit", unexpected)
    monkeypatch.setattr(SklearnFoldModel, "predict", unexpected)
    before = _snapshot(training_run)
    first, second, subset, profile = (tmp_path / name for name in ("first", "second", "subset", "profile"))
    config = replace(CONFIG, models=None)
    result = runner.run_evaluation(*training_run, config, first)
    assert result == runner.run_evaluation(*training_run, replace(config, models=(MEAN, LOGISTIC)), second)
    assert result["status"] == "completed" and result["requested_scope_complete"]
    assert not result["formal_evaluation_eligible"] and not result["training_test_only"]
    assert not result["six_model_coverage"] and not result["training_comparison_complete"]
    assert result["training_budget"] == "smoke" and result["evaluation_profile"] == "full"
    assert result["verified_fold_model_count"] == 10 and result["verified_training_oof_count"] == 100
    manifest = read_json(first / "manifest.json")
    assert set(manifest["tables"]) == TABLE_KEYS.keys() | BOOTSTRAP_TABLE_KEYS.keys()
    files = {file.relative_to(first).as_posix() for file in first.rglob("*") if file.is_file()}
    assert files == manifest["artifact_raw_sha256"].keys() | {"manifest.json"}
    for name in files:
        assert (first / name).read_bytes() == (second / name).read_bytes()
        if name != "manifest.json":
            assert raw_sha256(first / name) == manifest["artifact_raw_sha256"][name]
    subset_result = runner.run_evaluation(*training_run, CONFIG, subset)
    assert subset_result["evaluated_oof_count"] == 50 and subset_result["verified_training_oof_count"] == 100
    assert subset_result["evaluation_run_fingerprint"] != result["evaluation_run_fingerprint"]
    assert len(read_json(subset / "evaluation_report.json")["unrequested_comparisons"]) == 10
    other = runner.run_evaluation(*training_run, replace(config, profile="smoke"), profile)
    assert other["evaluation_run_fingerprint"] != result["evaluation_run_fingerprint"]
    for name in TABLE_KEYS:
        assert (first / name).read_bytes() == (profile / name).read_bytes()
    assert before == _snapshot(training_run)


def _arguments(sources, out, *extra, purpose="engineering"):
    features, folds, training = map(str, sources)
    return ["evaluate", "--input", features, "--folds", folds, "--training", training,
            "--config", str(PROFILE), "--purpose", purpose, "--out", str(out), *extra]


def test_cli_success_one_summary(training_run, tmp_path, capsys):
    assert cli.main(_arguments(training_run, tmp_path / "out", "--models", MEAN)) == 0
    captured = capsys.readouterr()
    assert len(captured.out.splitlines()) == 1
    assert json.loads(captured.out)["model_ids"] == [MEAN]
    assert captured.err == ""


@pytest.mark.parametrize(("extra", "purpose", "diagnostic"), [
    ((), "research", "Research evaluation requires"),
    (("--mode", "invalid"), "engineering", "invalid choice"),
    (("--mode", "cold-start"), "research", "Research evaluation requires"),
    (("--models", "test_dummy"), "engineering", "Unknown model"),
    (("--models", MEAN, MEAN), "engineering", "Duplicate model"),
    (("--models", "per_level_irt"), "engineering", "belong to the training run"),
])
def test_cli_rejects_invalid_requests(training_run, tmp_path, capsys, extra, purpose, diagnostic):
    out = tmp_path / "out"
    with pytest.raises(SystemExit) as exc:
        cli.main(_arguments(training_run, out, *extra, purpose=purpose))
    captured = capsys.readouterr()
    assert exc.value.code == 2 and diagnostic in captured.err and not captured.out and not out.exists()


@pytest.mark.parametrize("argument", ["--input", "--folds", "--training", "--config", "--purpose", "--out"])
def test_cli_requires_arguments(training_run, tmp_path, argument, capsys):
    argv = _arguments(training_run, tmp_path / "out")
    index = argv.index(argument)
    with pytest.raises(SystemExit) as exc:
        cli.main(argv[:index] + argv[index + 2:])
    assert exc.value.code == 2 and argument in capsys.readouterr().err


def test_existing_and_nested_outputs_are_protected(training_run, tmp_path):
    path = tmp_path / "existing"
    path.mkdir()
    (path / "marker").write_bytes(b"original")
    before = _snapshot(training_run)
    with pytest.raises(ValueError, match="already exists"):
        runner.run_evaluation(*training_run, CONFIG, path)
    for source in training_run:
        nested = source / "nested" / "result"
        with pytest.raises(ValueError, match="must be outside"):
            runner.run_evaluation(*training_run, CONFIG, nested)
        assert not nested.parent.exists()
    assert before == _snapshot(training_run)
    assert (path / "marker").read_bytes() == b"original"


@pytest.mark.parametrize("fault", ["metric", "serialize", "publish"])
def test_failed_evaluation_leaves_no_partial_output(training_run, tmp_path, monkeypatch, fault):
    out = tmp_path / "out"

    def fail(*args):
        if fault == "serialize":
            (args[0] / "partial.json").write_bytes(b"started")
        raise OSError("injected failure")

    operation = {"metric": "sequential_tables", "serialize": "write_evaluation", "publish": "publish_directory"}
    monkeypatch.setattr(runner, operation[fault], fail)
    with pytest.raises(OSError, match="injected failure"):
        runner.run_evaluation(*training_run, CONFIG, out)
    assert list(tmp_path.iterdir()) == []


def test_concurrent_publications_cannot_replace_the_winner(training_run, tmp_path, monkeypatch):
    barrier = Barrier(2, timeout=15)
    publish = runner.publish_directory
    out = tmp_path / "out"

    def synchronized(stage, destination):
        barrier.wait()
        publish(stage, destination)

    def evaluate(profile):
        try:
            return runner.run_evaluation(*training_run, replace(CONFIG, profile=profile), out)
        except OSError:
            return None

    monkeypatch.setattr(runner, "publish_directory", synchronized)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [result for result in executor.map(evaluate, ("full", "smoke")) if result is not None]
    assert len(results) == 1
    assert read_json(out / "evaluation_config.json")["profile"] == results[0]["evaluation_profile"]
    assert [path.name for path in tmp_path.iterdir()] == ["out"]


def test_corruption_is_rejected_before_scoring(training_run, tmp_path, monkeypatch):
    import shutil

    features, folds, source = training_run
    damaged = shutil.copytree(source, tmp_path / "damaged")
    (damaged / LOGISTIC / "oof_predictions.jsonl").unlink()
    monkeypatch.setattr(runner, "sequential_tables", lambda inputs: pytest.fail("Scored damaged training run"))
    with pytest.raises(ValueError, match="missing or unexpected"):
        runner.run_evaluation(features, folds, damaged, CONFIG, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_xgboost_diagnostics_use_training_policy_and_detect_invalid_split(tmp_path):
    paths = make_run(tmp_path, children=7, models=(STATIC, OPTIMIZED))
    inputs = load_evaluation_inputs(*paths, EvaluationConfig("full", "engineering"))
    diagnostics = xgboost_diagnostics(inputs)
    assert diagnostics["shared_policy_verified"] and diagnostics["comparison_requested"]
    assert diagnostics["training_budget"] == "smoke" and diagnostics["early_stopping_patience"] == 4
    assert all(set(fold["models"]) == {STATIC, OPTIMIZED} for fold in diagnostics["folds"])
    item = inputs.training_report["folds"][STATIC][0]["training_diagnostics"]
    item["inner_split_fingerprint"] = "0" * 64
    with pytest.raises(ValueError, match="split or round policy"):
        xgboost_diagnostics(inputs)
