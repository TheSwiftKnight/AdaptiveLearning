import json
from dataclasses import replace
from shutil import copytree

import numpy as np
import pytest

from adaptive_ml.data.split import load_splits
from adaptive_ml.experiments import nested, search
from adaptive_ml.experiments.artifacts import load_tuned_fold_model
from adaptive_ml.experiments.config import resolve_experiment_config
from adaptive_ml.models.registry import REGISTRY
from adaptive_ml.models.train import validate_oof
from adaptive_ml.models.xgboost_models import XGBoostFoldModel
from conftest import ROOT
from test_split import _pipeline, _rewrite_valid_derivative, _run
from training_support import pipeline, read_json, read_jsonl


@pytest.fixture(scope="module")
def inputs(tmp_path_factory):
    root = tmp_path_factory.mktemp("t10-inputs")
    features = _pipeline(root, 15)
    return features, _run("split", root / "folds", input=features, mode="smoke", n_splits=2)


@pytest.fixture
def config():
    document = json.loads((ROOT / "ml/configs/experiment_full.json").read_bytes())
    document["baseline"] = {"training_budget": "smoke", "evaluation_profile": "smoke"}
    document["feature_sets"] = {
        "logistic_regression": [{"kind": "optimized"}, {"kind": "custom", "columns": ["seq_num", "age_month"]}],
        "random_forest": [{"kind": "custom", "columns": ["history_count", "question_difficulty"]}],
        "xgboost_static": [{"kind": "custom", "columns": ["seq_num", "question_difficulty"]}],
        "xgboost_optimized": [{"kind": "custom", "columns": ["historical_accuracy", "age_month", "seq_num"]}],
    }
    document["tuning"].update(outer_folds=2, inner_folds=2, seed=202,
                              search={"strategy": "grid", "max_trials_per_feature_set": 2},
                              spaces={"logistic_regression": {"C": [0.1, 1.0]},
                                      "random_forest": {"n_estimators": [2]},
                                      "xgboost": {"n_estimators": [1, 2]}})
    return resolve_experiment_config(document)


@pytest.mark.parametrize("source", ["fixture", "synthetic"])
def test_research_nested_rejects_engineering_sources(tmp_path, source):
    features, folds = pipeline(tmp_path, source=source)
    document = read_json(ROOT / "ml/configs/experiment_full.json")
    document["purpose"] = "research"
    out = tmp_path / "tuned"
    config = resolve_experiment_config(document)
    with pytest.raises(ValueError, match="eligible current real"):
        nested.run_nested_training(features, folds, config, out)
    assert not out.exists()


def test_grid_and_random_are_bounded_and_reproducible(config):
    policy = config.tuning
    assert search.parameter_candidates(policy, "xgboost") == ({"n_estimators": 1}, {"n_estimators": 2})
    spaces = {"xgboost": {"max_depth": (2, 3, 4), "n_estimators": (1, 2, 3, 4)}}
    with pytest.raises(ValueError, match="exceeds"):
        search.parameter_candidates(replace(policy, spaces=spaces), "xgboost")
    random = replace(policy, spaces=spaces, strategy="random")
    draw = search.parameter_candidates(random, "xgboost")
    assert len(draw) == 2 and draw[0] != draw[1]
    assert all(item["max_depth"] in (2, 3, 4) and 1 <= item["n_estimators"] <= 4 for item in draw)
    assert draw == search.parameter_candidates(random, "xgboost")
    assert draw != search.parameter_candidates(replace(random, seed=203), "xgboost")


def test_nested_isolation_pooled_scores_oof_and_custom_reload(inputs, config, tmp_path, monkeypatch):
    split = load_splits(*inputs)
    events, actual_fits = [], []
    fit_model = search.fit_model

    def audit_fit(spec, configuration, seed, model_inputs, projection, rounds):
        actual_fits.append((spec.model_id, seed, model_inputs.fold_id, set(model_inputs.groups), rounds))
        return fit_model(spec, configuration, seed, model_inputs, projection, rounds)

    def forbidden_early_stop(*args, **kwargs):
        pytest.fail("Tuned XGBoost attempted to call Baseline early stopping")

    monkeypatch.setattr(search, "fit_model", audit_fit)
    monkeypatch.setattr(nested, "fit_model", audit_fit)
    monkeypatch.setattr(XGBoostFoldModel, "fit", forbidden_early_stop)
    out = tmp_path / "nested"
    report = nested.run_nested_training(*inputs, config, out, progress=events.append)
    run = read_json(out / "manifest.json")
    assert run["models"] == sorted(REGISTRY) and not run["formal_research_eligible"]
    assert report["cost"]["planned_fits"] == report["cost"]["completed_fits"] == len(actual_fits) == 48
    assert (events[-1]["completed_fits"], events[-1]["planned_fits"]) == (48, 48)
    assert events == read_jsonl(out / "progress.jsonl")
    fit_events = [event for event in events if event["phase"] in {"inner_fit", "outer_refit"}]
    binding = [read_json(out / f"inner_splits/fold_{fold}.json") for fold in range(2)]
    for event, (model_id, seed, fit_fold, observed_groups, rounds) in zip(fit_events, actual_fits, strict=True):
        fold = event["outer_fold"]
        outer = split.get_fold(fold)
        assert event["model_id"] == model_id and event["seed"] == seed
        assert not observed_groups & outer.test_children
        if event["phase"] == "inner_fit":
            inner_fold = event["inner_fold"]
            assert fit_fold == inner_fold and seed == 203 + fold + inner_fold
            children = {row["child_id"] for row in binding[fold]["child_assignments"]
                        if row["validation_fold"] == inner_fold}
            assert observed_groups == outer.train_children - children
        else:
            assert observed_groups == outer.train_children and fit_fold == fold
        if model_id.startswith("xgboost_"):
            assert rounds in (1, 2)
    oof = {model: read_jsonl(out / model / "oof_predictions.jsonl") for model in REGISTRY}
    validate_oof(oof, split)
    assert {len(rows) for rows in oof.values()} == {150}

    for fold in range(2):
        xgb_parameters = []
        for model in REGISTRY:
            folder = out / model / f"fold_{fold}"
            manifest = read_json(folder / "fold_manifest.json")
            assert manifest["inner_split_fingerprint"] == run["inner_split_fingerprints"][fold]
            if model in config.feature_sets:
                candidates = read_jsonl(folder / "search.jsonl")
                assert len(candidates) == report["candidates_per_outer_fold"][model]
                assert min(candidates, key=lambda item: config.tuning.rank_key(
                    item["score"], item["feature_names"], item["parameters"],
                )) == manifest["selection"]
                for candidate in candidates:
                    assert candidate["score"] == pytest.approx(np.average(
                        [entry["metrics"]["brier_score"] for entry in candidate["inner_folds"]],
                        weights=[entry["validation_response_count"] for entry in candidate["inner_folds"]],
                    ), abs=1e-15)
                if model.startswith("xgboost_"):
                    xgb_parameters.append([candidate["parameters"] for candidate in candidates])
                    diagnostic = manifest["training_diagnostics"]
                    assert diagnostic["final_boosted_rounds"] == manifest["selection"]["parameters"]["n_estimators"]
                    assert diagnostic["final_fit_used_early_stopping"] is False
                    assert diagnostic["final_fit_used_eval_set"] is False
            else:
                assert manifest["selection"] is None and manifest["seed"] == 42 + fold
                assert not (folder / "search.jsonl").exists()
        assert xgb_parameters[0] == xgb_parameters[1]

    model = "xgboost_optimized"
    fold = load_tuned_fold_model(out, model, 0, expected_run_fingerprint=run["run_fingerprint"], trusted_local=True)
    assert fold.model.estimator.get_booster().feature_names == ["age_month", "seq_num", "historical_accuracy"]
    values, _, _ = fold.predict_records(split.get_fold(0).test_records)
    assert values == pytest.approx([row["p_predicted"] for row in oof[model] if row["fold_id"] == 0], abs=1e-7)
    rf = load_tuned_fold_model(out, "random_forest", 0, expected_run_fingerprint=run["run_fingerprint"], trusted_local=True)
    assert rf.model.pipeline.adaptive_ml_feature_names == ("question_difficulty", "history_count")
    assert rf.model.pipeline.named_steps["imputer"].n_features_in_ == 2
    with pytest.raises(ValueError, match="trusted local"):
        load_tuned_fold_model(out, model, 0, expected_run_fingerprint=run["run_fingerprint"])
    artifact = out / rf.manifest["artifact_path"]
    artifact.write_bytes(artifact.read_bytes() + b"tampered")
    with pytest.raises(ValueError, match="raw SHA-256"):
        load_tuned_fold_model(out, "random_forest", 0, expected_run_fingerprint=run["run_fingerprint"], trusted_local=True)


def test_random_run_replays_and_outer_test_mutation_does_not_change_search(inputs, config, tmp_path):
    tuning = replace(config.tuning, strategy="random", max_trials_per_feature_set=1,
                     primary_metric="sequential_log_loss")
    config = replace(config, tuning=tuning)
    original, repeat, changed = (tmp_path / name for name in ("original", "repeat", "changed"))
    first = nested.run_nested_training(*inputs, config, original)
    second = nested.run_nested_training(*inputs, config, repeat)
    assert first["run_fingerprint"] == second["run_fingerprint"]
    assert first["cost"]["completed_fits"] == second["cost"]["completed_fits"] == 32
    original_split = load_splits(*inputs)
    held_out = original_split.get_fold(0).test_records[-1]
    features = copytree(inputs[0], tmp_path / "changed-features")
    rows = read_jsonl(features / "features.jsonl")
    target = next(row for row in rows if (row["session_id"], row["seq_num"]) ==
                  (held_out["session_id"], held_out["seq_num"]))
    target["target"]["is_correct"] = not target["target"]["is_correct"]
    target["features"]["historical_accuracy"] = 0.123
    _rewrite_valid_derivative(features, rows)
    folds = _run("split", tmp_path / "changed-folds", input=features, mode="smoke", n_splits=2)
    assert load_splits(features, folds).response_folds == original_split.response_folds
    third = nested.run_nested_training(features, folds, config, changed)
    assert third["run_fingerprint"] != first["run_fingerprint"]
    for model in config.feature_sets:
        left, right = (root / model / "fold_0" for root in (original, changed))
        assert (left / "search.jsonl").read_bytes() == (right / "search.jsonl").read_bytes()
        left_fold, right_fold = (read_json(path / "fold_manifest.json") for path in (left, right))
        assert left_fold["selection"] == right_fold["selection"]
        assert left_fold["artifact_raw_sha256"] == right_fold["artifact_raw_sha256"]
        assert left_fold["selection"]["score"] == left_fold["selection"]["pooled_metrics"]["log_loss"]


def test_failure_retains_candidates_and_diagnostics_without_publication(inputs, config, tmp_path, monkeypatch):
    fit_model = search.fit_model
    calls = 0

    def fail_after_one_trial(*args):
        nonlocal calls
        calls += 1
        if calls == 3:
            raise RuntimeError("injected candidate failure")
        return fit_model(*args)

    monkeypatch.setattr(search, "fit_model", fail_after_one_trial)
    out = tmp_path / "no-publish"
    with pytest.raises(ValueError, match="inner_fit.*injected candidate failure"):
        nested.run_nested_training(*inputs, config, out)
    assert not out.exists()
    stage, = tmp_path.glob(".t10-*")
    diagnostic = read_json(stage / "failure.json")
    assert (diagnostic["outer_fold"], diagnostic["inner_fold"], diagnostic["completed_fits"]) == (0, 0, 2)
    assert diagnostic["model_id"] == "logistic_regression" and diagnostic["status"] == "failed"
    assert len(read_jsonl(stage / "logistic_regression/fold_0/search.jsonl")) == 1


def test_mismatched_t5_folds_and_insufficient_inner_groups(inputs, config, tmp_path):
    bad = replace(config, tuning=replace(config.tuning, outer_folds=3))
    with pytest.raises(ValueError, match="validated T5 assignments"):
        nested.run_nested_training(*inputs, bad, tmp_path / "mismatch")
    with pytest.raises(ValueError, match="fewer than 2 children"):
        search.inner_partitions(({"child_id": "only-child"},), 2)
