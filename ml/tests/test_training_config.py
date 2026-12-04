import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from adaptive_ml.data.split import load_splits
from adaptive_ml.models.config import (CONFIG_VERSION, SEED_POLICY, TrainingConfig,
                                       load_training_config, validate_eligibility)
from adaptive_ml.models.registry import REGISTRY
from adaptive_ml.models.irt import PROFILE
from adaptive_ml.models.train import run_training
from conftest import ROOT
from training_support import MODEL_IDS, REGISTRY as TEST_REGISTRY, pipeline, training_inputs


FULL = ROOT / "ml/configs/training_full.json"
SMOKE = FULL.with_name("training_smoke.json")


def test_checked_in_configs_and_stable_fingerprint(tmp_path):
    full = load_training_config(FULL, purpose="engineering")
    smoke = load_training_config(SMOKE, purpose="engineering")
    assert full.budget == "full" and smoke.budget == "smoke"
    assert full.master_seed == smoke.master_seed == 42
    assert full.models == smoke.models == tuple(sorted(REGISTRY))
    assert full.document()["schema_version"] == CONFIG_VERSION
    assert full.document()["seed_policy"] == SEED_POLICY
    assert full.document()["model_settings"]["per_level_irt"] == smoke.document()["model_settings"]["per_level_irt"] == PROFILE
    assert full.document()["reload_atol"]["default"] == 1e-12
    copied = tmp_path / "other-name.json"
    doc = json.loads(FULL.read_bytes())
    doc["models"].reverse()
    copied.write_text(json.dumps(doc, indent=4))
    assert full.fingerprint == load_training_config(copied, purpose="engineering").fingerprint
    assert full.fingerprint != load_training_config(copied, purpose="research").fingerprint
    assert full.fingerprint != smoke.fingerprint
    assert replace(full, master_seed=2**32 - 1).fold_seed(1) == 0


@pytest.mark.parametrize(("change", "message"), [
    ({"extra": 0}, "unknown or missing keys"),
    ({"feature_set": "static"}, "unknown or missing keys"),
    ({"schema_version": "2"}, "configuration schema"),
    ({"budget": "fast"}, "budget"),
    ({"master_seed": -1}, "uint32"),
    ({"master_seed": 2**32}, "uint32"),
    ({"master_seed": True}, "uint32"),
    ({"master_seed": 2.5}, "uint32"),
    ({"seed_policy": "time"}, "seed policy"),
    ({"policies": {"missing_values": "zero"}}, "training policies"),
    ({"models": ["random_forest", "random_forest"]}, "Duplicate model ID"),
    ({"models": ["random"]}, "Unknown model ID"),
    ({"models": []}, "nonempty list"),
    ({"models": [{}]}, "nonempty list"),
])
def test_config_rejects_invalid_values(tmp_path, change, message):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({**json.loads(FULL.read_bytes()), **change}))
    with pytest.raises(ValueError, match=message):
        load_training_config(path, purpose="engineering")


def test_duplicate_json_key(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"budget":"full","budget":"smoke"}')
    with pytest.raises(ValueError, match="Duplicate configuration key"):
        load_training_config(path, purpose="engineering")


@pytest.mark.parametrize("model,section,key,value", [
    ("logistic_regression", "estimator", "C", 0),
    ("logistic_regression", "estimator", "C", 2.0),
    ("logistic_regression", "estimator", "max_iter", False),
    ("logistic_regression", "estimator", "tol", -1e-4),
    ("logistic_regression", "estimator", "l1_ratio", 1.0),
    ("logistic_regression", "imputer", "feature_set", "static"),
    ("random_forest", "estimator", "n_estimators", 12),
    ("random_forest", "estimator", "max_depth", 0),
    ("random_forest", "estimator", "min_samples_leaf", True),
    ("random_forest", "estimator", "n_jobs", 2),
    ("random_forest", "estimator", "bootstrap", 1),
    ("random_forest", "estimator", "random_state", 9),
    ("xgboost_static", "estimator", "device", "cuda"),
    ("xgboost_optimized", "estimator", "n_jobs", 2),
    ("xgboost_static", "estimator", "eval_metric", "auc"),
])
def test_unapproved_model_settings(tmp_path, model, section, key, value):
    document = json.loads(FULL.read_bytes())
    document["model_settings"][model][section][key] = value
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="match the approved settings"):
        load_training_config(path, purpose="research")


@pytest.mark.parametrize("legacy", ["t6-config-v1", "t6-config-v2", "t6-config-v3"])
def test_legacy_config_has_explicit_migration_error(tmp_path, legacy):
    document = json.loads(FULL.read_bytes())
    document["schema_version"] = legacy
    del document["model_settings"]["per_level_irt"]
    if legacy == "t6-config-v1":
        del document["model_settings"], document["reload_atol"]
    elif legacy == "t6-config-v2":
        document["reload_atol"] = 1e-12
        del document["model_settings"]["xgboost_static"], document["model_settings"]["xgboost_optimized"]
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match=f"Legacy .* {legacy}; use .* {CONFIG_VERSION}"):
        load_training_config(path, purpose="engineering")


def test_research_seed_and_reload_tolerance_are_fixed(tmp_path):
    document = json.loads(FULL.read_bytes())
    path = tmp_path / "changed.json"
    path.write_text(json.dumps({**document, "master_seed": 7}))
    assert load_training_config(path, purpose="engineering").master_seed == 7
    with pytest.raises(ValueError, match="approved master seed 42"):
        load_training_config(path, purpose="research")
    path.write_text(json.dumps({**document, "reload_atol": 1e-6}))
    with pytest.raises(ValueError, match="Unsupported reload tolerance"):
        load_training_config(path, purpose="engineering")


def test_subset_and_purpose(tmp_path):
    with pytest.raises(ValueError, match="Invalid training purpose"):
        load_training_config(FULL, purpose="experimental")
    with pytest.raises(ValueError, match="full budget and all six"):
        load_training_config(SMOKE, purpose="research")
    with pytest.raises(ValueError, match="full budget and all six"):
        load_training_config(FULL, purpose="research", models=["per_level_irt"])
    config = load_training_config(FULL, purpose="engineering", models=["per_level_irt"])
    assert config.models == ("per_level_irt",)
    path = tmp_path / "partial.json"
    path.write_text(json.dumps({**json.loads(FULL.read_bytes()), "models": ["per_level_irt"]}))
    with pytest.raises(ValueError, match="subset"):
        load_training_config(path, purpose="engineering", models=["random_forest"])
    with pytest.raises(ValueError, match="production model registry"):
        run_training("features", "folds", TrainingConfig("research", "full", 42, MODEL_IDS),
                     tmp_path / "out", _test_registry=TEST_REGISTRY)


@pytest.mark.parametrize("source,mode", [("synthetic", "formal"), ("real", "smoke"), ("fixture", "smoke")])
def test_engineering_allowed_and_research_rejected(tmp_path, source, mode):
    split = load_splits(*pipeline(tmp_path, source=source, mode=mode))
    engineering = load_training_config(SMOKE, purpose="engineering")
    validate_eligibility(engineering, split)
    with pytest.raises(ValueError, match="eligible current real data"):
        validate_eligibility(replace(engineering, purpose="research", budget="full"), split)


@pytest.mark.parametrize("changes", [
    {"metadata_mode": "override"}, {"formal_research_eligible": False},
    {"formal_round1_eligible_sessions": 0}, {"formal_round1_eligible_sessions": 1},
])
def test_research_requires_validated_eligible_session_counts(changes):
    inputs = {"source_kind": "real", "metadata_mode": "current", "formal_research_eligible": True,
              "formal_round1_eligible_sessions": 2, **changes}
    split = SimpleNamespace(report={"input_provenance": inputs, "dataset_summary": {"session_count": 2},
                                    "split_configuration": {"split_mode": "formal", "actual_n_splits": 5}})
    with pytest.raises(ValueError, match="eligible current real"):
        validate_eligibility(load_training_config(FULL, purpose="research"), split)


def test_research_passes_current_data_gate_and_reaches_irt_fit(tmp_path, monkeypatch):
    # The real-source artifacts are built from mock data through the existing T4 guard.
    inputs = pipeline(tmp_path, source="real")
    config = load_training_config(FULL, purpose="research")
    run = tmp_path / "research"
    def stop_at_irt(model, inputs):
        assert model.purpose == "research" and inputs.fold_id == 0
        raise ValueError("reached research IRT fit")

    monkeypatch.setattr("adaptive_ml.models.irt.PerLevelIRT.fit", stop_at_irt)
    with pytest.raises(ValueError, match="per_level_irt fold 0: reached research IRT fit"):
        run_training(*inputs, config, run)
    assert not run.exists()


def test_known_model_availability():
    assert {key for key, model in REGISTRY.items() if model.implemented} == {
        "per_level_irt", "per_level_mean", "logistic_regression", "random_forest", "xgboost_static", "xgboost_optimized",
    }
    irt = REGISTRY["per_level_irt"]
    assert irt.feature_set is None and irt.sequential_replay is not None
    assert irt.input_contract == "difficulty_n_options_response_history"


def test_missing_model_dependency_is_actionable(tmp_path, training_inputs):
    model = "test_static"
    registry = {model: replace(TEST_REGISTRY[model], dependencies=("t6-test-missing-dependency",))}
    with pytest.raises(ValueError, match="test_static: required package 't6-test-missing-dependency' is unavailable"):
        run_training(*training_inputs, TrainingConfig("engineering", "smoke", 42, (model,)),
                     tmp_path / "out", _test_registry=registry)
    assert not list(tmp_path.iterdir())
