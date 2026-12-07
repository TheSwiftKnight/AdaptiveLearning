"""Versioned definitions and ordered model input projections."""

from dataclasses import asdict, dataclass
from types import MappingProxyType


SCHEMA_VERSION = "m2-v1"
QUESTION_TYPES = ("color", "shape", "size", "hybrid", "knowledge", "logic")


@dataclass(frozen=True)
class FeatureDefinition:
    name: str
    type: str
    unit: str
    description: str
    nullable: bool = False


FEATURE_GROUPS = MappingProxyType({
    "static": (
        FeatureDefinition("age_month", "int", "months", "Child's age"),
        FeatureDefinition("question_difficulty", "int", "level", "Candidate difficulty"),
        FeatureDefinition("n_options", "int", "options", "Actual candidate option count"),
        FeatureDefinition("seq_num", "int", "position", "Candidate's actual session position"),
        *(FeatureDefinition(f"type_{name}", "int", "indicator", f"Candidate type is {name}")
          for name in QUESTION_TYPES),
    ),
    "historical_basic": (
        FeatureDefinition("history_count", "int", "responses", "Count of prior responses"),
        FeatureDefinition("historical_accuracy", "float", "proportion", "Accuracy over the prefix", True),
        FeatureDefinition("recent_accuracy", "float", "proportion", "Accuracy over the last up to three", True),
        FeatureDefinition("historical_mean_response_time", "float", "seconds", "Mean RT over the prefix", True),
        FeatureDefinition("historical_mean_audio_replays", "float", "replays", "Mean replays over the prefix", True),
    ),
})
FEATURE_SETS = MappingProxyType({"static": ("static",), "optimized": ("static", "historical_basic")})


def feature_names(feature_set: str = "optimized") -> tuple[str, ...]:
    try:
        groups = FEATURE_SETS[feature_set]
    except KeyError as error:
        raise ValueError(f"Unknown feature set: {feature_set!r}") from error
    return tuple(field.name for group in groups for field in FEATURE_GROUPS[group])


def feature_count(feature_set: str = "optimized") -> int:
    return len(feature_names(feature_set))


def project_features(features, feature_set: str = "optimized") -> tuple[int | float | None, ...]:
    return tuple(features[name] for name in feature_names(feature_set))


def dataset_feature_names() -> tuple[str, ...]:
    return tuple(field.name for definitions in FEATURE_GROUPS.values() for field in definitions)


def schema_document() -> dict:
    definitions = [asdict(field) for definitions in FEATURE_GROUPS.values() for field in definitions]
    return {
        "schema_version": SCHEMA_VERSION,
        "ordered_feature_names": list(dataset_feature_names()),
        "feature_count": len(definitions),
        "static_feature_count": feature_count("static"),
        "historical_feature_count": len(FEATURE_GROUPS["historical_basic"]),
        "feature_definitions": definitions,
        "nullable_fields": [field["name"] for field in definitions if field["nullable"]],
        "feature_groups": {
            "static": {"ordered_feature_names": list(feature_names("static")),
                       "inputs": "Child age and candidate metadata", "missing_value_policy": "reject"},
            "historical_basic": {
                "ordered_feature_names": [field.name for field in FEATURE_GROUPS["historical_basic"]],
                "inputs": "Completed responses in the allowed prefix",
                "missing_value_policy": "Empty prefix has count 0 and null averages",
            },
        },
        "feature_sets": {
            name: {"groups": list(groups), "ordered_feature_names": list(feature_names(name)),
                   "feature_count": feature_count(name)}
            for name, groups in FEATURE_SETS.items()
        },
        "historical_window": {"cumulative": "entire allowed prefix", "recent_accuracy_max_responses": 3},
        "construction_mode": "sequential",
        "target": {"field": "target.is_correct", "type": "bool", "definition": "Candidate answer correctness"},
        "model_input_scope": "Only the named fields in features. Excludes metadata, target and observation.",
    }
