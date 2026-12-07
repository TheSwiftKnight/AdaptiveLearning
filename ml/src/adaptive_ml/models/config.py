"""Strict configuration and purpose-specific eligibility checks."""

import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from ..data.ingest import canonical, fingerprint
from .irt import CONFIG_VERSION, MODEL_ID as IRT_MODEL_ID, PROFILES
from .registry import REGISTRY, model_specs
from .xgboost_models import MODEL_FEATURE_SETS, approved_settings


SEED_POLICY = "master_plus_fold_uint32"
UINT32 = 2**32
POLICIES = MappingProxyType({
    "missing_values": "preserve_nan",
    "probabilities": "finite_unit_interval",
    "failure": "abort_run",
})
RELOAD_ATOL = MappingProxyType({"default": 1e-12, **dict.fromkeys(MODEL_FEATURE_SETS, 1e-7)})
MEAN_SMOOTHING = "jeffreys_at_boundaries"
MEAN_FALLBACK = "jeffreys_global_training_mean"


def baseline_settings(budget):
    """Return the approved settings shared by the profiles and programmatic runs."""
    imputer = {"strategy": "median", "keep_empty_features": True, "add_indicator": False}
    return {
        "per_level_mean": {"smoothing_policy": MEAN_SMOOTHING, "missing_level_policy": MEAN_FALLBACK},
        "logistic_regression": {
            "imputer": dict(imputer), "scaler": {"with_mean": True, "with_std": True},
            "estimator": {"C": 1.0, "l1_ratio": 0.0, "solver": "lbfgs", "fit_intercept": True,
                          "max_iter": 1000, "tol": 1e-4, "class_weight": None},
            "single_class_policy": "reject",
            "convergence_policy": "warn" if budget == "smoke" else "fail",
        },
        "random_forest": {
            "imputer": dict(imputer),
            "estimator": {"n_estimators": 12 if budget == "smoke" else 300,
                          "max_depth": 4, "min_samples_leaf": 10, "max_features": "sqrt",
                          "bootstrap": True, "criterion": "gini", "class_weight": None, "n_jobs": 1},
            "single_class_policy": "reject",
        },
    }


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate configuration key")
    return result


def _models(items, known):
    if not isinstance(items, (tuple, list)) or not items or any(type(item) is not str for item in items):
        raise ValueError("models must be a nonempty list of model IDs")
    if len(set(items)) != len(items):
        raise ValueError("Duplicate model ID")
    if unknown := sorted(set(items) - known.keys()):
        raise ValueError(f"Unknown model ID: {', '.join(unknown)}")
    return tuple(items)


@dataclass(frozen=True)
class TrainingConfig:
    purpose: str
    budget: str
    master_seed: int
    models: tuple[str, ...]

    schema_version: str = CONFIG_VERSION

    def document(self):
        return {
            "schema_version": self.schema_version,
            "purpose": self.purpose,
            "budget": self.budget,
            "master_seed": self.master_seed,
            "seed_policy": SEED_POLICY,
            "models": sorted(self.models),
            "policies": dict(POLICIES),
            "model_settings": {
                **baseline_settings(self.budget),
                **{model_id: approved_settings(self.budget) for model_id in MODEL_FEATURE_SETS},
                IRT_MODEL_ID: dict(PROFILES[self.schema_version]),
            },
            "reload_atol": dict(RELOAD_ATOL),
        }

    @property
    def fingerprint(self):
        return fingerprint(self.document())

    def fold_seed(self, fold_id):
        return (self.master_seed + fold_id) % UINT32


def validate_config(config, specs, *, test_run):
    if config.schema_version not in tuple(PROFILES):
        raise ValueError("Unsupported training configuration schema")
    if config.purpose not in ("engineering", "research"):
        raise ValueError("Invalid training purpose")
    if config.budget not in ("full", "smoke"):
        raise ValueError("Invalid training budget")
    if type(config.master_seed) is not int or not 0 <= config.master_seed < UINT32:
        raise ValueError("master_seed must be a uint32 integer")
    selected = _models(config.models, specs)
    if config.purpose == "research":
        if config.schema_version != CONFIG_VERSION:
            raise ValueError("Research requires the current training configuration")
        if test_run:
            raise ValueError("Research requires the production model registry")
        if config.budget != "full" or set(selected) != REGISTRY.keys():
            raise ValueError("Research requires full budget and all six formal models")
        if config.master_seed != 42:
            raise ValueError("Research requires the approved master seed 42")


def load_training_config(path, *, purpose, models=None, _test_registry=None):
    """Load a versioned configuration and resolve an optional requested-model subset."""
    specs = model_specs(_test_registry)
    document = json.loads(Path(path).read_bytes(), object_pairs_hook=_unique_object)
    keys = {"schema_version", "budget", "master_seed", "seed_policy", "models", "policies",
            "model_settings", "reload_atol"}
    if type(document) is dict and document.get("schema_version") in ("t6-config-v1", "t6-config-v2", "t6-config-v3"):
        raise ValueError(
            f"Legacy training configuration schema {document['schema_version']}; "
            f"use a checked-in {CONFIG_VERSION} profile"
        )
    if type(document) is not dict or document.keys() != keys:
        raise ValueError("Training configuration has unknown or missing keys")
    if document["schema_version"] not in tuple(PROFILES):
        raise ValueError("Unsupported training configuration schema")
    if document["seed_policy"] != SEED_POLICY:
        raise ValueError("Unsupported seed policy")
    if document["policies"] != POLICIES:
        raise ValueError("Unsupported training policies")
    configured = _models(document["models"], specs)
    selected = configured if models is None else _models(models, specs)
    if not set(selected).issubset(configured):
        raise ValueError("Requested models must be a subset of the configured models")
    config = TrainingConfig(purpose, document["budget"], document["master_seed"], selected, document["schema_version"])
    validate_config(config, specs, test_run=_test_registry is not None)
    # Canonical JSON compares types as well as values (for example true versus 1).
    approved = config.document()
    if canonical(document["model_settings"]) != canonical(approved["model_settings"]):
        raise ValueError("Model settings must match the approved settings for the training budget")
    if canonical(document["reload_atol"]) != canonical(approved["reload_atol"]):
        raise ValueError("Unsupported reload tolerance")
    return config


def validate_eligibility(config, split):
    """Apply research restrictions after T5 has checked the T4 provenance."""
    if config.purpose == "engineering":
        return
    inputs = split.report["input_provenance"]
    counts = split.report["dataset_summary"]
    folds = split.report["split_configuration"]
    if (inputs["source_kind"] != "real" or inputs["metadata_mode"] != "current"
            or not inputs["formal_research_eligible"]
            or not 0 < inputs["formal_round1_eligible_sessions"] == counts["session_count"]
            or folds["split_mode"] != "formal" or folds["actual_n_splits"] != 5):
        raise ValueError("Research requires eligible current real data and a formal five-fold split")
