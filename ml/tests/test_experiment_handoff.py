from copy import deepcopy
from runpy import run_path
from shutil import copytree

import numpy as np
import pytest

from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.delivery.bundle import APPROVED_BUNDLE_VERSION, export_model_bundle
from adaptive_ml.delivery.refit import refit_approved_models
from adaptive_ml.delivery.reload import load_model_bundle
from adaptive_ml.evaluation.bootstrap import child_draws
from adaptive_ml.experiments.approval import approval_request, run_final_tuning
from adaptive_ml.experiments.artifacts import run_fingerprint
from adaptive_ml.experiments.config import resolve_experiment_config
from adaptive_ml.experiments.evaluation import run_comparison
from adaptive_ml.experiments.nested import run_nested_training
from adaptive_ml.models.artifacts import oof_fingerprint, raw_sha256, write_json, write_jsonl
from adaptive_ml.models.train import run_training
from conftest import CURRENT_BANK, ROOT
from test_nested_training import config, inputs
from training_support import pipeline, read_json, read_jsonl


def test_research_subset_handoff_without_operator_pin(tmp_path):
    # Isolated mock export exercises the real-source branch. Its scores have no research use.
    features, folds = pipeline(tmp_path, children=15, source="real")
    settings = read_json(ROOT / "ml/configs/experiment_smoke.json")
    settings.update(purpose="research", baseline={"training_budget": "full", "evaluation_profile": "full"})
    settings["tuning"]["spaces"]["xgboost"]["n_estimators"] = [2]
    config = resolve_experiment_config(settings)
    baseline, tuned, comparison, final, bundle = (
        tmp_path / name for name in ("models-full", "tuned", "comparison", "final", "bundle")
    )
    run_training(features, folds, config.training, baseline)
    nested = run_nested_training(features, folds, config, tuned)
    evidence = run_comparison(features, folds, baseline, tuned, config, comparison,
                              expected_tuned_fingerprint=nested["run_fingerprint"], trusted_local=True,
                              mode="sequential")
    assert evidence["purpose"] == "research" and len(evidence["models"]) == 6
    assert read_json(comparison / "tuned/evaluation_report.json")["formal_evaluation_eligible"]
    selection = run_final_tuning(features, comparison, config, final, model_ids=["xgboost_optimized"],
                                 expected_comparison_fingerprint=evidence["comparison_fingerprint"])
    request = approval_request(final, expected_final_fingerprint=selection["final_tuning_fingerprint"])
    approval = {**request, "decision": "approved", "reviewer": "test", "review_reference": "unit-test"}
    args = (features, config, comparison, final)
    with pytest.raises(ValueError, match="explicit"):
        refit_approved_models(*args, approval=request, purpose="research")
    changed = deepcopy(approval)
    changed["binding"]["models"] = ["random_forest"]
    with pytest.raises(ValueError, match="does not match"):
        refit_approved_models(*args, approval=changed, purpose="research")
    result = refit_approved_models(*args, approval=approval, purpose="research")
    assert result.configuration["approval_fingerprint"] == fingerprint(approval)
    bank = read_json(CURRENT_BANK)
    manifest = export_model_bundle(result, bundle, bank=bank)
    assert manifest["schema_version"] == APPROVED_BUNDLE_VERSION
    assert manifest["input_provenance"]["source_kind"] == "real"
    assert list(manifest["models"]) == ["xgboost_optimized"]
    vectors = run_path(str(ROOT / "ml/scripts/generate-inference-vectors.py"))["generate_vectors"](
        bundle, expected_model_version=manifest["model_version"], bank=bank, trusted_local=True)
    for case in vectors["cases"].values():
        prediction = case["expected_by_model"]["xgboost_optimized"]
        assert prediction["purpose"] == "research" and prediction["formal_research_eligible"] is True


def test_comparison_final_approval_and_versioned_inference(inputs, config, tmp_path):
    bank = read_json(CURRENT_BANK)
    baseline, tuned, evidence, final, repeat, bundle = (
        tmp_path / name for name in ("baseline", "tuned", "comparison", "final", "repeat", "bundle")
    )
    run_training(*inputs, config.training, baseline)
    tuned_report = run_nested_training(*inputs, config, tuned)
    binding = {"expected_tuned_fingerprint": tuned_report["run_fingerprint"], "trusted_local": True}
    report = run_comparison(*inputs, baseline, tuned, config, evidence, **binding)
    assert len(report["models"]) == 6
    pairs = read_jsonl(evidence / "paired_comparisons.jsonl")
    pooled = [row for row in pairs if row["k"] is None and row["scope"] == "pooled" and row["metric"] == "brier_score"]
    assert len(pooled) == 6 and {row["row_count"] for row in pooled} == {150}
    assert all(row["delta"] == row["tuned"] - row["baseline"] for row in pooled)
    intervals = read_jsonl(evidence / "paired_bootstrap_intervals.jsonl")
    assert len(intervals) == 6 * 4 * 7
    assert {row["k"] for row in intervals} == {None, 0, 3, 5}
    assert {row["replicate_count"] for row in intervals} == {50}
    assert all(row["point_estimate"] == 0 for row in intervals
               if row["model_id"] == "per_level_mean" and row["metric"] == "brier_score")
    def indexed_oof(root):
        return sorted(read_jsonl(root / "random_forest/oof_predictions.jsonl"),
                      key=lambda row: (row["session_id"], row["seq_num"]))

    baseline_rows, tuned_rows = indexed_oof(baseline), indexed_oof(tuned)
    children = [row["child_id"] for row in baseline_rows]
    index, draws = child_draws(children, 50)
    row_deltas = np.asarray([(right["p_predicted"] - right["y_true"])**2 - (left["p_predicted"] - left["y_true"])**2
                             for left, right in zip(baseline_rows, tuned_rows, strict=True)])
    weights = draws[:, [index[child] for child in children]]
    expected_ci = np.percentile(weights @ row_deltas / weights.sum(axis=1), [2.5, 97.5])
    interval = next(row for row in intervals if row["k"] is None and row["metric"] == "brier_score"
                    and row["model_id"] == "random_forest")
    assert (interval["ci_lower"], interval["ci_upper"]) == pytest.approx(expected_ci, abs=1e-15)
    for arm in ("baseline", "tuned"):
        assert (evidence / arm / "calibration_intervals.jsonl").is_file()
        assert (evidence / arm / "report/index.html").is_file()
        assert len(read_jsonl(evidence / arm / "cold_start_predictions.jsonl")) == 75 * 3 * 6
    assert len(read_jsonl(evidence / "fold_settings.jsonl")) == 12

    chosen = ("random_forest", "xgboost_optimized", "per_level_irt")
    kwargs = {"model_ids": chosen, "expected_comparison_fingerprint": report["comparison_fingerprint"]}
    tuned_final = run_final_tuning(inputs[0], evidence, config, final, **kwargs)
    replay = run_final_tuning(inputs[0], evidence, config, repeat, **{**kwargs, "model_ids": chosen[::-1]})
    assert tuned_final == replay and tuned_final["score_use"] == "tuning_only"
    assert tuned_final["selections"]["per_level_irt"] is None
    assert read_json(final / "cost.json")["completed_fits"] == 6
    single = run_final_tuning(inputs[0], evidence, config, tmp_path / "fixed-only",
                              **{**kwargs, "model_ids": ("per_level_mean",)})
    assert single["selections"] == {"per_level_mean": None}

    request = approval_request(final, expected_final_fingerprint=tuned_final["final_tuning_fingerprint"])
    approval = {**request, "decision": "approved", "reviewer": "fixture-reviewer", "review_reference": "fixture-123"}
    digest = fingerprint(approval)
    refit_args = (inputs[0], config, evidence, final)
    with pytest.raises(ValueError, match="explicit"):
        refit_approved_models(*refit_args, approval=request, expected_approval_fingerprint=fingerprint(request))
    changed = deepcopy(approval)
    changed["binding"]["selections"]["random_forest"]["feature_names"].reverse()
    with pytest.raises(ValueError, match="explicit"):
        refit_approved_models(*refit_args, approval=changed, expected_approval_fingerprint=digest)
    with pytest.raises(ValueError, match="does not match"):
        refit_approved_models(*refit_args, approval=changed, expected_approval_fingerprint=fingerprint(changed))
    with pytest.raises(ValueError, match="eligible current real"):
        refit_approved_models(*refit_args, approval=approval, expected_approval_fingerprint=digest, purpose="research")

    refit = refit_approved_models(*refit_args, approval=approval, expected_approval_fingerprint=digest)
    manifest = export_model_bundle(refit, bundle, bank=bank)
    assert manifest["schema_version"] == APPROVED_BUNDLE_VERSION and not manifest["formal_research_eligible"]
    assert manifest["models"]["random_forest"]["ordered_feature_names"] == ["question_difficulty", "history_count"]
    loaded = load_model_bundle(bundle, bank=bank, expected_model_version=manifest["model_version"], trusted_local=True)
    assert loaded["random_forest"].pipeline.named_steps["imputer"].n_features_in_ == 2
    xgb = loaded["xgboost_optimized"].estimator.get_booster()
    assert xgb.num_boosted_rounds() == tuned_final["selections"]["xgboost_optimized"]["parameters"]["n_estimators"]
    assert xgb.attr("best_iteration") is None
    vectors = run_path(str(ROOT / "ml/scripts/generate-inference-vectors.py"))["generate_vectors"](
        bundle, expected_model_version=manifest["model_version"], bank=bank, trusted_local=True,
    )
    assert vectors["schema_version"] == "t9-cross-language-v2"
    for case in vectors["cases"].values():
        for model, rows in case["inputs_by_model"].items():
            matrix = np.asarray([row["values"] for row in rows], dtype=float)
            fitted = refit.models[model].model.predict(matrix)
            predicted = [row["p_correct"] for row in case["expected_by_model"][model]["predictions"]]
            assert fitted == pytest.approx(predicted)
        assert case["expected_by_model"]["per_level_irt"]["irt"] is not None

    altered = copytree(tuned, tmp_path / "bad-tuned")
    bad_manifest = read_json(altered / "manifest.json")
    relative = "random_forest/oof_predictions.jsonl"
    rows = read_jsonl(altered / relative)
    rows[0]["session_id"] = "unknown-evaluation-key"
    write_jsonl(altered / relative, rows)
    bad_manifest["oof_fingerprints"]["random_forest"] = oof_fingerprint(rows)
    bad_manifest["artifact_raw_sha256"][relative] = raw_sha256(altered / relative)
    bad_manifest["run_fingerprint"] = run_fingerprint(bad_manifest)
    write_json(altered / "manifest.json", bad_manifest)
    with pytest.raises(ValueError, match="unknown OOF response key"):
        run_comparison(*inputs, baseline, altered, config, tmp_path / "bad-comparison", trusted_local=True,
                       expected_tuned_fingerprint=bad_manifest["run_fingerprint"])

    with (evidence / "paired_comparisons.jsonl").open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError, match="evidence file changed"):
        refit_approved_models(*refit_args, approval=approval, expected_approval_fingerprint=digest)
