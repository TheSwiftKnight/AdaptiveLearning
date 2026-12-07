"""Grouped early stopping and full outer-training refit for both XGBoost models."""

from math import isfinite

import numpy as np
from sklearn.model_selection import GroupShuffleSplit

from ..data.ingest import fingerprint
from ..features.schema import FEATURE_GROUPS, feature_names
from .inputs import binary_training_labels, positive_class_probabilities


MODEL_FEATURE_SETS = {"xgboost_static": "static", "xgboost_optimized": "optimized"}
VERSION = "3.2.0"
IDENTITY_DIAGNOSTICS = ("inner_split_fingerprint", "selected_rounds")
REQUIRED_FEATURES = frozenset(field.name for group in FEATURE_GROUPS.values() for field in group if not field.nullable)


def approved_settings(budget):
    return {
        "estimator": {
            "objective": "binary:logistic", "eval_metric": "logloss", "max_depth": 3,
            "learning_rate": 0.05, "min_child_weight": 5, "subsample": 0.8, "colsample_bytree": 0.8,
            "reg_lambda": 2.0, "reg_alpha": 0.0, "gamma": 0.0,
            "tree_method": "hist", "device": "cpu", "n_jobs": 1,
        },
        "inner_validation_ratio": 0.2,
        "max_rounds": 20 if budget == "smoke" else 500,
        "early_stopping_patience": 4 if budget == "smoke" else 30,
        "fallback_rounds": 10 if budget == "smoke" else 100,
    }


def validate_refit_rounds(rounds, settings):
    if type(rounds) is not int or not 1 <= rounds <= settings["max_rounds"]:
        raise ValueError(f"Refit boosting rounds must be an integer in [1, {settings['max_rounds']}]")


def _classifier():
    from xgboost import XGBClassifier, __version__

    if __version__ != VERSION:
        raise ValueError(f"XGBoost {VERSION} is required, found {__version__}")
    return XGBClassifier


def _label_counts(labels):
    correct = int(labels.sum())
    return {"incorrect": len(labels) - correct, "correct": correct}


def _inner_split(groups, labels, fold_id, seed, ratio):
    if len(groups) != len(labels) or any(type(child) is not str or not child for child in groups):
        raise ValueError("Training child IDs must be aligned nonempty strings")
    children = sorted(set(groups))
    train_children, validation_children = children, []
    if len(children) >= 2:
        splitter = GroupShuffleSplit(n_splits=1, test_size=ratio, random_state=seed)
        train_indices, validation_indices = next(splitter.split(children, groups=children))
        train_children = sorted(children[index] for index in train_indices)
        validation_children = sorted(children[index] for index in validation_indices)

    train_set, validation_set = set(train_children), set(validation_children)
    train_mask = np.array([child in train_set for child in groups], dtype=bool)
    validation_mask = np.array([child in validation_set for child in groups], dtype=bool)
    if (train_set & validation_set or train_set | validation_set != set(children)
            or not np.all(train_mask ^ validation_mask)):
        raise ValueError("Invalid inner child or response coverage")
    diagnostics = {
        "inner_split_fingerprint": fingerprint({
            "fold_id": fold_id, "fold_seed": seed,
            "train_children": train_children, "validation_children": validation_children,
        }),
        "inner_split_integrity": True,
        "inner_train_child_count": len(train_children),
        "inner_validation_child_count": len(validation_children),
        "inner_train_response_count": int(train_mask.sum()),
        "inner_validation_response_count": int(validation_mask.sum()),
        "inner_train_class_counts": _label_counts(labels[train_mask]),
        "inner_validation_class_counts": _label_counts(labels[validation_mask]),
    }
    return train_mask, validation_mask, diagnostics


def _fallback_reason(diagnostics):
    if diagnostics["inner_train_child_count"] < 2 or diagnostics["inner_validation_child_count"] < 1:
        return "insufficient_inner_children"
    if not all(diagnostics["inner_train_class_counts"].values()):
        return "single_class_inner_train"
    if not all(diagnostics["inner_validation_class_counts"].values()):
        return "single_class_inner_validation"
    return None


def _early_stop(classifier, params, settings, values, labels, train, validation):
    max_rounds = settings["max_rounds"]
    exploration = classifier(**params, n_estimators=max_rounds,
                             early_stopping_rounds=settings["early_stopping_patience"])
    exploration.fit(values[train], labels[train], eval_set=[(values[validation], labels[validation])],
                    verbose=False)
    best = getattr(exploration, "best_iteration", None)
    executed = exploration.get_booster().num_boosted_rounds()
    if type(best) is not int or not 0 <= best < executed <= max_rounds:
        raise ValueError("Missing or invalid XGBoost best_iteration or exploration round count")
    score = getattr(exploration, "best_score", None)
    history = exploration.evals_result()["validation_0"]["logloss"]
    if (score is None or not isfinite(score) or not len(history) == executed
            or not all(isfinite(value) for value in history)):
        raise ValueError("Missing or non-finite XGBoost validation log loss")
    return best, score, executed


class XGBoostFoldModel:
    def __init__(self, model_id, *, settings=None, fold_seed=None, estimator=None, ordered_features=None):
        self.model_id = model_id
        feature_set = MODEL_FEATURE_SETS[model_id]
        self.names = list(feature_names(feature_set) if ordered_features is None else ordered_features)
        self.required_columns = [index for index, name in enumerate(self.names) if name in REQUIRED_FEATURES]
        self.settings = settings
        self.fold_seed = fold_seed
        self.estimator = estimator

    def _matrix(self, values):
        matrix = np.asarray(values)
        if matrix.ndim != 2 or matrix.shape[1] != len(self.names):
            raise ValueError(f"Expected {len(self.names)} XGBoost features")
        if (matrix.dtype.kind not in "iuf" or np.isinf(matrix).any()
                or np.isnan(matrix[:, self.required_columns]).any()):
            raise ValueError("Invalid XGBoost feature matrix")
        return matrix

    def _training_data(self, inputs, scope):
        matrix = self._matrix(inputs.values)
        labels = binary_training_labels(inputs.targets, len(matrix))
        distribution = _label_counts(labels)
        if not all(distribution.values()):
            raise ValueError(f"Single-class {scope} training labels: {distribution}")
        return matrix, labels

    def fit(self, inputs):
        matrix, labels = self._training_data(inputs, "outer")
        if type(inputs.fold_id) is not int or inputs.fold_id < 0:
            raise ValueError("XGBoost training requires a valid outer fold ID")
        settings = self.settings
        classifier = _classifier()
        train, validation, diagnostics = _inner_split(
            inputs.groups, labels, inputs.fold_id, self.fold_seed, settings["inner_validation_ratio"],
        )
        reason = _fallback_reason(diagnostics)
        params = {**settings["estimator"], "random_state": self.fold_seed}
        best = score = None
        executed = 0
        rounds = settings["fallback_rounds"]
        if reason is None:
            best, score, executed = _early_stop(classifier, params, settings, matrix, labels, train, validation)
            rounds = best + 1

        return {
            **diagnostics,
            "max_rounds": settings["max_rounds"],
            "early_stopping_patience": settings["early_stopping_patience"],
            "best_iteration": best, "best_validation_logloss": score,
            "exploration_rounds_executed": executed,
            "selected_rounds": rounds,
            "early_stopped": 0 < executed < settings["max_rounds"],
            "fallback_used": reason is not None, "fallback_reason": reason,
            "exploration_fit_skipped": reason is not None,
            **self._fit_fixed_rounds(classifier, params, matrix, labels, inputs, rounds),
        }

    def fit_full_data(self, inputs, *, rounds):
        if inputs.fold_id is not None:
            raise ValueError("Full-data XGBoost refit cannot carry an outer fold ID")
        return self.fit_fixed_rounds(inputs, rounds=rounds)

    def fit_fixed_rounds(self, inputs, *, rounds):
        """Fit a fresh booster, without early stopping, for a nested fold or refit."""
        if inputs.fold_id is not None and (type(inputs.fold_id) is not int or inputs.fold_id < 0):
            raise ValueError("Fixed-round XGBoost fold ID must be a nonnegative integer")
        validate_refit_rounds(rounds, self.settings)
        scope = "full-data" if inputs.fold_id is None else "fixed-round fold"
        matrix, labels = self._training_data(inputs, scope)
        params = {**self.settings["estimator"], "random_state": self.fold_seed}
        return {
            "selected_rounds": rounds,
            **self._fit_fixed_rounds(_classifier(), params, matrix, labels, inputs, rounds),
        }

    def _fit_fixed_rounds(self, classifier, params, matrix, labels, inputs, rounds):
        final = classifier(**params, n_estimators=rounds)
        final.fit(matrix, labels, verbose=False)
        booster = final.get_booster()
        booster.feature_names = self.names
        fold_attribute = None if inputs.fold_id is None else str(inputs.fold_id)
        booster.set_attr(adaptive_ml_model_id=self.model_id, adaptive_ml_fold_id=fold_attribute)
        self.estimator = final
        self._validate_final(inputs.fold_id, rounds)
        return {
            "final_training_child_count": len(set(inputs.groups)),
            "final_training_response_count": len(labels),
            "final_boosted_rounds": booster.num_boosted_rounds(),
            "final_fit_used_eval_set": False, "final_fit_used_early_stopping": False,
        }

    def validate_full_data(self, rounds):
        """Verify a fitted full-data booster using the shared native model contract."""
        self._validate_final(None, rounds)

    def _validate_final(self, fold_id, rounds):
        booster = self.estimator.get_booster()
        fold_attribute = None if fold_id is None else str(fold_id)
        if booster.attr("adaptive_ml_model_id") != self.model_id or booster.attr(
            "adaptive_ml_fold_id"
        ) != fold_attribute:
            raise ValueError("Native XGBoost model or fold ID mismatch")
        if booster.num_features() != len(self.names) or booster.feature_names != self.names:
            raise ValueError("Native XGBoost feature dimension or ordering mismatch")
        if self.estimator.objective != "binary:logistic" or self.estimator.n_classes_ != 2:
            raise ValueError("Native XGBoost model must be a binary logistic classifier")
        if (type(rounds) is not int or rounds < 1 or booster.num_boosted_rounds() != rounds
                or booster.attr("best_iteration") is not None or booster.attr("best_score") is not None):
            raise ValueError("Final XGBoost boosted rounds or early stopping state mismatch")

    def predict(self, values):
        matrix = self._matrix(values)
        if not len(matrix):
            return np.empty(0, dtype=np.float64)
        return positive_class_probabilities(
            self.estimator.classes_, self.estimator.predict_proba(matrix), len(matrix),
        )


def make_model(model_id, configuration, fold_seed, *, ordered_features=None):
    return XGBoostFoldModel(model_id, settings=configuration["model_settings"][model_id], fold_seed=fold_seed,
                            ordered_features=ordered_features)


def save_model(model, path):
    model.estimator.save_model(path)


def load_model(model_id, path, *, ordered_features=None):
    from xgboost.core import XGBoostError

    estimator = _classifier()(n_jobs=1, device="cpu")
    try:
        estimator.load_model(path)
    except XGBoostError as error:
        raise ValueError(f"Could not load native XGBoost JSON for {model_id}") from error
    return XGBoostFoldModel(model_id, estimator=estimator, ordered_features=ordered_features)


def validate_loaded_model(model, manifest):
    diagnostics = manifest["training_diagnostics"]
    rounds = diagnostics["selected_rounds"]
    if diagnostics["final_boosted_rounds"] != rounds:
        raise ValueError("Inconsistent final XGBoost round diagnostics")
    fold_id = manifest["fold_id"]
    if type(fold_id) is not int or fold_id < 0:
        raise ValueError("Native XGBoost fold ID must be a nonnegative integer")
    model._validate_final(fold_id, rounds)
