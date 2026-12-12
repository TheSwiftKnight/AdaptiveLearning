"""Export fitted LR preprocessing and coefficients as browser-readable JSON."""

from math import exp, isfinite

from .reload import load_model_bundle


def export_portable_lr(bundle, *, model_version, bank):
    fitted = load_model_bundle(bundle, expected_model_version=model_version, bank=bank,
                               trusted_local=True)["logistic_regression"]
    pipeline = fitted.pipeline
    estimator = pipeline.named_steps["model"]
    if estimator.classes_.tolist() != [0, 1]:
        raise ValueError("Portable LR requires binary class order [0, 1]")
    return {
        "schema_version": "game-logistic-regression-v1", "model_version": model_version,
        "bank_version": bank["bank_version"], "ordered_feature_names": list(fitted.ordered_features),
        "imputer_statistics": pipeline.named_steps["imputer"].statistics_.tolist(),
        "scaler_mean": pipeline.named_steps["scaler"].mean_.tolist(),
        "scaler_scale": pipeline.named_steps["scaler"].scale_.tolist(),
        "coefficients": estimator.coef_[0].tolist(), "intercept": float(estimator.intercept_[0]),
        "positive_class": 1, "parameters": {"C": estimator.C, "class_weight": estimator.class_weight},
    }


def predict_portable_lr(model, values):
    names = model["ordered_feature_names"]
    fields = ("imputer_statistics", "scaler_mean", "scaler_scale", "coefficients")
    if len(values) != len(names) or any(len(model[key]) != len(names) for key in fields):
        raise ValueError("Portable LR feature dimensions disagree")
    score = model["intercept"]
    if not isfinite(score):
        raise ValueError("Nonfinite portable LR intercept")
    for index, value in enumerate(values):
        value = model["imputer_statistics"][index] if value is None else value
        mean, scale, coef = (model[key][index] for key in ("scaler_mean", "scaler_scale", "coefficients"))
        if any(type(x) not in (int, float) or not isfinite(x) for x in (value, mean, scale, coef)) or scale <= 0:
            raise ValueError("Invalid portable LR numeric input or parameter")
        score += ((value - mean) / scale) * coef
    return 1 / (1 + exp(-score)) if score >= 0 else exp(score) / (1 + exp(score))
