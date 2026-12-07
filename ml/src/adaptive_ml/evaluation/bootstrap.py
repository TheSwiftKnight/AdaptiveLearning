"""Estimate uncertainty conditional on the verified held-out predictions."""

from itertools import combinations

import numpy as np

from .comparison import PAIRS
from .config import BOOTSTRAP_PERCENTILES, BOOTSTRAP_REPLICATES, BOOTSTRAP_SEED, RELIABILITY_BINS
from .metrics import METRIC_DIRECTIONS, bootstrap_metrics


SUPPORT_FIELDS = ("row_count", "child_count", "session_count", "positive_count", "negative_count")


def child_draws(children, replicates):
    """Return child indexes and one multiplicity vector per paired replicate."""
    ordered = {child: index for index, child in enumerate(sorted(set(children)))}
    size = len(ordered)
    rng = np.random.Generator(np.random.PCG64(BOOTSTRAP_SEED))
    counts = np.zeros((replicates, size), dtype=np.int64)
    if size:
        sampled = rng.integers(size, size=(replicates, size))
        np.add.at(counts, (np.arange(replicates)[:, None], sampled), 1)
    return ordered, counts


def _interval(samples, replicates):
    bounds = np.percentile(samples, BOOTSTRAP_PERCENTILES, method="linear").tolist() if len(samples) else [None, None]
    return {
        "ci_lower": bounds[0], "ci_upper": bounds[1], "replicate_count": replicates,
        "valid_replicates": len(samples), "undefined_replicates": replicates - len(samples),
        "ci_reason": None if len(samples) else "no_defined_replicates",
    }


def _estimate_rows(tables, scenarios, model_pairs):
    points = {(row["k"], row["model_id"], row["metric"]): row
              for name in ("sequential_metrics.jsonl", "cold_start_metrics.jsonl")
              for row in tables.get(name, ()) if row["scope"] == "pooled"}
    original_pairs = {(row["left_model_id"], row["right_model_id"], row["metric"]): row
                      for row in tables.get("paired_comparisons.jsonl", ()) if row["scope"] == "pooled"}

    prefix_pairs = tuple(combinations(sorted(key for key in scenarios if key is not None), 2))
    for left, point in points.items():
        k, model, metric = left
        comparisons = [("model_metric", None)]
        comparisons.extend(("model_pair", (k, other, metric)) for candidate, other in model_pairs
                           if candidate == model and (k, other, metric) in points)
        comparisons.extend(("prefix_pair", (shorter, model, metric))
                           for shorter, longer in prefix_pairs
                           if k == longer)
        for comparison, right in comparisons:
            reference = points[right] if right else None
            value, reason = point["value"], point["reason"]
            if reference is not None:
                reason = ",".join(f"{side}:{row['reason']}" for side, row in
                                  (("left", point), ("right", reference)) if row["reason"]) or None
                value = None if reason else value - reference["value"]
                if k is None:
                    pair = original_pairs[model, right[1], metric]
                    value, reason = pair["delta"], pair["reason"]
            direction, ideal = METRIC_DIRECTIONS[metric]
            yield left, right, {
                "scenario": point["scenario"], "k": k, "scope": "pooled", "scope_id": None,
                "comparison": comparison, "model_id": model,
                "reference_model_id": right[1] if right else None, "reference_k": right[0] if right else None,
                "metric": metric, "point_estimate": value, "reason": reason,
                "left_value": point["value"], "right_value": reference["value"] if reference else None,
                "direction": direction, "ideal_value": ideal,
                **{field: point[field] for field in SUPPORT_FIELDS},
            }


def _calibration_intervals(scenario, bins, ordered, draws):
    if not bins:
        return []
    responses, probabilities = scenario
    labels = np.asarray([row.label for row in responses])
    children = np.asarray([ordered[row.child_id] for row in responses], dtype=int)
    scopes = {("pooled", None): np.ones(len(responses), dtype=bool)}
    for scope, attribute in (("fold", "fold_id"), ("level", "level")):
        values = np.asarray([getattr(row, attribute) for row in responses])
        scopes.update({(scope, value): values == value for value in set(values)})
    probabilities = {model: np.asarray(values) for model, values in probabilities.items()}
    intervals = []
    for row in bins:
        p = probabilities[row["model_id"]]
        lower = p >= row["lower_bound"] if row["interval_closure"] == "[]" else p > row["lower_bound"]
        mask = scopes[row["scope"], row["scope_id"]] & lower & (p <= row["upper_bound"])
        counts = np.bincount(children[mask], minlength=len(ordered))
        positives = np.bincount(children[mask & (labels == 1)], minlength=len(ordered))
        sampled_counts = draws @ counts
        valid = sampled_counts > 0
        rates = (draws[valid] @ positives) / sampled_counts[valid]
        intervals.append({**row, **_interval(rates, len(draws))})
    return intervals


def bootstrap_tables(scenarios, tables, profile, *, model_pairs=PAIRS):
    """Use the same child multiplicities for all prediction sets and comparisons."""
    population = (row.child_id for responses, _ in scenarios.values() for row in responses)
    ordered, draws = child_draws(population, BOOTSTRAP_REPLICATES[profile])
    prepared = {}
    for k, (responses, by_model) in scenarios.items():
        children = np.asarray([ordered[row.child_id] for row in responses], dtype=int)
        labels = np.asarray([row.label for row in responses], dtype=int)
        prepared[k] = (children, labels, {model: np.asarray(p) for model, p in by_model.items()})
    estimates = [(left, right, row, []) for left, right, row in _estimate_rows(tables, scenarios, model_pairs)]
    for draw in draws:
        scores = {}
        for k, (children, labels, by_model) in prepared.items():
            multiplicities = draw[children]
            y = np.repeat(labels, multiplicities)
            for model, p in by_model.items():
                results = bootstrap_metrics(y, np.repeat(p, multiplicities), requested_bins=RELIABILITY_BINS["pooled"])
                scores.update({(k, model, metric): result.value for metric, result in results.items()})
        for left, right, _, samples in estimates:
            value = scores[left]
            reference = scores[right] if right else 0.0
            if value is not None and reference is not None:
                samples.append(value - reference)

    result = {"bootstrap_intervals.jsonl": [{**row, **_interval(samples, len(draws))}
                                             for _, _, row, samples in estimates]}
    if None in scenarios:
        result["calibration_intervals.jsonl"] = _calibration_intervals(
            scenarios[None], tables["calibration_bins.jsonl"], ordered, draws,
        )
    return result
