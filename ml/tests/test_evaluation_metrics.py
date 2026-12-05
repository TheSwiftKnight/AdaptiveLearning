import json
from dataclasses import replace
from pathlib import Path

import pytest

from adaptive_ml.evaluation.config import EvaluationConfig, load_evaluation_config, validate_evaluation_config
from adaptive_ml.evaluation.metrics import score
from adaptive_ml.data.ingest import canonical


PROFILE = Path(__file__).resolve().parents[1] / "configs/evaluation_full.json"


@pytest.mark.parametrize("profile", ["full", "smoke"])
def test_approved_config(profile):
    config = load_evaluation_config(PROFILE.with_name(f"evaluation_{profile}.json"), purpose="engineering")
    assert config.profile == profile
    assert config.document()["metric_policy"] == EvaluationConfig("full", "engineering").document()["metric_policy"]


@pytest.mark.parametrize(("path", "replacement"), [
    (("schema_version",), "t7-config-v2"), (("mode",), "both"),
    (("profile",), "unknown"), (("new_field",), True),
    (("metric_policy", "accuracy_threshold"), 0.4),
    (("metric_policy", "clipping", "epsilon"), True),
    (("metric_policy", "reliability", "quantile_method"), "linear"),
    (("comparison_pair_policy",), "custom"),
])
def test_invalid_config(tmp_path, path, replacement):
    config = json.loads(PROFILE.read_bytes())
    entry = config if len(path) == 1 else config[path[0]]
    if len(path) == 3:
        entry = entry[path[1]]
    entry[path[-1]] = replacement
    target = tmp_path / "config.json"
    target.write_bytes(canonical(config))
    with pytest.raises(ValueError):
        load_evaluation_config(target, purpose="engineering")


def test_duplicate_config_key(tmp_path):
    path = tmp_path / "config.json"
    path.write_bytes(PROFILE.read_bytes().replace(b'"epsilon":', b'"epsilon":1,"epsilon":'))
    with pytest.raises(ValueError, match="Duplicate"):
        load_evaluation_config(path, purpose="engineering")


@pytest.mark.parametrize("overrides", [
    {"purpose": "research"}, {"mode": "cold-start"}, {"mode": "both"}, {"models": ()},
    {"models": ("test_double",)}, {"models": ("per_level_mean", "per_level_mean")},
])
def test_invalid_api_config(overrides):
    config = replace(EvaluationConfig("full", "engineering"), **overrides)
    with pytest.raises(ValueError):
        validate_evaluation_config(config)


def _score(y, p, requested=10):
    return score(y, p, ["child"] * len(y), requested_bins=requested)


def test_golden_metrics():
    from math import log

    values, bins, histogram = _score([0, 1], [0.25, 0.75])
    expected = {"roc_auc": 1, "brier_score": 0.0625, "log_loss": -log(0.75), "accuracy": 1, "ece": 0.25}
    assert {name: values[name].value for name in expected} == pytest.approx(expected)
    assert values["calibration_slope"].reason == "complete_separation"
    assert [row["count"] for row in bins] == [1, 1]
    assert len(histogram) == 10 and sum(row["count"] for row in histogram) == 2


def test_accuracy_boundary_and_exact_probabilities():
    metrics, bins, histogram = _score([0, 1, 1], [0, 0.5, 1])
    assert metrics["accuracy"].value == 1
    assert metrics["brier_score"].value == pytest.approx(0.25 / 3)
    assert bins[0]["mean_predicted_probability"] == 0
    assert bins[-1]["mean_predicted_probability"] == 1
    assert histogram[0]["count"] == histogram[-1]["count"] == histogram[5]["count"] == 1


def test_empty_and_single_class_are_serializable():
    empty, bins, histogram = _score([], [])
    assert all(result.value is None and result.reason == "empty_subset" for result in empty.values())
    assert bins == [] and all(row["count"] == 0 for row in histogram)
    assert b"null" in canonical({key: value.__dict__ for key, value in empty.items()})
    one_class, *_ = _score([0, 0], [0, 0.4])
    assert one_class["roc_auc"].reason == one_class["calibration_intercept"].reason == "single_class"
    assert all(one_class[name].value is not None for name in ("log_loss", "brier_score", "accuracy", "ece"))


def test_ties_and_constant_prediction():
    metrics, bins, _ = _score([0, 1, 0, 1], [0.4] * 4)
    assert metrics["roc_auc"].value == 0.5
    assert metrics["calibration_slope"].reason == "constant_logit"
    assert len(bins) == 1 and bins[0]["count"] == 4
    metrics, bins, hist = _score([0, 1, 0, 1, 1, 1], [0, 0, 0.2, 0.2, 0.2, 1])
    assert [row["count"] for row in bins] == [2, 3, 1]
    assert [row["interval_closure"] for row in bins] == ["[]", "(]", "(]"]
    assert sum(row["count"] for row in hist) == 6
    assert metrics["roc_auc"].value == 11 / 16


@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, -0.01, 1.01, "0.5"])
def test_invalid_probability(value):
    with pytest.raises(ValueError, match="Probability"):
        _score([1], [value])


@pytest.mark.parametrize("label", [2, True, 0.0, None])
def test_invalid_labels(label):
    with pytest.raises(ValueError, match="integer binary labels"):
        _score([label], [0.3])


def test_calibration_known_finite_solution():
    # The observed proportions at the two logits are exactly the predicted probabilities.
    metrics, *_ = _score([0, 0, 0, 1, 0, 1, 1, 1], [0.25] * 4 + [0.75] * 4)
    assert metrics["calibration_intercept"].value == pytest.approx(0.0, abs=1e-12)
    assert metrics["calibration_slope"].value == pytest.approx(1.0)


@pytest.mark.parametrize(("probabilities", "reason"), [
    ([0, 0.5, 0.5, 1], "quasi_complete_separation"),
    ([1, 0.75, 0.25, 0], "complete_separation"),
])
def test_calibration_separation(probabilities, reason):
    metrics, *_ = _score([0, 0, 1, 1], probabilities)
    for name in ("calibration_intercept", "calibration_slope"):
        assert metrics[name].value is None and metrics[name].reason == reason
