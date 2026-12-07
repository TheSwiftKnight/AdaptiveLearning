import json
import warnings
from copy import deepcopy

import joblib
import numpy as np
import pytest
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from adaptive_ml import cli
from adaptive_ml.data.split import load_splits
from adaptive_ml.features.schema import feature_names
from adaptive_ml.models.artifacts import load_fold_model, training_identity_fields
from adaptive_ml.models.config import TrainingConfig, load_training_config
from adaptive_ml.models.inputs import TrainingInputs
from adaptive_ml.models.registry import REGISTRY, package_versions
from adaptive_ml.models.train import _fit_fold, run_training, validate_oof
from conftest import ROOT
from training_support import read_json, read_jsonl, training_inputs


BASELINES = ("per_level_mean", "logistic_regression", "random_forest")
SKLEARN_MODELS = BASELINES[1:]
FULL = ROOT / "ml/configs/training_full.json"
SMOKE = FULL.with_name("training_smoke.json")


@pytest.fixture
def matrix():
    values = np.arange(120, dtype=float).reshape(8, 15)
    values[0, 0] = np.nan
    values[:, -1] = np.nan
    return values


@pytest.mark.parametrize("model_id", SKLEARN_MODELS)
def test_fold_preprocessing_and_joblib_reload(tmp_path, model_id, matrix):
    train = matrix[:6]
    test = matrix[6:].copy()
    test[:, 0] = [10_000, 20_000]
    test[0, -1] = 25
    spec = REGISTRY[model_id]
    configuration = TrainingConfig("engineering", "smoke", 42, (model_id,)).document()
    model = spec.factory(configuration, 43)
    diagnostics = model.fit(TrainingInputs(train, np.array([0, 1, 0, 1, 0, 1]), ()))
    expected = train.copy()
    expected[0, 0] = 45
    expected[:, -1] = 0
    imputer = model.pipeline.named_steps["imputer"]
    np.testing.assert_array_equal(imputer.transform(train), expected)
    assert imputer.transform(test)[:, -1].tolist() == [25, 0]
    assert imputer.transform(test).shape == (2, 15)
    assert diagnostics["feature_names"] == list(feature_names("optimized"))
    assert diagnostics["feature_dimension"] == 15
    assert diagnostics["entirely_missing_training_features"] == [feature_names("optimized")[-1]]
    assert diagnostics["imputer_statistics"][0] == 45
    assert diagnostics["classes"] == [0, 1]
    if model_id == "logistic_regression":
        np.testing.assert_allclose(diagnostics["scaler_mean"], expected.mean(axis=0))
        np.testing.assert_allclose(diagnostics["scaler_scale"][:-1], expected.std(axis=0)[:-1])
        assert diagnostics["scaler_scale"][-1] == 1
        assert diagnostics["convergence_status"] == "converged"
        assert model.pipeline.named_steps["model"].l1_ratio == 0
    else:
        assert "scaler" not in model.pipeline.named_steps
        assert diagnostics["n_estimators"] == 12
        assert diagnostics["fold_seed"] == 43
        assert diagnostics["tree_depth_summary"] == {"min": 0, "max": 0, "mean": 0, "root_only_count": 12}
        assert any("root node" in message for message in diagnostics["warnings"])

    probabilities = model.predict(test)
    assert np.isfinite(probabilities).all() and ((0 <= probabilities) & (probabilities <= 1)).all()
    path = tmp_path / spec.codec.filename
    spec.codec.save(model, path)
    restored = spec.codec.load(path)
    np.testing.assert_allclose(restored.predict(test), probabilities, atol=1e-12, rtol=0)
    with pytest.raises(ValueError, match="Expected 15"):
        restored.predict(test[:, :10])
    joblib.dump(Pipeline(model.pipeline.steps[::-1]), path)
    with pytest.raises(ValueError, match="Unexpected sklearn pipeline steps"):
        spec.codec.load(path)


@pytest.mark.parametrize("budget,n_estimators", [("full", 300), ("smoke", 12)])
def test_forest_approved_parameters(budget, n_estimators):
    config = TrainingConfig("engineering", budget, 42, ("random_forest",))
    spec = REGISTRY["random_forest"]
    first = spec.factory(config.document(), config.fold_seed(0)).pipeline.named_steps["model"]
    second = spec.factory(config.document(), config.fold_seed(1)).pipeline.named_steps["model"]
    expected = {"n_estimators": n_estimators, "max_depth": 4, "min_samples_leaf": 10,
                "max_features": "sqrt", "bootstrap": True, "criterion": "gini",
                "class_weight": None, "n_jobs": 1}
    assert {key: first.get_params()[key] for key in expected} == expected
    assert (first.random_state, second.random_state) == (42, 43)
    assert first is not second


@pytest.mark.parametrize("model_id", SKLEARN_MODELS)
@pytest.mark.parametrize("label", [0, 1])
def test_sklearn_rejects_single_class(model_id, label, matrix):
    config = TrainingConfig("engineering", "smoke", 42, (model_id,))
    model = REGISTRY[model_id].factory(config.document(), 42)
    expected = {"correct": 8 * label, "incorrect": 8 * (1 - label)}
    with pytest.raises(ValueError, match=f"Single-class outer training labels: {expected}"):
        model.fit(TrainingInputs(matrix, np.full(8, label), ()))


def test_full_convergence_failure_is_atomic_and_smoke_keeps_warning(tmp_path, monkeypatch, training_inputs):
    original = LogisticRegression.fit

    def warn(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        warnings.warn("injected nonconvergence", ConvergenceWarning)
        return result

    monkeypatch.setattr(LogisticRegression, "fit", warn)
    model_id = "logistic_regression"
    full = load_training_config(FULL, purpose="engineering", models=[model_id])
    with pytest.raises(ValueError, match="logistic_regression fold 0: Convergence failure: injected"):
        run_training(*training_inputs, full, tmp_path / "full")
    assert not list(tmp_path.iterdir())
    smoke = load_training_config(SMOKE, purpose="engineering", models=[model_id])
    out = tmp_path / "smoke"
    run_training(*training_inputs, smoke, out)
    report = read_json(out / "training_report.json")
    assert all(fold["training_diagnostics"]["convergence_status"] == "warning"
               for fold in report["folds"][model_id])
    assert len(report["models"][model_id]["warnings"]) == 5


def fitted_parameters(model, model_id):
    if model_id == "per_level_mean":
        return model.parameters
    estimator = model.pipeline.named_steps["model"]
    if model_id == "logistic_regression":
        return estimator.coef_.tolist(), estimator.intercept_.tolist()
    # Compare all fitted tree fields without hashing the padding in sklearn's native node records.
    trees = []
    for tree in estimator.estimators_:
        state = tree.tree_.__getstate__()
        nodes = state["nodes"]
        trees.append((tree.random_state, {name: nodes[name].tolist() for name in nodes.dtype.names},
                      state["values"].tolist()))
    return trees


@pytest.mark.parametrize("model_id", BASELINES)
def test_fixed_outer_fold_fit_unchanged_by_testing_features_or_labels(tmp_path, training_inputs, model_id):
    split = load_splits(*training_inputs)
    part = split.get_fold(0)
    spec = REGISTRY[model_id]
    config = TrainingConfig("engineering", "smoke", 42, (model_id,))
    identity = training_identity_fields(spec, 0, split.report["input_provenance"]["feature_dataset_fingerprint"],
                                        split.report["fingerprints"]["split_fingerprint"], config.document(),
                                        42, package_versions(spec))
    states = []
    for change in ("original", "features", "labels"):
        records = deepcopy(part.test_records)
        for row in records:
            if change == "features":
                row["features"]["age_month"] += 1000
                row["features"]["question_difficulty"] = 1
            if change == "labels":
                row["target"]["is_correct"] = False
        stage = tmp_path / change
        predictions, manifest, _, _ = _fit_fold(stage, spec, part._replace(test_records=records), identity)
        model = spec.codec.load(stage / manifest["artifact_path"])
        state = fitted_parameters(model, model_id)
        states.append((manifest["training_diagnostics"], state))
        if change == "original":
            original = predictions
        if change == "labels":
            assert not any(row["y_true"] for row in predictions)
            assert [row["p_predicted"] for row in predictions] == [row["p_predicted"] for row in original]
    assert states[0] == states[1] == states[2]


@pytest.mark.parametrize("models", [(BASELINES[0],), BASELINES])
def test_public_baseline_training_and_verified_reload(tmp_path, training_inputs, models, capsys):
    features, folds = training_inputs
    out = tmp_path / "run"
    assert cli.main(["train", "--input", str(features), "--folds", str(folds), "--config", str(SMOKE),
                     "--purpose", "engineering", "--models", *models, "--out", str(out)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["completed_models"] == sorted(models)
    assert not result["comparison_complete"] and not result["test_only"]
    split = load_splits(features, folds)
    report = read_json(out / "training_report.json")
    config = load_training_config(SMOKE, purpose="engineering", models=models)
    assert result["configuration_fingerprint"] == config.fingerprint
    assert all(report["integrity"].values())
    predictions = {model_id: read_jsonl(out / model_id / "oof_predictions.jsonl") for model_id in models}
    validate_oof(predictions, split)
    assert all(len(rows) == 50 for rows in predictions.values())
    assert {path.name for path in out.iterdir() if path.is_dir()} == set(models)
    for model_id in models:
        kwargs = {"expected_dataset": report["inputs"]["feature_dataset_fingerprint"],
                  "expected_split": report["inputs"]["split_fingerprint"]}
        for fold_id in range(5):
            load_fold_model(out, model_id, fold_id, **kwargs)
            diagnostics = report["folds"][model_id][fold_id]["training_diagnostics"]
            assert "warnings" in diagnostics
        with pytest.raises(ValueError, match="split_fingerprint mismatch"):
            load_fold_model(out, model_id, 0, **{**kwargs, "expected_split": "other"})
