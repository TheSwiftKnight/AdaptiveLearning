"""Strict configuration and purpose-specific eligibility checks."""

import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from ..data.ingest import fingerprint
from .registry import REGISTRY, model_specs


CONFIG_VERSION = "t6-config-v1"
SEED_POLICY = "master_plus_fold_uint32"
UINT32 = 2**32
POLICIES = MappingProxyType({
    "missing_values": "preserve_nan",
    "probabilities": "finite_unit_interval",
    "failure": "abort_run",
})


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
    return tuple(sorted(items))


@dataclass(frozen=True)
class TrainingConfig:
    purpose: str
    budget: str
    master_seed: int
    models: tuple[str, ...]

    def document(self):
        return {
            "schema_version": CONFIG_VERSION,
            "purpose": self.purpose,
            "budget": self.budget,
            "master_seed": self.master_seed,
            "seed_policy": SEED_POLICY,
            "models": sorted(self.models),
            "policies": dict(POLICIES),
        }

    @property
    def fingerprint(self):
        return fingerprint(self.document())

    def fold_seed(self, fold_id):
        return (self.master_seed + fold_id) % UINT32


def validate_config(config, specs, *, test_run):
    if config.purpose not in ("engineering", "research"):
        raise ValueError("Invalid training purpose")
    if config.budget not in ("full", "smoke"):
        raise ValueError("Invalid training budget")
    if type(config.master_seed) is not int or not 0 <= config.master_seed < UINT32:
        raise ValueError("master_seed must be a uint32 integer")
    selected = _models(config.models, specs)
    if config.purpose == "research":
        if test_run:
            raise ValueError("Research requires the production model registry")
        if config.budget != "full" or set(selected) != REGISTRY.keys():
            raise ValueError("Research requires full budget and all six formal models")


def load_training_config(path, *, purpose, models=None, _test_registry=None):
    """Load a versioned configuration and resolve an optional requested-model subset."""
    specs = model_specs(_test_registry)
    document = json.loads(Path(path).read_bytes(), object_pairs_hook=_unique_object)
    keys = {"schema_version", "budget", "master_seed", "seed_policy", "models", "policies"}
    if type(document) is not dict or document.keys() != keys:
        raise ValueError("Training configuration has unknown or missing keys")
    if document["schema_version"] != CONFIG_VERSION:
        raise ValueError("Unsupported training configuration schema")
    if document["seed_policy"] != SEED_POLICY:
        raise ValueError("Unsupported seed policy")
    if document["policies"] != POLICIES:
        raise ValueError("Unsupported training policies")
    configured = _models(document["models"], specs)
    selected = configured if models is None else _models(models, specs)
    if not set(selected).issubset(configured):
        raise ValueError("Requested models must be a subset of the configured models")
    config = TrainingConfig(purpose, document["budget"], document["master_seed"], selected)
    validate_config(config, specs, test_run=_test_registry is not None)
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
