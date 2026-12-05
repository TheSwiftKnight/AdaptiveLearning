"""Paired point estimates and the shared XGBoost training diagnostics."""

from math import isfinite

from ..data.ingest import canonical
from ..models.inputs import targets
from ..models.xgboost_models import _fallback_reason, _inner_split
from .metrics import METRIC_DIRECTIONS


BASELINE = "per_level_mean"
IRT = "per_level_irt"
STATIC = "xgboost_static"
OPTIMIZED = "xgboost_optimized"
PAIRS = (
    (OPTIMIZED, STATIC),
    ("logistic_regression", BASELINE), (IRT, BASELINE), ("random_forest", BASELINE),
    (STATIC, BASELINE), (OPTIMIZED, BASELINE),
    (IRT, "logistic_regression"), (IRT, "random_forest"), (IRT, STATIC), (IRT, OPTIMIZED),
)


def compare(model_ids, scores):
    rows, unrequested = [], []
    for left, right in PAIRS:
        absent = sorted({left, right} - set(model_ids))
        if absent:
            unrequested.append({"left_model_id": left, "right_model_id": right, "models_not_requested": absent})
            continue
        for scope, by_model in scores.items():
            for metric, (direction, ideal) in METRIC_DIRECTIONS.items():
                left_value, right_value = by_model[left][metric], by_model[right][metric]
                delta = None
                reasons = []
                if left_value.reason:
                    reasons.append(f"left:{left_value.reason}")
                if right_value.reason:
                    reasons.append(f"right:{right_value.reason}")
                if not reasons:
                    delta = left_value.value - right_value.value
                rows.append({
                    **scope.document(), "left_model_id": left, "right_model_id": right, "metric": metric,
                    "left_value": left_value.value, "right_value": right_value.value, "delta": delta,
                    "direction": direction, "ideal_value": ideal, "reason": ",".join(reasons) or None,
                    "left_reason": left_value.reason, "right_reason": right_value.reason,
                })
    return rows, unrequested


def _check_xgboost_report(item, expected_split, settings):
    diagnostics = item["training_diagnostics"]
    reason = _fallback_reason(expected_split)
    selected = diagnostics.get("selected_rounds")
    best = diagnostics.get("best_iteration")
    executed = diagnostics.get("exploration_rounds_executed")
    validation_loss = diagnostics.get("best_validation_logloss")
    cap = settings["max_rounds"]
    if reason is None:
        valid_rounds = (type(best) is int and type(executed) is int and 0 <= best < executed <= cap
                        and selected == best + 1 and type(validation_loss) in (int, float)
                        and isfinite(validation_loss) and validation_loss >= 0)
    else:
        valid_rounds = best is None and executed == 0 and validation_loss is None and selected == settings["fallback_rounds"]
    expected = {
        **expected_split,
        "max_rounds": cap, "early_stopping_patience": settings["early_stopping_patience"],
        "fallback_used": reason is not None, "fallback_reason": reason, "exploration_fit_skipped": reason is not None,
        "early_stopped": type(executed) is int and 0 < executed < cap,
        "final_boosted_rounds": selected, "final_fit_used_eval_set": False, "final_fit_used_early_stopping": False,
        "final_training_child_count": item["train_child_count"],
        "final_training_response_count": item["train_response_count"],
    }
    if (not valid_rounds or type(selected) is not int or type(executed) is not int
            or canonical({key: diagnostics.get(key) for key in expected}) != canonical(expected)
            or not expected.keys() <= diagnostics.keys()):
        raise ValueError(f"XGBoost fold {item['fold_id']}: training diagnostics disagree with the T6 split or round policy")
    return {
        "best_iteration": best, "selected_rounds": selected, "best_validation_logloss": validation_loss,
        "exploration_rounds_executed": executed, "early_stopped": diagnostics["early_stopped"],
        "fallback_used": diagnostics["fallback_used"], "fallback_reason": reason,
    }


def xgboost_diagnostics(inputs):
    config = inputs.training_config.document()
    settings = config["model_settings"]
    models = tuple(model for model in (STATIC, OPTIMIZED) if model in config["models"])
    if not models:
        return None
    if len(models) == 2 and canonical(settings[STATIC]) != canonical(settings[OPTIMIZED]):
        raise ValueError("XGBoost training policies disagree")
    policy = settings[models[0]]
    folds = []
    for fold_id in range(inputs.training_report["run"]["actual_fold_count"]):
        partition = inputs.split.get_fold(fold_id)
        records = partition.train_records
        seed = inputs.training_config.fold_seed(fold_id)
        _, _, expected_split = _inner_split(tuple(row["child_id"] for row in records), targets(records),
                                            fold_id, seed, policy["inner_validation_ratio"])
        by_model = {model: _check_xgboost_report(inputs.training_report["folds"][model][fold_id], expected_split, policy)
                    for model in models}
        folds.append({"fold_id": fold_id, "seed": seed, **expected_split, "models": by_model})
    return {
        "training_budget": config["budget"], "seed_policy": config["seed_policy"],
        "inner_validation_ratio": policy["inner_validation_ratio"], "max_rounds": policy["max_rounds"],
        "early_stopping_patience": policy["early_stopping_patience"], "fallback_rounds": policy["fallback_rounds"],
        "comparison_requested": {STATIC, OPTIMIZED} <= set(inputs.models),
        "shared_policy_verified": len(models) == 2, "folds": folds,
        "interpretation": "Predictive contrast between the fixed training pipelines with and without historical features.",
        "limitations": ["Boosting rounds are selected independently under the shared protocol.",
                        "The paired contrast is observational and does not isolate a causal feature effect."],
    }
