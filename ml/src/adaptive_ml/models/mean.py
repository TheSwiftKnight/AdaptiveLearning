"""Estimate response probabilities from the outer training fold's difficulty counts."""

import json

import numpy as np

from ..data.ingest import canonical
from .inputs import binary_training_labels, probability


MODEL_ID = "per_level_mean"
PARAMETER_VERSION = "t6-per-level-mean-v1"
LEVEL_KEYS = tuple(map(str, range(1, 6)))


def project_difficulty(features):
    return tuple(row["question_difficulty"] for row in features)


def _difficulty(values):
    levels = np.asarray(values, dtype=object)
    if levels.ndim != 1 or any(
        isinstance(level, (bool, np.bool_)) or not isinstance(level, (int, np.integer))
        or not 1 <= level <= 5 for level in levels
    ):
        raise ValueError("Difficulty must be an integer from 1 through 5")
    return levels.astype(np.int64)


def _parameter_document(counts, correct):
    # Imported here because the configuration module uses the production registry.
    from .config import MEAN_FALLBACK, MEAN_SMOOTHING

    global_probability = (sum(correct.values()) + 0.5) / (sum(counts.values()) + 1)
    by_level = {}
    for level, total in counts.items():
        successes = correct[level]
        if not total:
            value = global_probability
        elif successes in (0, total):
            value = (successes + 0.5) / (total + 1)
        else:
            value = successes / total
        by_level[level] = value
    return {
        "schema_version": PARAMETER_VERSION, "model_id": MODEL_ID,
        "training_counts_by_level": counts, "correct_counts_by_level": correct,
        "probability_by_level": by_level, "global_fallback_probability": global_probability,
        "fallback_levels": [level for level in LEVEL_KEYS if not counts[level]],
        "smoothing_policy": MEAN_SMOOTHING, "missing_level_policy": MEAN_FALLBACK,
    }


class PerLevelMean:
    def __init__(self):
        self.parameters = None

    def fit(self, inputs):
        levels = _difficulty(inputs.values)
        labels = binary_training_labels(inputs.targets, len(levels))
        counts = {key: int((levels == int(key)).sum()) for key in LEVEL_KEYS}
        correct = {key: int(labels[levels == int(key)].sum()) for key in LEVEL_KEYS}
        self.parameters = _parameter_document(counts, correct)
        missing = self.parameters["fallback_levels"]
        warnings = [f"Difficulty {level}: no outer training responses; used smoothed global mean"
                    for level in missing]
        if np.all(labels == labels[0]):
            warnings.append(f"Single-class outer training labels ({int(labels[0])}); applied boundary smoothing")
        return {
            "training_counts_by_level": counts, "correct_counts_by_level": correct,
            "incorrect_counts_by_level": {key: counts[key] - correct[key] for key in LEVEL_KEYS},
            "probability_by_level": self.parameters["probability_by_level"],
            "smoothed_levels": [key for key in LEVEL_KEYS if counts[key] and correct[key] in (0, counts[key])],
            "missing_levels": missing, "global_fallback_probability": self.parameters["global_fallback_probability"],
            "warnings": warnings,
        }

    def predict(self, values):
        if self.parameters is None:
            raise ValueError("Per-level mean must be fitted before prediction")
        by_level = self.parameters["probability_by_level"]
        return np.asarray([by_level[str(level)] for level in _difficulty(values)], dtype=np.float64)


def make_model(_configuration, _seed):
    return PerLevelMean()


def save_model(model, path):
    if model.parameters is None:
        raise ValueError("Cannot save an unfitted per-level mean")
    path.write_bytes(canonical(model.parameters) + b"\n")


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate per-level mean parameter key")
    return result


def load_model(path):
    document = json.loads(path.read_bytes(), object_pairs_hook=_unique_object)
    if (type(document) is not dict or document.get("schema_version") != PARAMETER_VERSION
            or document.get("model_id") != MODEL_ID):
        raise ValueError("Invalid per-level mean parameter schema or model ID")
    counts = document.get("training_counts_by_level")
    correct = document.get("correct_counts_by_level")
    by_level = document.get("probability_by_level")
    if any(type(item) is not dict or item.keys() != set(LEVEL_KEYS) for item in (counts, correct, by_level)):
        raise ValueError("Invalid per-level mean difficulty keys")
    if any(type(counts[key]) is not int or type(correct[key]) is not int
           or not 0 <= correct[key] <= counts[key] for key in LEVEL_KEYS) or not sum(counts.values()):
        raise ValueError("Invalid per-level mean training counts")
    for value in (*by_level.values(), document.get("global_fallback_probability")):
        probability(value)
    expected = _parameter_document(counts, correct)
    if document != expected:
        raise ValueError("Per-level mean parameters disagree with counts or smoothing policy")
    model = PerLevelMean()
    model.parameters = expected
    return model
