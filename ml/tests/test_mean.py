import json

import numpy as np
import pytest

from adaptive_ml.models.inputs import TrainingInputs
from adaptive_ml.models.mean import PerLevelMean, load_model, project_difficulty, save_model


def fit_mean(levels, labels):
    model = PerLevelMean()
    diagnostics = model.fit(TrainingInputs(levels, labels, ()))
    return model, diagnostics


def test_mean_golden_counts_smoothing_and_fallback(tmp_path):
    model, diagnostics = fit_mean([1, 1, 1, 2, 2, 3, 3, 5], [1, 0, 0, 1, 1, 0, 0, 1])
    expected = [1 / 3, 2.5 / 3, 0.5 / 3, 4.5 / 9, 1.5 / 2]
    np.testing.assert_array_equal(model.predict([1, 2, 3, 4, 5]), expected)
    assert diagnostics["training_counts_by_level"] == {"1": 3, "2": 2, "3": 2, "4": 0, "5": 1}
    assert diagnostics["correct_counts_by_level"] == {"1": 1, "2": 2, "3": 0, "4": 0, "5": 1}
    assert diagnostics["incorrect_counts_by_level"] == {"1": 2, "2": 0, "3": 2, "4": 0, "5": 0}
    assert diagnostics["smoothed_levels"] == ["2", "3", "5"]
    assert diagnostics["missing_levels"] == ["4"]
    assert "no outer training responses" in diagnostics["warnings"][0]
    candidates = project_difficulty(({"question_difficulty": 1, "age_month": 40},
                                     {"question_difficulty": 1, "age_month": 60, "history_count": 9}))
    np.testing.assert_array_equal(model.predict(candidates), [1 / 3, 1 / 3])
    path = tmp_path / "parameters.json"
    save_model(model, path)
    restored = load_model(path)
    assert restored.parameters == model.parameters
    np.testing.assert_array_equal(restored.predict([1, 2, 3, 4, 5]), expected)


@pytest.mark.parametrize("label", [0, 1])
def test_mean_all_labels_identical(label):
    model, diagnostics = fit_mean([3, 3], [label, label])
    np.testing.assert_array_equal(model.predict([3, 4]), [(2 * label + 0.5) / 3] * 2)
    assert any("Single-class" in message for message in diagnostics["warnings"])


@pytest.mark.parametrize("levels,labels,message", [
    ([], [], "empty"),
    ([0], [1], "Difficulty"),
    ([6], [1], "Difficulty"),
    ([1.0], [1], "Difficulty"),
    ([True], [1], "Difficulty"),
    ([1], [True], "labels"),
    ([1], [2], "labels"),
    ([1, 2], [1], "labels"),
])
def test_mean_rejects_invalid_training(levels, labels, message):
    with pytest.raises(ValueError, match=message):
        fit_mean(levels, labels)


@pytest.mark.parametrize("key,value,message", [
    ("model_id", "other", "schema or model ID"),
    ("schema_version", "other", "schema or model ID"),
    ("probability_by_level", {"1": 0.5}, "difficulty keys"),
    ("training_counts_by_level", dict.fromkeys("12345", -1), "training counts"),
    ("global_fallback_probability", float("inf"), "finite number"),
    ("global_fallback_probability", -0.1, "finite number"),
    ("global_fallback_probability", 0.8, "disagree"),
    ("smoothing_policy", "always", "disagree"),
    ("fallback_levels", [], "disagree"),
])
def test_mean_rejects_invalid_saved_parameters(tmp_path, key, value, message):
    model, _ = fit_mean([1, 1], [0, 1])
    path = tmp_path / "parameters.json"
    path.write_text(json.dumps({**model.parameters, key: value}))
    with pytest.raises(ValueError, match=message):
        load_model(path)
