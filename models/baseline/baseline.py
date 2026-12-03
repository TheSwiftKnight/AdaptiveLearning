#!/usr/bin/env python3
"""
Baseline model for the Adaptive Learning (圖形尋寶) project.

Task      : predict P(child answers the item correctly) BEFORE seeing the answer.
Baseline  : XGBoost on STATIC features only (age, item difficulty, skill type,
            number of options, position in session).  No per-child history,
            no response time  ->  the "Optimized" model adds those later.
Split     : by child (GroupShuffleSplit-style, seeded) so no child appears in
            more than one of train / val / test.
Reproduce : python baseline.py --data responses.csv --out outputs
            python baseline.py --synthetic --out outputs   # demo data

Input CSV (one row per response). Column names from either schema are accepted:
    child_id | childId
    age_month | ageMonths
    question_id | questionId
    question_type | skill                  (color / shape / size / hybrid)
    question_difficulty | presetDifficulty (int, 0-5)
    n_options                              (optional; 1/3/9. inferred if missing)
    is_correct | correct                   (bool / 0 / 1)   <-- LABEL
    seq_num | seq                          (order within session)
    session_id | sessionId                 (optional)
    round                                  (optional; only Round 1 is used)
    is_test_data | isTestData              (optional; True rows are dropped)
Columns such as response_time / rtMs / wrongClicks / selected_option are NOT used
as features, because they are only known after the child answers (leakage).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

try:
    from xgboost import XGBClassifier
    HAVE_XGB = True
except ImportError:  # keeps the script testable where xgboost is not installed
    from sklearn.ensemble import HistGradientBoostingClassifier
    HAVE_XGB = False

SEED = 42
SPLIT_FRACS = {"train": 0.70, "val": 0.15, "test": 0.15}

# Accept both naming styles (flat table schema / Firestore schema).
COLUMN_ALIASES = {
    "childId": "child_id",
    "ageMonths": "age_month",
    "questionId": "question_id",
    "skill": "question_type",
    "presetDifficulty": "question_difficulty",
    "correct": "is_correct",
    "seq": "seq_num",
    "sessionId": "session_id",
    "isTestData": "is_test_data",
}

SKILLS = ["color", "shape", "size", "hybrid", "knowledge", "logic"]
LABEL = "is_correct"
NUM_FEATURES = ["age_month", "question_difficulty", "n_options", "seq_num"]
CAT_FEATURES = ["question_type"]


# --------------------------------------------------------------------------- #
# Data loading / cleaning
# --------------------------------------------------------------------------- #
def load_data(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df = df.rename(columns={k: v for k, v in COLUMN_ALIASES.items() if k in df.columns})

    required = ["child_id", "age_month", "question_type", "question_difficulty", LABEL, "seq_num"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        sys.exit(f"Missing required columns: {missing}")

    if "is_test_data" in df.columns:
        df = df[~df["is_test_data"].astype(bool)]
    if "round" in df.columns:  # baseline is trained on Round 1 only
        df = df[df["round"] == 1]

    df[LABEL] = df[LABEL].astype(int)
    df["question_type"] = df["question_type"].astype(str).str.lower()
    bad = set(df["question_type"]) - set(SKILLS)
    if bad:
        sys.exit(f"Unknown question_type values: {bad}; expected {SKILLS}")

    if "n_options" not in df.columns:
        # Level 1-3 -> 3 options, Level 4-6 -> 9 options (see project level table).
        df["n_options"] = np.where(df["question_difficulty"] <= 3, 3, 9)
        print("[warn] n_options not found; inferred from difficulty (<=3 -> 3, else 9).")

    return df.dropna(subset=required).reset_index(drop=True)


def make_synthetic(n_children: int = 30, n_items: int = 30, seed: int = SEED) -> pd.DataFrame:
    """Rasch-style fake data matching the real schema (for pipeline testing only)."""
    rng = np.random.default_rng(seed)
    rows = []
    for c in range(n_children):
        age = int(rng.integers(36, 72))                       # 3-5 years, in months
        theta = (age - 54) / 12 + rng.normal(0, 0.8)           # latent ability
        qs = rng.integers(0, 7, size=n_items)                  # preset difficulty 0..6 levels
        for seq, d in enumerate(qs, start=1):
            qtype = SKILLS[int(rng.integers(0, 4))]
            n_opt = 3 if d <= 3 else 9
            b = d * 0.6 - 1.2 + (0.4 if qtype in ("shape", "hybrid") else 0.0)
            p = 1 / (1 + np.exp(-(theta - b))) * (1 - 1 / n_opt) + 1 / n_opt  # guessing floor
            rows.append(dict(
                child_id=f"C{c:03d}", age_month=age, question_id=f"q{d}_{qtype}_{seq}",
                question_type=qtype, question_difficulty=int(d), n_options=n_opt,
                seq_num=seq % 10 + 1, session_id=f"S{c:03d}_{seq // 10}",
                is_correct=int(rng.random() < p),
            ))
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Child-level fixed split
# --------------------------------------------------------------------------- #
def split_by_child(df: pd.DataFrame, seed: int = SEED) -> dict[str, list[str]]:
    """Deterministic split: sorted unique child ids -> seeded shuffle -> cut.
    Every row of a child goes to the same partition (no child-level leakage)."""
    children = sorted(df["child_id"].unique())
    rng = random.Random(seed)
    rng.shuffle(children)
    n = len(children)
    n_test = max(1, round(n * SPLIT_FRACS["test"]))
    n_val = max(1, round(n * SPLIT_FRACS["val"]))
    return {
        "test": sorted(children[:n_test]),
        "val": sorted(children[n_test:n_test + n_val]),
        "train": sorted(children[n_test + n_val:]),
    }


# --------------------------------------------------------------------------- #
# Features
# --------------------------------------------------------------------------- #
def build_features(df: pd.DataFrame) -> pd.DataFrame:
    X = df[NUM_FEATURES].astype(float).copy()
    for s in SKILLS:  # fixed one-hot columns -> identical across runs/splits
        X[f"type_{s}"] = (df["question_type"] == s).astype(float)
    return X


# --------------------------------------------------------------------------- #
# Model + metrics
# --------------------------------------------------------------------------- #
def make_model():
    if HAVE_XGB:
        return XGBClassifier(
            n_estimators=500, learning_rate=0.05, max_depth=3,
            min_child_weight=5, subsample=0.8, colsample_bytree=0.8,
            reg_lambda=2.0, objective="binary:logistic", eval_metric="logloss",
            early_stopping_rounds=30, tree_method="hist",
            random_state=SEED, n_jobs=1,  # n_jobs=1 -> bit-for-bit reproducible
        )
    print("[warn] xgboost not installed -> using sklearn HistGradientBoostingClassifier "
          "as a stand-in. Run `pip install xgboost` for the real baseline.")
    return HistGradientBoostingClassifier(
        max_depth=3, learning_rate=0.05, max_iter=500, l2_regularization=2.0,
        early_stopping=True, validation_fraction=0.15, n_iter_no_change=30,
        random_state=SEED,
    )


def expected_calibration_error(y, p, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    ece = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            ece += m.mean() * abs(y[m].mean() - p[m].mean())
    return float(ece)


def evaluate(y, p) -> dict:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return {
        "n": int(len(y)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "roc_auc": float(roc_auc_score(y, p)) if len(set(y)) > 1 else None,
        "ece_10bin": expected_calibration_error(np.asarray(y), p),
        "mean_pred": float(p.mean()),
        "mean_true": float(np.mean(y)),
    }


def calibration_table(y, p, bins: int = 10) -> pd.DataFrame:
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    rows = []
    for b in range(bins):
        m = idx == b
        if m.any():
            rows.append(dict(bin=f"{edges[b]:.1f}-{edges[b + 1]:.1f}", n=int(m.sum()),
                             mean_pred=float(p[m].mean()), frac_correct=float(y[m].mean())))
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", help="CSV of responses (see module docstring)")
    ap.add_argument("--synthetic", action="store_true", help="use generated demo data")
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()

    if not args.synthetic and not args.data:
        ap.error("provide --data FILE.csv or --synthetic")

    np.random.seed(args.seed)
    os.makedirs(args.out, exist_ok=True)

    df = make_synthetic(seed=args.seed) if args.synthetic else load_data(args.data)
    print(f"Loaded {len(df)} responses from {df['child_id'].nunique()} children")

    # ---- fixed child-level split (saved so Optimized model can reuse it) ----
    split = split_by_child(df, args.seed)
    with open(os.path.join(args.out, "child_split.json"), "w", encoding="utf-8") as f:
        json.dump(split, f, indent=2, ensure_ascii=False)
    parts = {k: df[df["child_id"].isin(v)] for k, v in split.items()}
    for k, v in parts.items():
        print(f"  {k:5s}: {v['child_id'].nunique():3d} children, {len(v):5d} rows, "
              f"acc={v[LABEL].mean():.3f}")
    assert not (set(split["train"]) & set(split["val"]) | set(split["train"]) & set(split["test"])
                | set(split["val"]) & set(split["test"])), "child leakage across splits!"

    Xtr, ytr = build_features(parts["train"]), parts["train"][LABEL].values
    Xva, yva = build_features(parts["val"]), parts["val"][LABEL].values
    Xte, yte = build_features(parts["test"]), parts["test"][LABEL].values

    # ---- train ----
    model = make_model()
    if HAVE_XGB:
        model.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)
        print(f"XGBoost best iteration: {model.best_iteration}")
    else:
        model.fit(Xtr, ytr)

    # ---- evaluate (+ trivial reference: always predict train accuracy) ----
    prior = np.full(len(yte), ytr.mean())
    results = {
        "model": "xgboost" if HAVE_XGB else "sklearn_hgb_standin",
        "features": list(Xtr.columns),
        "val": evaluate(yva, model.predict_proba(Xva)[:, 1]),
        "test": evaluate(yte, model.predict_proba(Xte)[:, 1]),
        "test_constant_prior_reference": evaluate(yte, prior),
    }
    print(json.dumps(results, indent=2, ensure_ascii=False))

    # ---- save artifacts ----
    with open(os.path.join(args.out, "baseline_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    calibration_table(yte, model.predict_proba(Xte)[:, 1]).to_csv(
        os.path.join(args.out, "baseline_calibration_test.csv"), index=False)
    pd.DataFrame({
        "child_id": parts["test"]["child_id"].values, "y_true": yte,
        "p_baseline": model.predict_proba(Xte)[:, 1],
    }).to_csv(os.path.join(args.out, "baseline_test_predictions.csv"), index=False)
    if HAVE_XGB:
        model.save_model(os.path.join(args.out, "baseline_xgb.json"))
    else:
        import joblib
        joblib.dump(model, os.path.join(args.out, "baseline_standin.joblib"))
    print(f"Saved outputs to {args.out}/")


if __name__ == "__main__":
    main()