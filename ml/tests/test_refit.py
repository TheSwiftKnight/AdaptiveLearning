from dataclasses import replace
import json

import numpy as np
import pytest
from xgboost import XGBClassifier

from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.delivery.refit import REFIT_VERSION, refit_models
from adaptive_ml.features.artifacts import FEATURE_FILES, load_feature_dataset
from adaptive_ml.models.config import TrainingConfig, load_training_config
from adaptive_ml.models.inputs import project_model_inputs, targets
from adaptive_ml.models.registry import REGISTRY
from conftest import ROOT
from test_split import _pipeline, _read_jsonl, _rewrite_valid_derivative, _write_json, _write_jsonl


ROUNDS = {"xgboost_static": 2, "xgboost_optimized": 4}
MEAN_CONFIG = TrainingConfig("engineering", "smoke", 42, ("per_level_mean",))


@pytest.fixture(scope="module")
def synthetic_features(tmp_path_factory):
    return _pipeline(tmp_path_factory.mktemp("refit-synthetic"), children=5)


def test_all_six_models_refit_on_full_synthetic_dataset(synthetic_features, monkeypatch):
    config = load_training_config(ROOT / "ml/configs/training_smoke.json", purpose="engineering")
    dataset = load_feature_dataset(synthetic_features)
    before = {path.name: path.read_bytes() for path in synthetic_features.iterdir()}
    calls = []
    original_fit = XGBClassifier.fit

    def record_fit(self, values, labels, **kwargs):
        calls.append((self, values.copy(), labels.copy(), kwargs))
        return original_fit(self, values, labels, **kwargs)

    monkeypatch.setattr(XGBClassifier, "fit", record_fit)
    result = refit_models(synthetic_features, config, xgboost_rounds=ROUNDS)

    assert result.models.keys() == REGISTRY.keys()
    assert result.configuration["schema_version"] == REFIT_VERSION
    assert result.configuration["purpose"] == "engineering"
    assert result.configuration["seed"] == config.master_seed
    assert result.configuration["training_configuration_fingerprint"] == config.fingerprint
    assert result.configuration_fingerprint == fingerprint(result.configuration)
    assert result.input_provenance == dataset.provenance
    assert result.input_provenance["formal_research_eligible"] is False
    assert result.input_raw_sha256 == dataset.raw_sha256
    assert result.dataset_summary == dataset.summary
    assert result.dataset_summary["response_count"] == 50
    assert {path.name: path.read_bytes() for path in synthetic_features.iterdir()} == before

    assert len(calls) == 2
    for model_id, fitted in result.models.items():
        spec = REGISTRY[model_id]
        assert fitted.implementation_version == spec.implementation_version
        assert fitted.package_versions.keys() == {"numpy", *spec.dependencies}
        if spec.sequential_replay:
            predictions, diagnostics = spec.sequential_replay(fitted.model, dataset.rows)
            assert diagnostics["cold_start_prediction_count"] == 5
            assert all(0 <= p <= 1 for p, _ in predictions)
            assert sum(fitted.diagnostics["response_counts_by_level"].values()) == 50
        else:
            values = project_model_inputs(spec, dataset.rows)
            p = fitted.model.predict(values)
            assert p.shape == (50,) and np.all((0 <= p) & (p <= 1))
            if model_id in ROUNDS:
                (estimator, fitted_values, labels, kwargs), = [
                    call for call in calls if call[0] is fitted.model.estimator
                ]
                np.testing.assert_array_equal(fitted_values, values)
                np.testing.assert_array_equal(labels, targets(dataset.rows))
                assert kwargs == {"verbose": False} and estimator.early_stopping_rounds is None
                assert estimator.random_state == config.master_seed
                assert estimator.get_booster().attr("adaptive_ml_fold_id") is None
                assert fitted.diagnostics["final_boosted_rounds"] == ROUNDS[model_id]
            elif spec.feature_set:
                imputer = fitted.model.pipeline.named_steps["imputer"]
                np.testing.assert_allclose(imputer.statistics_, np.nanmedian(values, axis=0))
                if model_id == "logistic_regression":
                    scaler = fitted.model.pipeline.named_steps["scaler"]
                    np.testing.assert_allclose(scaler.mean_, imputer.transform(values).mean(axis=0))
            else:
                assert sum(fitted.diagnostics["training_counts_by_level"].values()) == 50


def test_explicit_fixture_model_subset_uses_fresh_state(tmp_path):
    features = _pipeline(tmp_path, children=1, source_kind="fixture")
    first = refit_models(features, MEAN_CONFIG)
    second = refit_models(features, MEAN_CONFIG)
    assert first.models.keys() == {"per_level_mean"}
    assert first.configuration_fingerprint == second.configuration_fingerprint
    assert first.models["per_level_mean"].model is not second.models["per_level_mean"].model
    assert first.models["per_level_mean"].diagnostics == second.models["per_level_mean"].diagnostics
    assert first.input_provenance["source_kind"] == "fixture"
    assert first.input_provenance["formal_round1_eligible_sessions"] == 0


@pytest.mark.parametrize("rounds, message", [
    (None, "exactly"), ({}, "exactly"), (ROUNDS, "exactly"),
    ({"xgboost_static": True}, "integer"), ({"xgboost_static": 2.0}, "integer"),
    ({"xgboost_static": 0}, "integer"), ({"xgboost_static": 21}, "integer"),
    ([2], "mapping"),
])
def test_rounds_must_be_explicit_and_match_model_and_budget(tmp_path, rounds, message):
    config = replace(MEAN_CONFIG, models=("xgboost_static",))
    with pytest.raises(ValueError, match=message):
        refit_models(tmp_path / "missing-input", config, xgboost_rounds=rounds)


@pytest.mark.parametrize("source_kind", ["synthetic", "fixture", "real"])
def test_research_refit_is_pending(tmp_path, source_kind):
    features = _pipeline(tmp_path, children=1, source_kind=source_kind)
    research = TrainingConfig("research", "full", 42, tuple(REGISTRY))
    with pytest.raises(ValueError, match="Research refit requires refit-approved"):
        refit_models(features, research, xgboost_rounds=ROUNDS)
    if source_kind == "real":
        with pytest.raises(ValueError, match="requires synthetic or fixture"):
            refit_models(features, MEAN_CONFIG)


@pytest.mark.parametrize("change, message", [
    ("mixed-source", "mixed sources"), ("mixed-bank", "mixed versions"),
    ("fingerprint", "fingerprint mismatch"), ("incomplete-session", "complete Round 1 sessions"),
    ("unknown-policy", "Unknown validation policy"),
])
def test_refit_rejects_inconsistent_t4_inputs(synthetic_features, tmp_path, change, message):
    for name in FEATURE_FILES:
        (tmp_path / name).write_bytes((synthetic_features / name).read_bytes())
    path = tmp_path / "features.jsonl"
    rows = _read_jsonl(path)
    if change == "incomplete-session":
        _rewrite_valid_derivative(tmp_path, rows[1:])
    elif change == "unknown-policy":
        report_path = tmp_path / "feature_report.json"
        report = json.loads(report_path.read_bytes())
        report["validation_policy_version"] = "unrecognized"
        _write_json(report_path, report)
        _rewrite_valid_derivative(tmp_path, rows)
    else:
        if change == "mixed-source":
            rows[0]["source_kind"] = "fixture"
        elif change == "mixed-bank":
            rows[0]["bank_version"] = "other-bank"
        else:
            rows[0]["observation"]["audio_replays"] += 1
        _write_jsonl(path, rows)
    with pytest.raises(ValueError, match=message):
        refit_models(tmp_path, MEAN_CONFIG)
