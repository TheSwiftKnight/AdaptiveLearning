"""Resolve the approved sequential engineering evaluation policy."""

import json
from dataclasses import dataclass
from pathlib import Path

from ..data.ingest import canonical, fingerprint
from ..models.config import _models, _unique_object
from ..models.registry import REGISTRY


CONFIG_VERSION = "t7-config-v1"
CLIP_EPSILON = 1e-6
ACCURACY_THRESHOLD = 0.5
RELIABILITY_BINS = {"pooled": 10, "fold": 10, "level": 5}
HISTOGRAM_BINS = 10
CALIBRATION_GRADIENT_TOLERANCE = 1e-10
CALIBRATION_MAX_EVALUATIONS = 1000
PROTOCOL_ID = "t7-sequential-engineering-v1"


@dataclass(frozen=True)
class EvaluationConfig:
    profile: str
    purpose: str
    models: tuple[str, ...] | None = None
    mode: str = "sequential"

    def profile_document(self):
        return {
            "schema_version": CONFIG_VERSION,
            "profile": self.profile,
            "mode": self.mode,
            "protocol_id": PROTOCOL_ID,
            "metric_policy": {
                "clipping": {"epsilon": CLIP_EPSILON, "applies_to": ["log_loss", "calibration_logit"]},
                "accuracy_threshold": ACCURACY_THRESHOLD,
                "reliability": {"requested_bins": dict(RELIABILITY_BINS), "quantile_method": "inverted_cdf",
                                "boundary_policy": "unique_interior_quantiles_below_max",
                                "interval_closure": "right_closed_with_first_left_inclusive"},
                "histogram": {"requested_bins": HISTOGRAM_BINS, "boundary_policy": "equal_width_unit_interval",
                              "interval_closure": "left_closed_with_last_right_inclusive"},
                "calibration_regression": {
                    "definition": "joint_unpenalized_logistic",
                    "solver": "scipy.optimize.root_hybr_standardized_logit",
                    "max_function_evaluations": CALIBRATION_MAX_EVALUATIONS,
                    "gradient_infinity_norm_tolerance": CALIBRATION_GRADIENT_TOLERANCE,
                    "separation": "comparison_of_class_logit_ranges",
                },
            },
            "comparison_pair_policy": "t7-ten-directed-pairs-v1",
        }

    def document(self):
        return {**self.profile_document(), "purpose": self.purpose,
                "models": None if self.models is None else sorted(self.models)}

    @property
    def fingerprint(self):
        return fingerprint(self.document())


def validate_evaluation_config(config):
    if type(config) is not EvaluationConfig:
        raise ValueError("Expected an EvaluationConfig")
    if config.purpose != "engineering":
        raise ValueError("Evaluation purpose must be engineering. Research protocol is pending team decisions")
    if config.mode != "sequential":
        raise ValueError("Unsupported evaluation mode. Only sequential is implemented")
    if config.profile not in ("full", "smoke"):
        raise ValueError("Unknown evaluation profile")
    if config.models is not None:
        _models(config.models, REGISTRY)


def load_evaluation_config(path, *, purpose, models=None, mode="sequential"):
    document = json.loads(Path(path).read_bytes(), object_pairs_hook=_unique_object)
    if type(document) is not dict or document.get("schema_version") != CONFIG_VERSION:
        raise ValueError("Unsupported evaluation configuration schema")
    if document.get("mode") != "sequential":
        raise ValueError("Unsupported evaluation mode. Only sequential is implemented")
    selected = None if models is None else _models(models, REGISTRY)
    config = EvaluationConfig(document.get("profile"), purpose, selected, mode)
    validate_evaluation_config(config)
    if canonical(document) != canonical(config.profile_document()):
        raise ValueError("Evaluation configuration must match the approved profile fields and policies")
    return config
