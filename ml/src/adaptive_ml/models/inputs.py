"""Conversions at the boundary between validated T4 data and estimators."""

from dataclasses import dataclass
from math import isfinite
from numbers import Real

import numpy as np

from ..features.schema import feature_count, project_features


@dataclass(frozen=True)
class TrainingInputs:
    values: object
    targets: np.ndarray
    groups: tuple[str, ...]
    fold_id: int | None = None


def project_matrix(records, feature_set):
    """Project T4 feature values in schema order, preserving missing columns."""
    width = feature_count(feature_set)
    rows = [project_features(record["features"], feature_set) for record in records]
    return np.asarray(rows, dtype=np.float64).reshape(len(rows), width)


def project_model_inputs(spec, records):
    if spec.record_projection is not None:
        return spec.record_projection(records)
    if spec.feature_set is not None:
        return project_matrix(records, spec.feature_set)
    if spec.structured_projection is None:
        raise ValueError("Structured model requires an input projection")
    return spec.structured_projection(tuple(dict(row["features"]) for row in records))


def target_value(record):
    value = record["target"]["is_correct"]
    if type(value) is not bool:
        raise ValueError("target.is_correct must be a boolean")
    return int(value)


def targets(records):
    return np.asarray([target_value(record) for record in records], dtype=np.int64)


def binary_training_labels(values, expected_rows):
    labels = np.asarray(values, dtype=object)
    if labels.shape != (expected_rows,) or any(
        isinstance(label, (bool, np.bool_)) or not isinstance(label, (int, np.integer))
        or label not in (0, 1) for label in labels
    ):
        raise ValueError("Training labels must be aligned integers 0 or 1")
    if not expected_rows:
        raise ValueError("Training data must not be empty")
    return labels.astype(np.int64)


def probability(value):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real) or not (
        0 <= value <= 1 and isfinite(value)
    ):
        raise ValueError("Probability must be a finite number in [0, 1]")
    return float(value)


def probabilities(values, expected_rows):
    vector = np.asarray(values, dtype=object)
    if vector.shape != (expected_rows,):
        raise ValueError("Invalid prediction shape or row count")
    return [probability(value) for value in vector]


def positive_class_probabilities(classes, matrix, expected_rows):
    """Validate both columns of a binary predict_proba result and select label 1."""
    labels = np.asarray(classes, dtype=object)
    if labels.shape != (2,) or any(
        isinstance(label, (bool, np.bool_)) or not isinstance(label, Real)
        for label in labels
    ) or set(labels) != {0, 1}:
        raise ValueError("Classifier classes must contain exactly labels 0 and 1")
    matrix = np.asarray(matrix, dtype=object)
    if matrix.shape != (expected_rows, 2):
        raise ValueError("Invalid probability matrix shape or row count")
    columns = [probabilities(matrix[:, index], expected_rows) for index in range(2)]
    return np.asarray(columns[list(labels).index(1)], dtype=np.float64)
