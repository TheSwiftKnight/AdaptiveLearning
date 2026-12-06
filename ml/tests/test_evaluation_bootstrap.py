from math import fsum
from types import SimpleNamespace

import numpy as np
import pytest

from adaptive_ml.evaluation.bootstrap import bootstrap_tables, child_draws
from adaptive_ml.evaluation.comparison import BASELINE, OPTIMIZED, STATIC, compare
from adaptive_ml.evaluation.sequential import scoped_metrics


def responses(labels, children, sessions):
    return tuple(SimpleNamespace(label=y, child_id=child, session_id=session, fold_id=0, level=1, seq_num=6)
                 for y, child, session in zip(labels, children, sessions, strict=True))


def canonical_tables(scenarios):
    tables = {"cold_start_metrics.jsonl": []}
    for k, (rows, models) in scenarios.items():
        metrics, bins, _, scores = scoped_metrics(rows, models, 1, k=k)
        if k is None:
            tables["sequential_metrics.jsonl"] = metrics
            tables["calibration_bins.jsonl"] = bins
            tables["paired_comparisons.jsonl"], _ = compare(models, scores)
        else:
            tables["cold_start_metrics.jsonl"].extend(metrics)
    return tables


def select(rows, model, k, comparison, metric, reference_k=None):
    row, = [row for row in rows if (row["model_id"], row["k"], row["comparison"], row["metric"], row["reference_k"])
            == (model, k, comparison, metric, reference_k)]
    return row


def test_bootstrap_keeps_all_sessions_and_child_multiplicities_across_models_and_prefixes():
    labels = [1, 0, 1, 0, 0, 1]
    children = ["c", "a", "a", "b", "c", "a"]
    rows = responses(labels, children, ["c1", "a1", "a2", "b1", "c1", "a2"])
    reference = [0.2, 0.4, 0.3, 0.5, 0.4, 0.6]
    middle = [0.4, 0.3, 0.5, 0.4, 0.5, 0.7]
    later = [0.3, 0.2, 0.7, 0.4, 0.5, 0.6]
    scenarios = {None: (rows, {STATIC: reference, OPTIMIZED: middle}),
                 0: (rows, {STATIC: reference, OPTIMIZED: middle}),
                 3: (rows, {STATIC: reference, OPTIMIZED: later}),
                 5: (rows, {STATIC: reference, OPTIMIZED: later})}
    tables = canonical_tables(scenarios)
    artifacts = bootstrap_tables(scenarios, tables, "smoke")
    assert artifacts == bootstrap_tables(dict(reversed(list(scenarios.items()))), tables, "smoke")
    intervals = artifacts["bootstrap_intervals.jsonl"]

    sampled = np.random.default_rng(42).choice(sorted(set(children)), (50, 3), replace=True)
    expected_scores, model_differences, prefix_differences = [], [], []
    for draw in sampled:
        indices = [i for child in draw for i, value in enumerate(children) if value == child]

        def brier(probabilities):
            return fsum((labels[i] - probabilities[i]) ** 2 for i in indices) / len(indices)

        expected_scores.append(brier(middle))
        model_differences.append(brier(middle) - brier(reference))
        prefix_differences.append(brier(later) - brier(middle))
    for k, comparison, reference_k, values in (
        (None, "model_metric", None, expected_scores), (None, "model_pair", None, model_differences),
        (0, "model_pair", 0, model_differences), (3, "prefix_pair", 0, prefix_differences),
    ):
        row = select(intervals, OPTIMIZED, k, comparison, "brier_score", reference_k)
        assert (row["ci_lower"], row["ci_upper"]) == pytest.approx(np.percentile(values, (2.5, 97.5)))
        assert (row["child_count"], row["session_count"], row["row_count"]) == (3, 4, 6)
        assert (row["valid_replicates"], row["undefined_replicates"]) == (50, 0)
    static = select(intervals, STATIC, 5, "prefix_pair", "brier_score", 0)
    assert (static["point_estimate"], static["ci_lower"], static["ci_upper"]) == (0, 0, 0)

    bins = artifacts["calibration_intervals.jsonl"]
    fixed = next(row for row in bins if (row["scope"], row["model_id"], row["bin_id"]) == ("pooled", STATIC, 0))
    expected_rates = []
    for draw in sampled:
        members = [labels[i] for child in draw for i, value in enumerate(children)
                   if child == value and reference[i] <= fixed["upper_bound"]]
        if members:
            expected_rates.append(sum(members) / len(members))
    assert (fixed["ci_lower"], fixed["ci_upper"]) == pytest.approx(np.percentile(expected_rates, (2.5, 97.5)))
    assert fixed["valid_replicates"] == len(expected_rates) < 50


def test_bootstrap_counts_jointly_defined_pairs_and_does_not_impute():
    rows = responses([0, 1, 0, 1], ["a", "b", "c", "d"], ["1", "2", "3", "4"])
    scenarios = {None: (rows, {STATIC: [0.4] * 4, OPTIMIZED: [0.2, 0.5, 0.7, 0.4]})}
    tables = canonical_tables(scenarios)
    intervals = bootstrap_tables(scenarios, tables, "smoke")["bootstrap_intervals.jsonl"]
    auc = select(intervals, OPTIMIZED, None, "model_pair", "roc_auc")
    _, weights = child_draws(["a", "b", "c", "d"], 50)
    valid = sum(bool(draw[0] + draw[2]) and bool(draw[1] + draw[3]) for draw in weights)
    assert 0 < valid < 50 and (auc["valid_replicates"], auc["undefined_replicates"]) == (valid, 50 - valid)
    slope = select(intervals, OPTIMIZED, None, "model_pair", "calibration_slope")
    assert slope["reason"] == "right:constant_logit" and slope["valid_replicates"] == 0
    assert slope["point_estimate"] is slope["ci_lower"] is slope["ci_upper"] is None
    assert slope["ci_reason"] == "no_defined_replicates"


@pytest.mark.parametrize("children,labels,expected", [([], [], None), (["a", "a"], [1, 1], 0.5625)])
def test_empty_and_single_child_samples(children, labels, expected):
    rows = responses(labels, children, range(len(children)))
    scenarios = {None: (rows, {BASELINE: [0.25] * len(labels)})}
    intervals = bootstrap_tables(scenarios, canonical_tables(scenarios), "smoke")["bootstrap_intervals.jsonl"]
    brier = select(intervals, BASELINE, None, "model_metric", "brier_score")
    assert (brier["point_estimate"], brier["ci_lower"], brier["ci_upper"]) == (expected,) * 3
    assert brier["valid_replicates"] == (50 if children else 0)
    auc = select(intervals, BASELINE, None, "model_metric", "roc_auc")
    assert auc["valid_replicates"] == 0 and auc["reason"] == ("single_class" if children else "empty_subset")
