"""Probability scores and calibration diagnostics for a common set of targets."""

from dataclasses import dataclass
from math import fsum

import numpy as np
from scipy.optimize import root
from scipy.special import expit, logit
from sklearn.metrics import roc_auc_score

from ..models.inputs import probability
from .config import (ACCURACY_THRESHOLD, CALIBRATION_GRADIENT_TOLERANCE, CALIBRATION_MAX_EVALUATIONS,
                     CLIP_EPSILON, HISTOGRAM_BINS)


METRIC_DIRECTIONS = {
    "roc_auc": ("higher", None),
    "log_loss": ("lower", None),
    "brier_score": ("lower", None),
    "accuracy": ("higher", None),
    "ece": ("lower", None),
    "calibration_intercept": ("ideal", 0.0),
    "calibration_slope": ("ideal", 1.0),
}


@dataclass(frozen=True)
class MetricResult:
    value: float | None
    reason: str | None = None


def additive_scores(labels, probabilities):
    clipped = np.clip(probabilities, CLIP_EPSILON, 1 - CLIP_EPSILON)
    return {
        "log_loss": -np.where(labels, np.log(clipped), np.log1p(-clipped)),
        "brier_score": np.square(probabilities - labels),
        "accuracy": (probabilities >= ACCURACY_THRESHOLD) == labels,
    }


def _bin_reliability(labels, probabilities, children, requested):
    if not len(labels):
        return []
    quantiles = np.quantile(probabilities, np.arange(1, requested) / requested, method="inverted_cdf")
    cuts = np.unique(quantiles[quantiles < probabilities.max()])
    assignments = np.searchsorted(cuts, probabilities, side="left")
    boundaries = [0.0, *cuts.tolist(), 1.0]
    bins = []
    for index, (lower, upper) in enumerate(zip(boundaries, boundaries[1:])):
        members = assignments == index
        count = int(members.sum())
        positives = int(labels[members].sum())
        bins.append({
            "bin_id": index, "lower_bound": lower, "upper_bound": upper,
            "interval_closure": "[]" if index == 0 else "(]",
            "count": count, "child_count": None if children is None else len(set(children[members])),
            "positive_count": positives,
            "mean_predicted_probability": fsum(probabilities[members]) / count,
            "observed_positive_rate": positives / count,
            "requested_bin_count": requested, "actual_bin_count": len(boundaries) - 1,
        })
    return bins


def _histogram(probabilities):
    boundaries = [index / HISTOGRAM_BINS for index in range(HISTOGRAM_BINS + 1)]
    counts, _ = np.histogram(probabilities, bins=boundaries)
    return [
        {"bin_id": index, "lower_bound": float(boundaries[index]), "upper_bound": float(boundaries[index + 1]),
         "interval_closure": "[]" if index == HISTOGRAM_BINS - 1 else "[)", "count": int(count),
         "requested_bin_count": HISTOGRAM_BINS, "actual_bin_count": HISTOGRAM_BINS}
        for index, count in enumerate(counts)
    ]


def _calibration(labels, probabilities):
    if not len(labels):
        return None, None, "empty_subset"
    if np.all(labels == labels[0]):
        return None, None, "single_class"
    logits = logit(np.clip(probabilities, CLIP_EPSILON, 1 - CLIP_EPSILON))
    if np.all(logits == logits[0]):
        return None, None, "constant_logit"
    zeros, ones = logits[labels == 0], logits[labels == 1]
    gap = max(ones.min() - zeros.max(), zeros.min() - ones.max())
    if gap >= 0:
        return None, None, "complete_separation" if gap > 0 else "quasi_complete_separation"

    center = fsum(logits) / len(logits)
    scale = float(np.std(logits))
    design = np.column_stack((np.ones(len(logits)), (logits - center) / scale))
    if np.linalg.matrix_rank(design) < 2:
        return None, None, "rank_deficient"

    def gradient(coef):
        return design.T @ (expit(design @ coef) - labels) / len(labels)

    def hessian(coef):
        fitted = expit(design @ coef)
        return design.T @ (design * (fitted * (1 - fitted))[:, None]) / len(labels)

    solution = root(gradient, [logit(labels.mean()), 0.0], jac=hessian, method="hybr",
                    options={"maxfev": CALIBRATION_MAX_EVALUATIONS})
    slope = float(solution.x[1] / scale)
    intercept = float(solution.x[0] - slope * center)
    if not np.isfinite([intercept, slope]).all():
        return None, None, "non_finite_estimates"
    if not solution.success or not np.linalg.norm(gradient(solution.x), np.inf) <= CALIBRATION_GRADIENT_TOLERANCE:
        return None, None, "optimizer_failure"
    return intercept, slope, None


def metric_results(y, p, bins):
    """Score prevalidated arrays using their equal-frequency reliability bins."""
    if not len(y):
        return dict.fromkeys(METRIC_DIRECTIONS, MetricResult(None, "empty_subset"))
    auc = MetricResult(None, "single_class") if np.all(y == y[0]) else MetricResult(float(roc_auc_score(y, p)))
    alpha, beta, reason = _calibration(y, p)
    ece = fsum(row["count"] * abs(row["mean_predicted_probability"] - row["observed_positive_rate"])
               for row in bins) / len(y)
    return {
        "roc_auc": auc,
        **{name: MetricResult(fsum(values.tolist()) / len(y))
           for name, values in additive_scores(y, p).items()},
        "ece": MetricResult(ece),
        "calibration_intercept": MetricResult(alpha, reason),
        "calibration_slope": MetricResult(beta, reason),
    }


def bootstrap_metrics(y, p, *, requested_bins):
    return metric_results(y, p, _bin_reliability(y, p, None, requested_bins))


def score(labels, probabilities, children, *, requested_bins):
    labels, probabilities, children = tuple(labels), tuple(probabilities), tuple(children)
    if not len(labels) == len(probabilities) == len(children):
        raise ValueError("Labels, probabilities and children must have equal length")
    if any(type(label) is not int or label not in (0, 1) for label in labels):
        raise ValueError("Only integer binary labels are allowed")
    y = np.array(labels, dtype=int)
    p = np.array([probability(value) for value in probabilities], dtype=float)
    bins = _bin_reliability(y, p, np.asarray(children), requested_bins)
    return metric_results(y, p, bins), bins, _histogram(p)
