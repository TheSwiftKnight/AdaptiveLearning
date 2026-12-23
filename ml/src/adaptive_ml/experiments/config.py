"""Resolve experiment configuration alongside fixed T6/T7 profiles."""

import json
from dataclasses import dataclass
from math import isfinite, prod
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from ..data.ingest import canonical, fingerprint
from ..evaluation.config import EvaluationConfig, validate_evaluation_config
from ..features.schema import SCHEMA_VERSION as FEATURE_VERSION, feature_names
from ..models.config import UINT32, TrainingConfig, _unique_object, validate_config
from ..models.registry import REGISTRY
from .features import FeatureProjection, resolve_projection


CONFIG_VERSION = "t10-experiment-v1"
TABULAR_MODELS = {
    model_id: "xgboost" if model_id.startswith("xgboost_") else model_id
    for model_id, spec in REGISTRY.items() if spec.feature_set is not None
}
SEARCH_FAMILY_OFFSETS = {"logistic_regression": 0, "random_forest": 1, "xgboost": 2}
PRIMARY_METRICS = ("sequential_brier", "sequential_log_loss")
TIE_BREAKING = ("fewer_features", "canonical_candidate_json_ascending")


@dataclass(frozen=True)
class NumericRange:
    minimum: int | float
    maximum: int | float
    integer: bool = False
    positive: bool = False

    def contains(self, value):
        types = (int,) if self.integer else (int, float)
        return (type(value) in types and self.minimum <= value <= self.maximum
                and (not self.positive or value > 0))


CLASS_WEIGHTS = (None, "balanced")
PARAMETER_RANGES = {
    "logistic_regression": {"C": NumericRange(1e-4, 100), "class_weight": CLASS_WEIGHTS},
    "random_forest": {
        "n_estimators": NumericRange(1, 300, integer=True),
        "max_depth": NumericRange(1, 16, integer=True),
        "min_samples_leaf": NumericRange(1, 50, integer=True),
        "max_features": (None, "sqrt", "log2"),
        "class_weight": CLASS_WEIGHTS,
    },
    "xgboost": {
        "max_depth": NumericRange(1, 8, integer=True),
        "learning_rate": NumericRange(0.001, 1),
        "min_child_weight": NumericRange(0, 100),
        "subsample": NumericRange(0, 1, positive=True),
        "colsample_bytree": NumericRange(0, 1, positive=True),
        "reg_lambda": NumericRange(0, 100),
        "reg_alpha": NumericRange(0, 100),
        "gamma": NumericRange(0, 100),
    },
}


def _object(value, keys, field):
    if type(value) is not dict or value.keys() != set(keys):
        raise ValueError(f"{field} has unknown or missing keys")
    return value


def _integer(value, minimum, maximum, field):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{field} must be an integer in [{minimum}, {maximum}]")
    return value


def _parameter_values(raw, rule, field):
    if type(raw) is not list or not 1 <= len(raw) <= 64:
        raise ValueError(f"{field} must have 1–64 candidate values")
    if isinstance(rule, NumericRange):
        if not all(rule.contains(value) for value in raw):
            raise ValueError(f"Invalid candidate value for {field}")
        values = raw if rule.integer else [0.0 if value == 0 else float(value) for value in raw]
    else:
        if any(value not in rule for value in raw):
            raise ValueError(f"Invalid candidate value for {field}")
        values = raw
    if len(values) != len(set(values)):
        raise ValueError(f"Duplicate candidate value for {field}")
    return tuple(sorted(values, key=canonical))


def _spaces(raw, max_xgb_rounds):
    _object(raw, PARAMETER_RANGES, "tuning.spaces")
    spaces = {}
    for family, ranges in PARAMETER_RANGES.items():
        fields = raw[family]
        if family == "xgboost":
            ranges = {**ranges, "n_estimators": NumericRange(1, max_xgb_rounds, integer=True)}
            if type(fields) is not dict or "n_estimators" not in fields:
                raise ValueError("xgboost.n_estimators is required for fixed-round tuning")
        if type(fields) is not dict or fields.keys() - ranges.keys():
            raise ValueError(f"Unknown or invalid search parameter for {family}")
        spaces[family] = MappingProxyType({
            name: _parameter_values(fields[name], ranges[name], f"{family}.{name}")
            for name in sorted(fields)
        })
    return MappingProxyType(spaces)


def _projections(raw):
    _object(raw, TABULAR_MODELS, "feature_sets")
    projections = {}
    for model_id, candidates in raw.items():
        if type(candidates) is not list or not 1 <= len(candidates) <= 16:
            raise ValueError(f"{model_id} must have 1–16 feature candidates")
        resolved = tuple(resolve_projection(candidate) for candidate in candidates)
        if len(set(resolved)) != len(resolved):
            raise ValueError(f"Duplicate feature projection for {model_id}")
        if model_id == "xgboost_static" and any(
            set(projection.names) - set(feature_names("static")) for projection in resolved
        ):
            raise ValueError("xgboost_static accepts only static feature columns")
        projections[model_id] = tuple(sorted(resolved, key=lambda projection: projection.names))
    return MappingProxyType(projections)


@dataclass(frozen=True)
class TuningPolicy:
    outer_folds: int
    inner_folds: int
    seed: int
    primary_metric: str
    strategy: str
    max_trials_per_feature_set: int
    spaces: Mapping[str, Mapping[str, tuple]]

    def rank_key(self, score, feature_names, parameters):
        """Order candidates by finite loss, column count and canonical identity."""
        if not isfinite(score):
            raise ValueError("Tuning score must be finite")
        candidate = {"feature_names": feature_names, "parameters": dict(parameters)}
        return score, len(feature_names), canonical(candidate)

    def document(self):
        return {
            "split": {"method": "GroupKFold", "group": "child_id", "shuffle": False,
                      "outer_folds": self.outer_folds, "inner_folds": self.inner_folds},
            "seed": self.seed,
            "seed_policy": {
                "search_rng": "PCG64",
                "search_family_offsets": dict(SEARCH_FAMILY_OFFSETS),
                "search": "seed_plus_family_offset_uint32",
                "inner_fit": "seed_plus_outer_plus_inner_plus_one_uint32",
                "outer_refit": "seed_plus_outer_uint32",
            },
            "scoring": {"primary_metric": self.primary_metric, "aggregation": "pooled_inner_validation_rows",
                        "direction": "minimize", "tie_breaking": list(TIE_BREAKING)},
            "search": {"strategy": self.strategy, "max_trials_per_feature_set": self.max_trials_per_feature_set,
                       "candidate_order": "lexicographic_parameter_names_and_canonical_json_values",
                       "random_sampling": "uniform_without_replacement_shared_by_family"},
            "spaces": {family: {name: list(values) for name, values in space.items()}
                       for family, space in self.spaces.items()},
            "xgboost_round_policy": "fixed_rounds_as_search_dimension",
            "failure_policy": "abort_run",
        }


@dataclass(frozen=True)
class ExperimentConfig:
    training: TrainingConfig
    evaluation: EvaluationConfig
    feature_sets: Mapping[str, tuple[FeatureProjection, ...]]
    tuning: TuningPolicy

    def document(self):
        return {
            "schema_version": CONFIG_VERSION,
            "purpose": self.training.purpose,
            "formal_research_eligible": False,
            "baseline": {"training": self.training.document(), "evaluation": self.evaluation.document()},
            "feature_schema_version": FEATURE_VERSION,
            "feature_sets": {model: [list(candidate.names) for candidate in candidates]
                             for model, candidates in self.feature_sets.items()},
            "search_families": dict(TABULAR_MODELS),
            "tuning": self.tuning.document(),
        }

    @property
    def fingerprint(self):
        return fingerprint(self.document())


def resolve_experiment_config(document):
    """Validate external config and bind it to the existing baseline and schema."""
    _object(document, ("schema_version", "purpose", "baseline", "feature_sets", "tuning"), "Experiment config")
    if document["schema_version"] != CONFIG_VERSION or document["purpose"] not in ("engineering", "research"):
        raise ValueError("Experiment config requires t10-experiment-v1 and a supported purpose")
    baseline = _object(document["baseline"], ("training_budget", "evaluation_profile"), "baseline")
    training = TrainingConfig(document["purpose"], baseline["training_budget"], 42, tuple(sorted(REGISTRY)))
    validate_config(training, REGISTRY, test_run=False)
    evaluation = EvaluationConfig(baseline["evaluation_profile"], document["purpose"])
    validate_evaluation_config(evaluation)

    raw = _object(document["tuning"], ("outer_folds", "inner_folds", "seed", "primary_metric", "search", "spaces"),
                  "tuning")
    search = _object(raw["search"], ("strategy", "max_trials_per_feature_set"), "tuning.search")
    if raw["primary_metric"] not in PRIMARY_METRICS or search["strategy"] not in ("grid", "random"):
        raise ValueError("Unsupported search strategy or primary metric")
    budget = _integer(search["max_trials_per_feature_set"], 1, 128, "max_trials_per_feature_set")
    max_rounds = training.document()["model_settings"]["xgboost_static"]["max_rounds"]
    spaces = _spaces(raw["spaces"], max_rounds)
    for family, space in spaces.items():
        if search["strategy"] == "grid" and prod(map(len, space.values())) > budget:
            raise ValueError(f"Grid for {family} exceeds max_trials_per_feature_set")
    tuning = TuningPolicy(
        _integer(raw["outer_folds"], 2, 5, "outer_folds"), _integer(raw["inner_folds"], 2, 5, "inner_folds"),
        _integer(raw["seed"], 0, UINT32 - 1, "seed"), raw["primary_metric"], search["strategy"], budget, spaces,
    )
    if training.purpose == "research" and tuning.outer_folds != 5:
        raise ValueError("Research requires five outer folds")
    return ExperimentConfig(training, evaluation, _projections(document["feature_sets"]), tuning)


def load_experiment_config(path):
    return resolve_experiment_config(json.loads(Path(path).read_bytes(), object_pairs_hook=_unique_object))
