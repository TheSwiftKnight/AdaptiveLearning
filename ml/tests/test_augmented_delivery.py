"""Real-only selection -> augmented fit, bundle reload, and game export."""

from copy import deepcopy
from runpy import run_path
from shutil import copytree
import shutil
import subprocess

import numpy as np
import pytest

from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.delivery.augmented import refit_augmented_lr
from adaptive_ml.delivery.bundle import AUGMENTED_BUNDLE_VERSION, export_model_bundle
from adaptive_ml.delivery.portable_lr import export_portable_lr, predict_portable_lr
from adaptive_ml.delivery.refit import refit_approved_models
from adaptive_ml.delivery.reload import load_model_bundle, validate_model_bundle
from adaptive_ml.experiments.approval import approval_request, run_final_tuning
from adaptive_ml.experiments.config import resolve_experiment_config
from adaptive_ml.experiments.evaluation import run_comparison
from adaptive_ml.experiments.nested import run_nested_training
from adaptive_ml.features.artifacts import _identity, load_feature_dataset
from adaptive_ml.features.dataset import feature_dataset_fingerprint
from adaptive_ml.models.artifacts import raw_sha256, write_json, write_jsonl
from adaptive_ml.models.train import run_training
from conftest import CURRENT_BANK, ROOT
from test_split import _pipeline
from training_support import pipeline, read_json, read_jsonl


@pytest.fixture(scope="module")
def transfer(tmp_path_factory):
    root = tmp_path_factory.mktemp("augmented-delivery")
    source, folds = pipeline(root / "source", children=15, source="real")
    target = _pipeline(root / "target", children=16, source_kind="synthetic")
    settings = read_json(ROOT / "ml/configs/experiment_smoke.json")
    settings.update(purpose="research", baseline={"training_budget": "full", "evaluation_profile": "full"})
    settings["tuning"]["spaces"]["xgboost"]["n_estimators"] = [2]
    settings["tuning"]["spaces"]["logistic_regression"] = {"C": [0.1], "class_weight": [None]}
    config = resolve_experiment_config(settings)
    baseline, tuned, comparison, final = (root / name for name in ("baseline", "tuned", "comparison", "final"))
    run_training(source, folds, config.training, baseline)
    nested = run_nested_training(source, folds, config, tuned)
    evidence = run_comparison(source, folds, baseline, tuned, config, comparison,
                              expected_tuned_fingerprint=nested["run_fingerprint"], trusted_local=True,
                              mode="sequential")
    selection = run_final_tuning(source, comparison, config, final, model_ids=["logistic_regression"],
                                 expected_comparison_fingerprint=evidence["comparison_fingerprint"])
    request = approval_request(final, expected_final_fingerprint=selection["final_tuning_fingerprint"])
    approval = {**request, "decision": "approved", "reviewer": "fixture", "review_reference": "test fixture"}
    result = refit_augmented_lr(source, target, config, comparison, final, approval=approval)
    bank = read_json(CURRENT_BANK)
    manifest = export_model_bundle(result, root / "bundle", bank=bank)
    return root, source, target, config, comparison, final, approval, result, bank, manifest


def test_two_dataset_bindings_and_fitted_parameters(transfer):
    root, source, target, config, comparison, final, approval, result, bank, manifest = transfer
    assert manifest["schema_version"] == AUGMENTED_BUNDLE_VERSION
    assert manifest["purpose"] == "engineering" and not manifest["formal_research_eligible"]
    assert result.configuration["approval"]["binding"]["dataset"] == load_feature_dataset(source).provenance["feature_dataset_fingerprint"]
    assert result.configuration["target_binding"]["dataset"] == load_feature_dataset(target).provenance["feature_dataset_fingerprint"]
    assert result.dataset_summary["response_count"] == 160
    models = load_model_bundle(root / "bundle", expected_model_version=manifest["model_version"], bank=bank,
                                trusted_local=True)
    fitted = models["logistic_regression"].pipeline
    assert fitted.named_steps["model"].C == 0.1
    assert fitted.named_steps["scaler"].n_samples_seen_ == 160
    assert fitted.named_steps["imputer"].n_features_in_ == 15
    with pytest.raises(ValueError, match="eligible current real"):
        refit_approved_models(target, config, comparison, final, approval=approval)


def test_portable_coefficients_and_reference_vectors(transfer):
    root, _, target, _, _, _, _, result, bank, manifest = transfer
    portable = export_portable_lr(root / "bundle", model_version=manifest["model_version"], bank=bank)
    vectors = run_path(str(ROOT / "ml/scripts/generate-inference-vectors.py"))["generate_vectors"](
        root / "bundle", expected_model_version=manifest["model_version"], bank=bank, trusted_local=True)
    assert vectors["schema_version"] == "t9-cross-language-v2"
    for case in vectors["cases"].values():
        expected = case["expected_by_model"]["logistic_regression"]["predictions"]
        actual = [predict_portable_lr(portable, row["values"])
                  for row in case["inputs_by_model"]["logistic_regression"]]
        np.testing.assert_allclose(actual, [row["p_correct"] for row in expected], atol=1e-12, rtol=0)
    malformed = deepcopy(portable)
    malformed["scaler_scale"][0] = 0
    with pytest.raises(ValueError, match="Invalid portable"):
        predict_portable_lr(malformed, [None] * 15)


@pytest.mark.parametrize("change", ["target", "tuning", "research"])
def test_changed_transfer_binding_rejected(transfer, tmp_path, change):
    root, _, _, _, _, _, _, _, bank, _ = transfer
    bundle = copytree(root / "bundle", tmp_path / "bundle")
    manifest = read_json(bundle / "manifest.json")
    document = read_json(bundle / "refit_config.json")
    if change == "target":
        document["target_binding"]["dataset"] = "0" * 64
    elif change == "tuning":
        document["tuning_provenance"]["feature_dataset_fingerprint"] = "0" * 64
    else:
        manifest.update(purpose="research", formal_research_eligible=True)
    write_json(bundle / "refit_config.json", document)
    manifest["artifact_raw_sha256"]["refit_config.json"] = raw_sha256(bundle / "refit_config.json")
    manifest["refit_configuration_fingerprint"] = fingerprint(document)
    identity = {key: value for key, value in manifest.items() if key not in ("bundle_fingerprint", "model_version")}
    manifest.update(bundle_fingerprint=fingerprint(identity), model_version=f"t8-eng-{fingerprint(identity)}")
    write_json(bundle / "manifest.json", manifest)
    with pytest.raises(ValueError):
        validate_model_bundle(bundle, expected_model_version=manifest["model_version"], bank=bank, trusted_local=True)


def test_changed_real_response_rejected_even_with_valid_target_fingerprint(transfer, tmp_path):
    _, source, target, config, comparison, final, approval, _, _, _ = transfer
    changed = copytree(target, tmp_path / "features")
    rows = read_jsonl(changed / "features.jsonl")
    rows[0]["features"]["historical_mean_response_time"] = 0.25
    report = read_json(changed / "feature_report.json")
    schema = read_json(changed / "feature_schema.json")
    report["feature_dataset_fingerprint"] = feature_dataset_fingerprint(_identity(report), schema, rows)
    write_jsonl(changed / "features.jsonl", rows)
    write_json(changed / "feature_report.json", report)
    with pytest.raises(ValueError, match="preserve every real"):
        refit_augmented_lr(source, changed, config, comparison, final, approval=approval)


def test_javascript_replay_and_version_rejection(transfer, tmp_path):
    if not shutil.which("node"):
        pytest.skip("Node.js is unavailable")
    root, _, _, _, _, _, _, _, bank, manifest = transfer
    portable = export_portable_lr(root / "bundle", model_version=manifest["model_version"], bank=bank)
    vectors = run_path(str(ROOT / "ml/scripts/generate-inference-vectors.py"))["generate_vectors"](
        root / "bundle", expected_model_version=manifest["model_version"], bank=bank, trusted_local=True)
    write_json(tmp_path / "game.json", portable)
    write_json(tmp_path / "vectors.json", vectors)
    command = ["node", str(ROOT / "ml/scripts/replay-game-lr.mjs"), str(tmp_path / "game.json"),
               str(tmp_path / "vectors.json")]
    replay = subprocess.run(command, capture_output=True, text=True)
    assert replay.returncode == 0, replay.stderr
    portable["model_version"] = "wrong-model"
    write_json(tmp_path / "game.json", portable)
    rejected = subprocess.run(command, capture_output=True, text=True)
    assert rejected.returncode != 0 and "version mismatch" in rejected.stderr
