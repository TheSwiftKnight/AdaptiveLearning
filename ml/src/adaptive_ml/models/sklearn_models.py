"""Train and reload the optimized-feature sklearn baseline pipelines."""

from threading import Lock
import warnings

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.utils.validation import check_is_fitted

from ..features.schema import feature_names
from .inputs import binary_training_labels, positive_class_probabilities


ESTIMATORS = {"logistic_regression": LogisticRegression, "random_forest": RandomForestClassifier}
FEATURE_NAMES = feature_names("optimized")
# Warning filters are process-global on supported Python versions through 3.13.
FIT_WARNING_LOCK = Lock()


def _matrix(values, names):
    matrix = np.asarray(values, dtype=np.float64)
    if matrix.ndim != 2 or matrix.shape[1] != len(names):
        raise ValueError(f"Expected {len(names)} features")
    return matrix


class SklearnFoldModel:
    def __init__(self, pipeline, *, fold_seed=None, convergence_policy=None, ordered_features=None):
        self.pipeline = pipeline
        self.fold_seed = fold_seed
        self.convergence_policy = convergence_policy
        self.ordered_features = FEATURE_NAMES if ordered_features is None else tuple(ordered_features)

    def fit(self, inputs):
        values = _matrix(inputs.values, self.ordered_features)
        labels = binary_training_labels(inputs.targets, len(values))
        correct = int(labels.sum())
        distribution = {"correct": correct, "incorrect": len(labels) - correct}
        if not all(distribution.values()):
            raise ValueError(f"Single-class outer training labels: {distribution}")

        with FIT_WARNING_LOCK, warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            self.pipeline.fit(values, labels)
        messages = [f"{item.category.__name__}: {item.message}" for item in captured]
        convergence_errors = [str(item.message) for item in captured
                              if issubclass(item.category, ConvergenceWarning)]
        if convergence_errors and self.convergence_policy == "fail":
            raise ValueError(f"Convergence failure: {' | '.join(convergence_errors)}")

        imputer = self.pipeline.named_steps["imputer"]
        estimator = self.pipeline.named_steps["model"]
        hyperparameters = {name: step.get_params(deep=False) for name, step in self.pipeline.steps}
        # The imputer's default sentinel is NaN, which JSON cannot represent as a number.
        hyperparameters["imputer"]["missing_values"] = "NaN"
        diagnostics = {
            "feature_names": list(self.ordered_features),
            "feature_dimension": len(self.ordered_features),
            "train_label_distribution": distribution,
            "actual_hyperparameters": hyperparameters,
            "imputer_statistics": imputer.statistics_.tolist(),
            "entirely_missing_training_features": [
                name for name, missing in zip(self.ordered_features, np.isnan(values).all(axis=0), strict=True)
                if missing
            ],
            "classes": estimator.classes_.tolist(),
            "warnings": messages,
        }
        if isinstance(estimator, LogisticRegression):
            scaler = self.pipeline.named_steps["scaler"]
            diagnostics.update(
                scaler_mean=scaler.mean_.tolist(), scaler_scale=scaler.scale_.tolist(),
                n_iter=estimator.n_iter_.tolist(),
                convergence_status="warning" if convergence_errors else "converged",
            )
        else:
            depths = [tree.get_depth() for tree in estimator.estimators_]
            root_only = depths.count(0)
            if root_only == len(depths):
                messages.append("All trees contain only a root node")
            diagnostics.update(
                n_estimators=len(depths), fold_seed=self.fold_seed,
                tree_depth_summary={"min": min(depths), "max": max(depths),
                                    "mean": sum(depths) / len(depths), "root_only_count": root_only},
            )
        return diagnostics

    def predict(self, values):
        matrix = _matrix(values, self.ordered_features)
        check_is_fitted(self.pipeline.named_steps["model"])
        if not len(matrix):
            return np.empty(0, dtype=np.float64)
        return positive_class_probabilities(self.pipeline.classes_, self.pipeline.predict_proba(matrix), len(matrix))


def make_model(model_id, configuration, fold_seed, *, ordered_features=None):
    settings = configuration["model_settings"][model_id]
    estimator_params = dict(settings["estimator"])
    steps = [("imputer", SimpleImputer(**settings["imputer"]))]
    if model_id == "logistic_regression":
        steps.append(("scaler", StandardScaler(**settings["scaler"])))
    else:
        estimator_params["random_state"] = fold_seed
    steps.append(("model", ESTIMATORS[model_id](**estimator_params)))
    pipeline = Pipeline(steps)
    if ordered_features is not None:
        pipeline.adaptive_ml_feature_names = tuple(ordered_features)
    return SklearnFoldModel(pipeline, fold_seed=fold_seed, ordered_features=ordered_features,
                            convergence_policy=settings.get("convergence_policy"))


def save_model(model, path):
    joblib.dump(model.pipeline, path)


def load_model(model_id, path, *, ordered_features=None):
    """Load a trusted pipeline after the shared loader has checked its metadata."""
    pipeline = joblib.load(path)
    expected = [("imputer", SimpleImputer)]
    if model_id == "logistic_regression":
        expected.append(("scaler", StandardScaler))
    expected.append(("model", ESTIMATORS[model_id]))
    if type(pipeline) is not Pipeline or [(name, type(step)) for name, step in pipeline.steps] != expected:
        raise ValueError(f"Unexpected sklearn pipeline steps for {model_id}")
    custom_order = None if ordered_features is None else tuple(ordered_features)
    if getattr(pipeline, "adaptive_ml_feature_names", None) != custom_order:
        raise ValueError("Fitted sklearn pipeline feature order mismatch")
    width = len(FEATURE_NAMES if custom_order is None else custom_order)
    for name, step in pipeline.steps:
        check_is_fitted(step)
        if getattr(step, "n_features_in_", None) != width:
            raise ValueError(f"Unexpected fitted feature dimension in pipeline step {name}")
    imputer = pipeline.named_steps["imputer"]
    if (imputer.strategy != "median" or not imputer.keep_empty_features or imputer.add_indicator
            or imputer.statistics_.shape != (width,)
            or not np.isfinite(imputer.statistics_).all()):
        raise ValueError("Invalid fitted median imputer")
    positive_class_probabilities(pipeline.classes_, np.empty((0, 2)), 0)
    return SklearnFoldModel(pipeline, ordered_features=custom_order)
