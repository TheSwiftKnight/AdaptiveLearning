#!/usr/bin/env python3
import argparse
import json
import math
import sys

# 全部是「先驗假設」，請依幼教專業調整（可用 --params 的 JSON 覆寫）
DEFAULT_PARAMS = {
    "age_center_month": 54,      # 4.5 歲視為能力 0
    "age_scale_month": 12,       # 每差 12 個月，能力差 1 單位
    "difficulty_center": 2.5,    # 中間難度
    "difficulty_step": 0.7,      # 每升一級難度，門檻上升
    "skill_offset": {"color": -0.4, "size": 0.0, "shape": 0.3, "hybrid": 0.6},  # 越大越難
    "base_shift": 0.8,           # 整體校正（越大越容易）
    "fatigue_per_item": 0.03,    # 每多一題的疲勞
    "slip": 0.03,                # 會做也可能手滑，P 上限 = 1 - slip
}

SKILLS = ("color", "shape", "size", "hybrid", "knowledge", "logic")
# Current bank only. Historical records must supply their recorded n_options.
LEVEL_TO_N_OPTIONS = {0: 1, 1: 9, 2: 9, 3: 9, 4: 9, 5: 9}


# --------------------------------------------------------------------------- #
# 核心公式
# --------------------------------------------------------------------------- #
def infer_n_options(difficulty):
    lvl = int(round(difficulty))
    if lvl not in LEVEL_TO_N_OPTIONS:
        raise ValueError(f"難度 {difficulty} 不在題庫 Level 0~5，請明確提供 n_options")
    return LEVEL_TO_N_OPTIONS[lvl]


def predict_proba(age_month, difficulty, skill, n_options=None, seq=1, params=None):
    p = {**DEFAULT_PARAMS, **(params or {})}
    skill = str(skill).lower()
    if skill not in SKILLS:
        raise ValueError(f"unknown question_type '{skill}'，應為 {SKILLS}")
    n_options = int(n_options) if n_options else infer_n_options(difficulty)
    if n_options < 1:
        raise ValueError("n_options 必須 >= 1")
    g = 1.0 / n_options

    theta = (age_month - p["age_center_month"]) / p["age_scale_month"]
    b = (difficulty - p["difficulty_center"]) * p["difficulty_step"] + p["skill_offset"].get(skill, 0.0)
    z = theta - b + p["base_shift"] - p["fatigue_per_item"] * (seq - 1)

    p_know = min(1.0 / (1.0 + math.exp(-z)), 1.0 - p["slip"])   
    return g + (1.0 - g) * p_know                                


# --------------------------------------------------------------------------- #
# 對外介面：小孩資訊 + 題目（單題/題目集） -> 每題是否答對
# --------------------------------------------------------------------------- #
def _require(d, key, where=""):
    if d.get(key) is None:
        raise ValueError(f"缺少欄位 {where}{key}")
    return d[key]


def predict_questions(child, questions, params=None, threshold=0.5, include_proba=True):
    if isinstance(questions, dict):
        questions = [questions]
    age = float(_require(child, "age_month", "child."))
    child_seq = int(child.get("seq_num") or 1)

    out = []
    for i, q in enumerate(questions):
        try:
            qid = _require(q, "question_id")
            p = predict_proba(
                age_month=age,
                difficulty=float(_require(q, "question_difficulty")),
                skill=_require(q, "question_type"),
                n_options=q.get("n_options"),
                seq=int(q.get("seq_num") or child_seq),
                params=params,
            )
        except ValueError as e:
            raise ValueError(f"questions[{i}]: {e}") from None
        item = {"question_id": qid, "predicted_correct": bool(p >= threshold)}
        if include_proba:
            item["p_correct"] = round(p, 4)
        out.append(item)
    return out


# --------------------------------------------------------------------------- #
# 選用：用真實作答資料檢驗這組參數準不準（需要 pandas / scikit-learn）
# --------------------------------------------------------------------------- #
def evaluate_csv(path, split_file=None, params=None):
    import numpy as np
    import pandas as pd
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

    df = pd.read_csv(path)
    if "is_test_data" in df:
        df = df[~df["is_test_data"].astype(bool)]
    if "round" in df:
        df = df[df["round"] == 1]
    if split_file:
        df = df[df["child_id"].isin(json.load(open(split_file))["test"])]

    p = np.array([
        predict_proba(r.age_month, r.question_difficulty, r.question_type,
                      getattr(r, "n_options", None) if not pd.isna(getattr(r, "n_options", np.nan)) else None,
                      r.seq_num, params)
        for r in df.itertuples()
    ])
    y = df["is_correct"].astype(int).values
    pc = np.clip(p, 1e-6, 1 - 1e-6)
    return {
        "n": int(len(y)),
        "accuracy_at_0.5": float(((p >= 0.5) == y).mean()),
        "log_loss": float(log_loss(y, pc, labels=[0, 1])),
        "brier": float(brier_score_loss(y, pc)),
        "roc_auc": float(roc_auc_score(y, pc)) if len(set(y)) > 1 else None,
        "mean_pred": float(p.mean()), "mean_true": float(y.mean()),
    }


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Rule-based baseline：預測小孩對每題是否答對")
    ap.add_argument("--input", help="輸入 JSON 檔路徑；'-' 代表 stdin")
    ap.add_argument("--output", help="輸出 JSON 檔路徑（預設印到 stdout）")
    ap.add_argument("--threshold", type=float, default=0.5, help="P(答對) >= 此值 視為會答對")
    ap.add_argument("--params", help="JSON 檔，覆寫 DEFAULT_PARAMS")
    ap.add_argument("--no-proba", action="store_true", help="輸出時不包含 p_correct")
    ap.add_argument("--eval", metavar="CSV", help="用作答資料 CSV 檢驗參數（選用）")
    ap.add_argument("--split_file", help="搭配 --eval，只評估 child_split.json 中的 test 幼兒")
    args = ap.parse_args()

    params = json.load(open(args.params, encoding="utf-8")) if args.params else None

    if args.eval:
        print(json.dumps(evaluate_csv(args.eval, args.split_file, params), indent=2))
        return
    if not args.input:
        ap.error("請提供 --input（或用 --eval）")

    raw = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
    try:
        data = json.loads(raw)
        result = predict_questions(data["child"], data["questions"], params,
                                   args.threshold, not args.no_proba)
    except (KeyError, ValueError, json.JSONDecodeError) as e:
        sys.exit(f"輸入錯誤：{e}")

    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        open(args.output, "w", encoding="utf-8").write(text)
    else:
        print(text)


if __name__ == "__main__":
    main()
