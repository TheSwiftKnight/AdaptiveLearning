"""Aggregate verified evaluation predictions and build the sequential tables."""

from collections import defaultdict
from dataclasses import dataclass, replace
from math import fsum
from statistics import stdev

import numpy as np

from .comparison import compare
from .config import COLD_START_SEQUENCE_BINS, COLD_START_SEQUENCES, RELIABILITY_BINS
from .metrics import METRIC_DIRECTIONS, MetricResult, additive_scores, score


@dataclass(frozen=True)
class Scope:
    name: str
    id: int | None
    row_count: int
    child_count: int
    session_count: int
    positive_count: int
    k: int | None = None

    def document(self):
        return {"scenario": "sequential" if self.k is None else "cold-start", "k": self.k,
                "scope": self.name, "scope_id": self.id,
                "row_count": self.row_count, "child_count": self.child_count, "session_count": self.session_count,
                "positive_count": self.positive_count, "negative_count": self.row_count - self.positive_count}


def _indices_by(responses, attribute):
    index = defaultdict(list)
    for position, row in enumerate(responses):
        index[getattr(row, attribute)].append(position)
    return index


def _scope(responses, indices, name, scope_id=None):
    rows = [responses[index] for index in indices]
    return Scope(name, scope_id, len(rows), len({row.child_id for row in rows}),
                 len({row.session_id for row in rows}), sum(row.label for row in rows))


def _metric_rows(scope, model, results, statistic="point", **extra):
    return [{**scope.document(), "model_id": model, "metric": metric, "statistic": statistic,
             "value": result.value, "reason": result.reason,
             "valid_fold_count": None, "undefined_fold_count": None, **extra}
            for metric, result in results.items()]


def _fold_summary(pooled, scores, models):
    scope = replace(pooled, name="fold_summary")
    folds = [by_model for key, by_model in scores.items() if key.name == "fold"]
    rows = []
    for model in models:
        for metric in METRIC_DIRECTIONS:
            values = [fold[model][metric].value for fold in folds if fold[model][metric].value is not None]
            counts = {"valid_fold_count": len(values), "undefined_fold_count": len(folds) - len(values)}
            mean = MetricResult(fsum(values) / len(values)) if values else MetricResult(None, "no_defined_folds")
            sd = MetricResult(stdev(values)) if len(values) >= 2 else MetricResult(None, "insufficient_defined_folds")
            rows.extend(_metric_rows(scope, model, {metric: mean}, "mean", **counts))
            rows.extend(_metric_rows(scope, model, {metric: sd}, "sample_sd", **counts))
    return rows


def _entity_summaries(inputs, labels):
    responses = inputs.responses
    entities = {kind: _indices_by(responses, f"{kind}_id") for kind in ("child", "session")}
    rows = []
    for model, probabilities in inputs.probabilities.items():
        losses = additive_scores(np.asarray(labels), np.asarray(probabilities))
        for kind, groups in entities.items():
            for entity_id, indices in groups.items():
                subset = _scope(responses, indices, kind)
                child = responses[indices[0]].child_id
                rows.append({
                    **subset.document(), "scope_id": entity_id, "model_id": model, "child_id": child,
                    "brier_sum": fsum(losses["brier_score"][indices]),
                    "log_loss_sum": fsum(losses["log_loss"][indices]),
                    "correct_prediction_count": int(losses["accuracy"][indices].sum()),
                })
    return rows


def scoped_metrics(responses, probabilities_by_model, fold_count, *, k=None):
    labels, children = [row.label for row in responses], [row.child_id for row in responses]
    folds, levels = (_indices_by(responses, field) for field in ("fold_id", "level"))
    subsets = [("pooled", None, range(len(responses)))]
    subsets.extend(("fold", fold, folds[fold]) for fold in range(fold_count))
    subsets.extend(("level", level, levels[level]) for level in range(1, 6))
    bin_counts = RELIABILITY_BINS
    if k is not None:
        sequences = _indices_by(responses, "seq_num")
        subsets.extend(("seq", seq, sequences[seq]) for seq in COLD_START_SEQUENCES)
        bin_counts = {**RELIABILITY_BINS, "seq": COLD_START_SEQUENCE_BINS}
    metrics, calibration, histogram, scores = [], [], [], {}
    for name, scope_id, indices in subsets:
        scope = replace(_scope(responses, indices, name, scope_id), k=k)
        scores[scope] = {}
        for model, probabilities in probabilities_by_model.items():
            results, bins, hist = score((labels[i] for i in indices), (probabilities[i] for i in indices),
                                       (children[i] for i in indices), requested_bins=bin_counts[name])
            scores[scope][model] = results
            metrics.extend(_metric_rows(scope, model, results))
            if k is None:
                context = {**scope.document(), "model_id": model}
                calibration.extend({**context, **row, "boundary_policy": "unique_interior_quantiles_below_max"}
                                   for row in bins)
                histogram.extend({**context, **row, "boundary_policy": "equal_width_unit_interval"} for row in hist)
    metrics.extend(_fold_summary(next(iter(scores)), scores, probabilities_by_model))
    return metrics, calibration, histogram, scores


def sequential_tables(inputs):
    metrics, calibration, histogram, scores = scoped_metrics(
        inputs.responses, inputs.probabilities, inputs.training_report["run"]["actual_fold_count"],
    )
    paired, unrequested = compare(inputs.models, scores)
    return {
        "sequential_metrics.jsonl": metrics, "paired_comparisons.jsonl": paired,
        "calibration_bins.jsonl": calibration, "probability_histogram.jsonl": histogram,
        "entity_summaries.jsonl": _entity_summaries(inputs, [row.label for row in inputs.responses]),
    }, unrequested
