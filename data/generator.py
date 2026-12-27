# %% [markdown]
# # 由真實回合資料生成合成回合（單一檔案版）
#
# 用法：
#   pip install "sdv==2.2.0" pandas numpy scikit-learn
#   python generate_synthetic_round1.py round1_data.json
#
# 輸入是 RTDB 匯出檔 {"children": ..., "sessions": ...}。依序執行：
#   1. 讀取匯出檔，移除 responses 的 null，排除 uploaded_at 早於 ended_at 的回合
#   2. 切分 train／validation／test，只用 train 擬合 Gaussian Copula
#   3. 生成 SYNTHETIC_NUMBER 筆合成回合
#   4. 把時間平移到 TIME_RANGE_START_MS ~ TIME_RANGE_END_MS
#   5. 把 child_id 換成 6 碼大寫英數，並避開真實 ID
#   6. 比較加入合成資料前後的效用，輸出 children／sessions 格式與各份報告
#
# 分組只依版本／condition／round，題目在各題序位置生成。
# 時間戳記單位是毫秒；response_time 預設為秒。
# 這是受限制的統計合成，不等於已驗證的幼兒學習動態模型。
# USE_DEMO=True 時改用全虛構的 79 回合測試流程，不讀取真實資料。

# %%
import copy
import hashlib
import json
import math
import random
import string
import sys
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import sdv
from sdv.metadata import Metadata
from sdv.single_table import GaussianCopulaSynthesizer
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

SEED = 42
USE_DEMO = False
DATA_PATH = Path("round1_data.json")  # 也可在命令列指定：python 本檔案 路徑.json
if len(sys.argv) > 1 and sys.argv[1].endswith(".json"):
    DATA_PATH = Path(sys.argv[1])
SYNTHETIC_NUMBER = 101  # 要生成的回合數。
TIME_RANGE_START_MS = 1_796_380_000_000  # 所有合成時間戳記的下限與上限。
TIME_RANGE_END_MS = 1_796_700_000_000
CHILD_ID_SEED = 2026
EXPECTED_TRIALS = 10
RESPONSE_TIME_UNIT = "seconds"  # milliseconds 代表讀入後先除以 1000；輸出仍為秒。
RESPONSE_TIME_DECIMALS = 3
MIN_SESSIONS_PER_PROFILE = 5  # 只是防止極小組別擬合的工程設定，不是可靠性的樣本門檻。
RUN_FINAL_TEST = False
SYNTHETIC_START_AT_MS = 1_800_000_000_000  # 生成時的暫時原點，之後會平移到指定範圍。
OUTPUT_RESPONSES_AS = "list"  # 也可設為 indexed_dict，輸出 {"0": {...}, ...}。
TIMING_TOLERANCE_MS = 2  # 僅容許毫秒捨入誤差，不容許任意重疊。

SESSION_FIELDS = ["age_month", "app_version", "bank_version", "child_id", "condition",
                  "device", "ended_at", "responses", "round", "started_at", "uploaded_at"]
RESPONSE_FIELDS = ["audio_replays", "is_correct", "n_options", "presented_at",
                   "question_difficulty", "question_id", "question_type", "response_time",
                   "selected_option", "selected_option_id", "seq_num"]
ITEM_FIELDS = ["question_id", "question_type", "question_difficulty", "n_options"]
PROFILE_FIELDS = ["app_version", "bank_version", "condition", "round"]
rng = np.random.default_rng(SEED)
np.random.seed(SEED)
print("SDV", sdv.__version__, "—", "DEMO（虛構資料）" if USE_DEMO else "實際資料模式")

# %% [markdown]
# ## 讀取、單位與一致性檢查
#
# 輸入為 RTDB 匯出格式：children 與 sessions 兩部分，responses 第 0 格為 null。
# 只移除 null 並排除時間順序有誤的回合，不修改任何數值。
#
# selected_option 依範例採 **0 起算**。不假設 selected_option_id 必然等於 A/B/C。
# 同題的 (selected_option, selected_option_id, is_correct) 結合成一個類別生成，
# 只輸出訓練資料看過的組合；若選項排列改變但沒有記錄排列，無法額外驗證答案鍵。
# 資料不符合時間或答案範圍時會明確報錯，不默默重寫真實資料。

# %%
def integer(value, field, minimum=0):
    if isinstance(value, (bool, np.bool_)):
        raise ValueError(f"{field} 不可用 bool 取代整數")
    number = float(value)
    if not math.isfinite(number) or not number.is_integer() or number < minimum:
        raise ValueError(f"{field} 必須是 >= {minimum} 的整數，收到 {value!r}")
    return int(number)


def boolean(value):
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, float, np.integer, np.floating)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in {"true", "false", "0", "1"}:
        return value.strip().lower() in {"true", "1"}
    raise ValueError(f"is_correct 必須是 bool 或 0/1，收到 {value!r}")


def text_value(value, field):
    if value is None or (isinstance(value, float) and math.isnan(value)) or not str(value).strip():
        raise ValueError(f"{field} 不可缺失")
    return str(value)


def answer_end_ms(response):
    return response["presented_at"] + int(math.ceil(response["response_time"] * 1000 - 1e-9))


def normalize_session(record, record_id, expected_trials=EXPECTED_TRIALS, time_unit="seconds"):
    missing = set(SESSION_FIELDS) - set(record)
    if missing:
        raise ValueError(f"session 缺少欄位：{sorted(missing)}")
    s = {key: copy.deepcopy(record[key]) for key in SESSION_FIELDS}
    s["age_month"] = integer(s["age_month"], "age_month", 1)
    s["round"] = integer(s["round"], "round", 1)
    for key in ["app_version", "bank_version", "child_id", "condition", "device"]:
        s[key] = text_value(s[key], key)
    for key in ["started_at", "ended_at", "uploaded_at"]:
        s[key] = integer(s[key], key, 100_000_000_000)
    responses = s["responses"]
    if isinstance(responses, str):
        responses = json.loads(responses)
    if isinstance(responses, dict):
        responses = list(responses.values())
    if not isinstance(responses, list) or not responses:
        raise ValueError("responses 必須是非空 list 或 object")
    normalized = []
    for response in responses:
        if not isinstance(response, dict) or set(RESPONSE_FIELDS) - set(response):
            raise ValueError("response 欄位不完整，請確認有附圖中的 11 個欄位")
        r = {key: copy.deepcopy(response[key]) for key in RESPONSE_FIELDS}
        for key in ["audio_replays", "selected_option"]:
            r[key] = integer(r[key], key)
        for key in ["seq_num", "n_options"]:
            r[key] = integer(r[key], key, 1)
        r["presented_at"] = integer(r["presented_at"], "presented_at", 100_000_000_000)
        r["is_correct"] = boolean(r["is_correct"])
        for key in ["question_id", "question_type", "selected_option_id"]:
            r[key] = text_value(r[key], key)
        difficulty = float(r["question_difficulty"])
        if not math.isfinite(difficulty) or difficulty < 0:
            raise ValueError("question_difficulty 必須是非負有限數值")
        r["question_difficulty"] = int(difficulty) if difficulty.is_integer() else difficulty
        rt = float(r["response_time"])
        if time_unit == "milliseconds":
            rt /= 1000
        elif time_unit != "seconds":
            raise ValueError("RESPONSE_TIME_UNIT 只能是 seconds 或 milliseconds")
        if not math.isfinite(rt) or rt <= 0:
            raise ValueError("response_time 必須是正數；未答／超時請先另外定義")
        r["response_time"] = rt
        if r["selected_option"] >= r["n_options"]:
            raise ValueError("selected_option 必須小於 n_options（0 起算）")
        normalized.append(r)
    normalized.sort(key=lambda r: r["seq_num"])
    if expected_trials is not None and len(normalized) != expected_trials:
        raise ValueError(f"預期 {expected_trials} 題，實際 {len(normalized)} 題；片段不能當完整回合訓練")
    if [r["seq_num"] for r in normalized] != list(range(1, len(normalized) + 1)):
        raise ValueError("seq_num 必須連續為 1..題數，不可重複")
    if len({r["question_id"] for r in normalized}) != len(normalized):
        raise ValueError("本版每回合 question_id 須唯一；同題重複時需先定義題目實例 ID")
    if s["started_at"] > normalized[0]["presented_at"]:
        raise ValueError("started_at 不可晚於第一題 presented_at")
    for first, second in zip(normalized, normalized[1:]):
        if second["presented_at"] + TIMING_TOLERANCE_MS < answer_end_ms(first):
            raise ValueError("相鄰題時間重疊：請確認 response_time 的單位與開始計時定義")
    if s["ended_at"] + TIMING_TOLERANCE_MS < answer_end_ms(normalized[-1]):
        raise ValueError("ended_at 早於最後一題作答結束，請確認時間單位")
    if s["uploaded_at"] < s["ended_at"]:
        raise ValueError("uploaded_at 不可早於 ended_at")
    s["responses"] = normalized
    s["_session_id"] = text_value(record_id, "session ID")
    return s


def normalize_records(payload, expected_trials=EXPECTED_TRIALS, time_unit="seconds"):
    if isinstance(payload, dict) and "responses" not in payload:
        for wrapper in ["sessions", "data"]:
            if wrapper in payload and len(payload) == 1:
                payload = payload[wrapper]
                break
    if isinstance(payload, dict) and "responses" in payload:
        entries = [(payload.get("session_id", "input_0000"), payload)]
    elif isinstance(payload, dict):
        entries = list(payload.items())
    elif isinstance(payload, list):
        entries = [(value.get("session_id", f"input_{i:04d}"), value) for i, value in enumerate(payload)]
    else:
        raise ValueError("輸入必須是 session、session list 或 ID -> session object")
    if not entries:
        raise ValueError("資料不可為空")
    results = []
    for record_id, record in entries:
        try:
            results.append(normalize_session(record, record_id, expected_trials, time_unit))
        except (ValueError, TypeError, KeyError) as error:
            raise ValueError(f"紀錄 {record_id}: {error}") from error
    return results


def read_rtdb_export(path):
    root = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(root, dict) or not {"children", "sessions"} <= set(root):
        raise ValueError("輸入檔必須是含 children 與 sessions 的 RTDB 匯出格式")
    kept, excluded = {}, []
    for session_id, session in root["sessions"].items():
        if session["uploaded_at"] < session["ended_at"]:
            excluded.append(session_id)
            continue
        responses = session["responses"]
        responses = responses if isinstance(responses, list) else list(responses.values())
        kept[session_id] = dict(session, responses=[r for r in responses if r is not None])
    print("讀入回合", len(root["sessions"]), "，排除 uploaded_at 早於 ended_at 的回合", len(excluded), excluded)
    return root, normalize_records(kept, time_unit=RESPONSE_TIME_UNIT)


# %% [markdown]
# ## 全虛構示範與資料切分
#
# 示範使用 DEMO 題庫與 DEMO_CHILD 身分，保留實際 schema。
# 真實資料只在 USE_DEMO=False 時讀入。所有同 child_id 的回合會一起切分，
# 約 60%／20%／20% 幼兒分配至 train／validation／test。
# 生成器、選項組合、題目配置與切題等待時間全部只能來自 train。

# %%
def make_demo_sessions(seed=SEED):
    random = np.random.default_rng(seed)
    ages = random.integers(36, 73, 50)
    abilities = random.normal(size=50) + (ages - 54) / 18
    children = list(range(50)) + random.integers(0, 50, 29).tolist()
    payload = {}
    for index, child in enumerate(children):
        start = 1_790_000_000_000 + index * 600_000
        cursor = start + 3
        responses = []
        # Shuffle on some sessions to exercise item alignment and reconstruction.
        order = random.permutation(10) if index % 4 == 0 else np.arange(10)
        for seq, item in enumerate(order, 1):
            item = int(item)
            probability = 1 / (1 + np.exp(-(abilities[child] + 0.7 - item * 0.10)))
            correct = bool(random.random() < probability)
            selected = item % 3 if correct else int(random.choice([x for x in range(3) if x != item % 3]))
            rt = round(float(random.lognormal(1.4 + item * 0.04 - abilities[child] * 0.10, 0.3)), 3)
            r = {"audio_replays": int(random.choice([0, 1, 2], p=[0.8, 0.15, 0.05])),
                 "is_correct": correct, "n_options": 3, "presented_at": cursor,
                 "question_difficulty": 1 + item // 4, "question_id": f"DEMO_Q{item + 1:02d}",
                 "question_type": ["color", "shape", "animal"][item % 3],
                 "response_time": rt, "selected_option": selected,
                 "selected_option_id": ["A", "B", "C"][selected], "seq_num": seq}
            responses.append(r)
            cursor = answer_end_ms(r) + int(random.integers(200, 1600))
        ended = cursor + 200
        payload[f"DEMO_SESSION_{index:04d}"] = {
            "age_month": int(ages[child]), "app_version": "0.1.0", "bank_version": "DEMO_BANK",
            "child_id": f"DEMO_CHILD_{child:03d}", "condition": "R1", "device": "Mozilla/5.0",
            "ended_at": ended, "responses": responses, "round": 1,
            "started_at": start, "uploaded_at": ended + int(random.integers(50, 400)),
        }
    return normalize_records(payload)


if USE_DEMO:
    sessions = make_demo_sessions()
    real_root = {"children": {s["child_id"]: {"created_at": s["uploaded_at"] - 200} for s in sessions},
                 "sessions": {s["_session_id"]: s for s in sessions}}
else:
    real_root, sessions = read_rtdb_export(DATA_PATH)
groups = pd.DataFrame({"child_id": [s["child_id"] for s in sessions]})
if groups.child_id.nunique() < 5:
    raise ValueError("此三組切分示範至少需要 5 位幼兒；單筆範例只能檢查格式，不能訓練生成器。")
outer = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED)
development_indices, test_indices = next(outer.split(groups, groups=groups.child_id))
development = groups.iloc[development_indices].reset_index(drop=True)
inner = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=SEED + 1)
train_local, validation_local = next(inner.split(development, groups=development.child_id))
train_indices = development_indices[train_local]
validation_indices = development_indices[validation_local]
train_sessions = [sessions[i] for i in train_indices]
validation_sessions = [sessions[i] for i in validation_indices]
test_sessions = [sessions[i] for i in test_indices]
sets = [{s["child_id"] for s in split} for split in [train_sessions, validation_sessions, test_sessions]]
assert not (sets[0] & sets[1] or sets[0] & sets[2] or sets[1] & sets[2])
for name, split in [("train", train_sessions), ("validation", validation_sessions), ("test", test_sessions)]:
    print(name, "幼兒", len({s["child_id"] for s in split}), "回合", len(split), "作答", sum(len(s["responses"]) for s in split))
run_folder = Path("synthetic") / (("DEMO_" if USE_DEMO else "REAL_") + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f"))
run_folder.mkdir(parents=True, exist_ok=False)

# %% [markdown]
# ## 以回合為單位擬合 Gaussian Copula
#
# 內部一列包含 age_month、device，以及每題的 log(response_time)、audio_replays、
# 答案組合類別。題目對齊後一起生成，可保留部分跨題的統計關係。
# app_version／bank_version／condition／round 與題目屬性由同組配置保留，
# 不把版本號當小數，不任意改題目 ID、難度或選項數。
#
# 同組訓練回合不足 MIN_SESSIONS_PER_PROFILE 時會明列並略過合成，
# 但這些真實回合仍保留在下游訓練集。此設定不是模型可靠性的保證。
# 即使共有 79 回合，每組資料也可能很少；需看真實 validation 的效用。

# %%
def profile_key(session):
    # 修改：適性出題使題組各不相同，改為只依版本／condition／round 分組，題目改在各題序位置生成。
    return json.dumps({"session": {field: session[field] for field in PROFILE_FIELDS}}, sort_keys=True, ensure_ascii=False)


def wide_row(session, item_ids):
    row = {"age_month": session["age_month"], "device": session["device"]}
    for slot, r in enumerate(sorted(session["responses"], key=lambda x: x["seq_num"])):
        row[f"q{slot:02d}_log_rt"] = float(np.log(r["response_time"]))
        row[f"q{slot:02d}_replays"] = str(r["audio_replays"])
        row[f"q{slot:02d}_answer"] = json.dumps([r["question_id"], r["selected_option"], r["selected_option_id"], r["is_correct"]], ensure_ascii=False)
    return row


def fit_generators(training, output_folder):
    grouped = defaultdict(list)
    for s in training:
        grouped[profile_key(s)].append(s)
    fitted, summaries = [], []
    for key, records in sorted(grouped.items()):
        group_id = hashlib.sha256(key.encode()).hexdigest()[:16]
        status = "fit" if len(records) >= MIN_SESSIONS_PER_PROFILE else "skipped_too_few_sessions"
        summary = {"profile_id": group_id, "train_sessions": len(records), "train_children": len({s["child_id"] for s in records}), "status": status}
        summaries.append(summary)
        if status != "fit":
            continue
        ids = list(range(EXPECTED_TRIALS))
        item_attrs = {}
        for rec in records:
            for r in rec["responses"]:
                attrs = {field: r[field] for field in ITEM_FIELDS}
                if item_attrs.setdefault(r["question_id"], attrs) != attrs:
                    raise ValueError(f"題目 {r['question_id']} 的屬性在不同回合不一致")
        table = pd.DataFrame([wide_row(s, ids) for s in records])
        metadata = Metadata.detect_from_dataframes(data={"sessions": table}, infer_keys=None)
        for column in table.columns:
            categorical = column == "device" or column.endswith(("_answer", "_replays"))
            metadata.update_column(table_name="sessions", column_name=column, sdtype="categorical" if categorical else "numerical")
        metadata.validate_data(data={"sessions": table})
        metadata.save_to_json(filepath=str(output_folder / f"metadata_{group_id}.json"))
        model = GaussianCopulaSynthesizer(metadata, enforce_min_max_values=True,
                                          enforce_rounding=True, default_distribution="norm")
        model.fit({"sessions": table})
        summary["modeled_columns"] = len(table.columns)
        fitted.append({"id": group_id, "records": records, "item_ids": ids, "table": table, "model": model, "item_attrs": item_attrs})
    report = pd.DataFrame(summaries)
    print(report.to_string(index=False))
    if not fitted:
        raise ValueError("所有題目配置的訓練回合都太少，未生成資料。請查看分組報告並補充資料／重新設計分組。")
    return fitted, report


fitted_generators, profile_report = fit_generators(train_sessions, run_folder)

# %% [markdown]
# ## 還原 10 題 JSON 與時間戳記
#
# starts/ends/presented/uploaded 不能各自獨立抽樣。下面從訓練回合抽取題序與
# 等待時間，再依生成的 response_time 計算新的 presented_at／ended_at／uploaded_at。
# 此處沒有學習真實日曆時間分布，SYNTHETIC_START_AT_MS 是人工設定的時間原點。
# 每個合成回合使用新的 child_id（先用 SYN_ 暫名，下一段換成 6 碼）；沒有聲稱產生同一虛擬幼兒的跨回合軌跡。
# 來源標記放在獨立 provenance.csv，JSON 本身保留原本 11 個 session 欄位。

# %%
def timing_skeleton(session):
    responses = session["responses"]
    return {
        "initial": responses[0]["presented_at"] - session["started_at"],
        "between": [max(0, b["presented_at"] - answer_end_ms(a)) for a, b in zip(responses, responses[1:])],
        "ending": max(0, session["ended_at"] - answer_end_ms(responses[-1])),
        "upload": session["uploaded_at"] - session["ended_at"],
    }


def generate_sessions(fitted, number, random):
    weights = np.array([len(group["records"]) for group in fitted], dtype=float)
    allocation = random.multinomial(number, weights / weights.sum())
    output, provenance = {}, []
    next_start = int(SYNTHETIC_START_AT_MS)
    for group, count in zip(fitted, allocation):
        if count == 0:
            continue
        def plausible(row):
            ids = [json.loads(row[f"q{k:02d}_answer"])[0] for k in range(EXPECTED_TRIALS)]
            levels = [group["item_attrs"][q]["question_difficulty"] for q in ids]
            return len(set(ids)) == len(ids) and all(0 <= b - a <= 1 for a, b in zip(levels, levels[1:]))
        kept, tries = [], 0
        while len(kept) < count:
            tries += 1
            if tries > 500:
                raise RuntimeError("拒絕抽樣超過上限，無法取得足夠合理回合")
            batch = group["model"].sample(num_rows=int(count) * 4)["sessions"]
            kept.extend(row for _, row in batch.iterrows() if plausible(row))
        sampled = pd.DataFrame(kept[:int(count)])
        group["accept_tries"] = tries
        allowed_answers = {slot: set(group["table"][f"q{slot:02d}_answer"]) for slot in range(EXPECTED_TRIALS)}
        for _, row in sampled.iterrows():
            template = group["records"][int(random.integers(len(group["records"])))]
            timing = timing_skeleton(template)
            session_id = uuid.uuid4().hex
            child_id = ("SYN_DEMO_" if USE_DEMO else "SYN_") + uuid.uuid4().hex[:16]
            body = {field: template[field] for field in PROFILE_FIELDS}
            body.update(age_month=integer(row["age_month"], "synthetic age_month", 1),
                        child_id=child_id, device=str(row["device"]), started_at=next_start)
            cursor = next_start + timing["initial"]
            responses = []
            for index in range(EXPECTED_TRIALS):
                slot = index
                answer_key = row[f"q{slot:02d}_answer"]
                if answer_key not in allowed_answers[slot]:
                    raise RuntimeError("生成了未觀察過的答案組合")
                question_id, selected, option_id, correct = json.loads(answer_key)
                rt = max(10 ** -RESPONSE_TIME_DECIMALS, round(float(np.exp(row[f"q{slot:02d}_log_rt"])), RESPONSE_TIME_DECIMALS))
                r = dict(group["item_attrs"][question_id], question_id=question_id)
                r.update(audio_replays=integer(row[f"q{slot:02d}_replays"], "audio_replays"),
                         is_correct=boolean(correct), presented_at=int(cursor), response_time=rt,
                         selected_option=int(selected), selected_option_id=str(option_id), seq_num=index + 1)
                r = {field: r[field] for field in RESPONSE_FIELDS}
                responses.append(r)
                cursor = answer_end_ms(r)
                if index < EXPECTED_TRIALS - 1:
                    cursor += timing["between"][index]
            body["responses"] = responses
            body["ended_at"] = int(cursor + timing["ending"])
            body["uploaded_at"] = body["ended_at"] + timing["upload"]
            body = {field: body[field] for field in SESSION_FIELDS}
            normalize_session(body, session_id)
            output[session_id] = body
            provenance.append({"session_id": session_id, "child_id": child_id, "is_synthetic": True,
                               "profile_id": group["id"], "input_mode": "DEMO" if USE_DEMO else "REAL"})
            next_start = body["uploaded_at"] + 60_000
    assert len(output) == number
    return output, pd.DataFrame(provenance)


synthetic_payload, provenance = generate_sessions(fitted_generators, SYNTHETIC_NUMBER, rng)

# %% [markdown]
# ## 平移時間並更換 child_id
#
# 每個回合整段平移，回合內的時間間隔不變。
# 換成 6 碼後，JSON 本身看不出是合成資料，來源只記錄在 provenance.csv，請一併保存。

# %%
def shift_timestamps(payload, low, high, seed=SEED):
    longest = max(s["uploaded_at"] - s["started_at"] for s in payload.values())
    if high - longest <= low:
        raise ValueError("指定的時間範圍太短，放不下最長的回合")
    starts = np.sort(np.random.default_rng(seed).integers(low, high - longest, len(payload)))
    for session, start in zip(payload.values(), starts):
        offset = int(start) - session["started_at"]
        for field in ["started_at", "ended_at", "uploaded_at"]:
            session[field] += offset
        for response in session["responses"]:
            response["presented_at"] += offset


def rename_child_ids(payload, provenance, real_root, seed=CHILD_ID_SEED):
    taken = set(real_root["children"]) | {s["child_id"] for s in real_root["sessions"].values()}
    chooser, mapping = random.Random(seed), {}
    for session in payload.values():
        old = session["child_id"]
        if old not in mapping:
            while True:
                new = "".join(chooser.choice(string.ascii_uppercase + string.digits) for _ in range(6))
                if new not in taken:
                    break
            taken.add(new)
            mapping[old] = new
        session["child_id"] = mapping[old]
    provenance["child_id"] = provenance["child_id"].map(mapping)


shift_timestamps(synthetic_payload, TIME_RANGE_START_MS, TIME_RANGE_END_MS)
rename_child_ids(synthetic_payload, provenance, real_root)
synthetic_sessions = normalize_records(synthetic_payload)
print("生成回合數", len(synthetic_sessions), "生成作答數", sum(len(s["responses"]) for s in synthetic_sessions))
print("每回合已通過：欄位、10 題、seq_num、選項範圍、時間順序檢查。")

# %% [markdown]
# ## 轉為模型特徵，保留第一題並重新計算歷史
#
# 生成器為了還原紀錄，會生成當題時間、語音重播與答案；但作答前的預測模型
# **不會使用當題 response_time、audio_replays、selected_option 或 is_correct 當輸入。**
# 預測模型只看題目屬性、年齡與先前歷史；第一題使用 has_history=0 與缺失指標。
# 語音重播不等於所有提示策略，這裡沒有生成最佳升降難度或提示標籤。

# %%
def trial_rows(records, is_synthetic=False):
    rows = []
    for session in records:
        history = []
        for response in session["responses"]:
            recent = history[-3:]
            row = {field: session[field] for field in SESSION_FIELDS if field != "responses"}
            row.update(response)
            row.update(session_id=session["_session_id"], is_synthetic=is_synthetic,
                       has_history=int(bool(history)), history_count=len(history),
                       recent_accuracy=float(np.mean([r["is_correct"] for r in recent])) if recent else np.nan,
                       prev_log_response_time=float(np.log1p(history[-1]["response_time"])) if history else np.nan,
                       prev_audio_replays=history[-1]["audio_replays"] if history else np.nan)
            rows.append(row)
            history.append(response)
    return pd.DataFrame(rows)


train_trials = trial_rows(train_sessions)
validation_trials = trial_rows(validation_sessions)
test_trials = trial_rows(test_sessions)
synthetic_trials = trial_rows(synthetic_sessions, True)
augmented_trials = pd.concat([train_trials, synthetic_trials], ignore_index=True)
NUMERIC_FEATURES = ["age_month", "n_options", "question_difficulty", "seq_num", "round",
                    "has_history", "history_count", "recent_accuracy", "prev_log_response_time", "prev_audio_replays"]
CATEGORICAL_FEATURES = ["bank_version", "question_id", "question_type"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES
assert not set(FEATURES) & {"child_id", "session_id", "is_synthetic", "is_correct", "response_time",
                            "audio_replays", "selected_option", "selected_option_id", "ended_at", "uploaded_at"}


def make_predictor():
    numeric = Pipeline([("impute", SimpleImputer(strategy="median", add_indicator=True)), ("scale", StandardScaler())])
    preprocessing = ColumnTransformer([("numeric", numeric, NUMERIC_FEATURES),
                                       ("categorical", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL_FEATURES)])
    return Pipeline([("preprocessing", preprocessing), ("model", LogisticRegression(max_iter=2000, random_state=SEED))])


def scores(model, frame):
    probability = model.predict_proba(frame[FEATURES])[:, 1]
    y = frame.is_correct.astype(int)
    return {"brier": brier_score_loss(y, probability), "log_loss": log_loss(y, probability, labels=[0, 1])}


models, results, selected_name = {}, [], None
if train_trials.is_correct.nunique() >= 2:
    for name, data in [("real_only", train_trials), ("real_plus_synthetic", augmented_trials)]:
        model = make_predictor()
        model.fit(data[FEATURES], data.is_correct.astype(int))
        models[name] = model
        results.append({"training": name, **scores(model, validation_trials)})
    validation_scores = pd.DataFrame(results).set_index("training")
    selected_name = validation_scores.brier.idxmin()
    print("真實 validation（越低越好；DEMO 模式結果不代表真實幼兒）：")
    print(validation_scores.to_string())
else:
    validation_scores = pd.DataFrame(columns=["brier", "log_loss"])
    print("真實訓練資料只有單一對錯類別，略過分類效用比較。")
if RUN_FINAL_TEST and selected_name is not None:
    print("已凍結選型後的真實 test：", scores(models[selected_name], test_trials))
else:
    print("test 保留，未用於選型；最終驗證再設定 RUN_FINAL_TEST=True。")

# %% [markdown]
# ## 輸出檔案
#
# - synthetic_round1_rtdb.json：children／sessions 格式，與真實匯出檔結構相同。
# - synthetic_sessions.json：ID 為 key 的 object；每個 session 及 response 的欄位與原資料相同。
# - synthetic_trials.csv：每列一題，保留原始 response 欄位與重新計算的歷史。
# - train_augmented_features.csv：真實 train + synthetic；含追蹤欄，但訓練時只用 FEATURES。
# - provenance.csv：標記合成來源；不把額外欄位塞進原始 JSON schema。
# - validation_metrics.csv、profile_report.csv、manifest.json：比較結果、分組覆蓋、生成方式。
#
# 同一合成回合的 age_month 與 child_id 一致；session ID 與 child_id 都是新產生。
# 完整回合格式一致不代表學習動態或教學效果已被驗證。請用真實幼兒資料驗證效用。
# 正式比較建議按幼兒做交叉驗證，且每折重新擬合生成器；不要將真實 test 放進生成器。

# %%
def to_rtdb(payload, real_root, seed=SEED):
    # created_at 依真實資料中「uploaded_at 減 created_at」的差值抽樣。
    gaps = [s["uploaded_at"] - real_root["children"][s["child_id"]]["created_at"] for s in real_root["sessions"].values()]
    chooser = random.Random(seed)
    children, rtdb_sessions = {}, {}
    for session_id, session in payload.items():
        created = max(session["ended_at"], session["uploaded_at"] - chooser.choice(gaps))
        children[session["child_id"]] = {"created_at": created}
        rtdb_sessions[session_id] = dict(session, responses=[None] + session["responses"])  # 與真實匯出相同：第 0 格為 null
    return {"children": dict(sorted(children.items())), "sessions": dict(sorted(rtdb_sessions.items()))}


rtdb_payload = to_rtdb(synthetic_payload, real_root)
(run_folder / "synthetic_round1_rtdb.json").write_text(json.dumps(rtdb_payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
export_payload = copy.deepcopy(synthetic_payload)
if OUTPUT_RESPONSES_AS == "indexed_dict":
    for body in export_payload.values():
        body["responses"] = {str(i): response for i, response in enumerate(body["responses"])}
elif OUTPUT_RESPONSES_AS != "list":
    raise ValueError("OUTPUT_RESPONSES_AS 必須是 list 或 indexed_dict")
(run_folder / "synthetic_sessions.json").write_text(json.dumps(export_payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
synthetic_trials.to_csv(run_folder / "synthetic_trials.csv", index=False, encoding="utf-8-sig")
augmented_trials[["child_id", "session_id", "is_synthetic"] + FEATURES + ["is_correct"]].to_csv(run_folder / "train_augmented_features.csv", index=False, encoding="utf-8-sig")
provenance.to_csv(run_folder / "provenance.csv", index=False, encoding="utf-8-sig")
profile_report.to_csv(run_folder / "profile_report.csv", index=False, encoding="utf-8-sig")
validation_scores.to_csv(run_folder / "validation_metrics.csv", encoding="utf-8-sig")
manifest = {
    "schema_version": "actual-schema-v2", "is_fictional_demo": USE_DEMO, "seed": SEED,
    "sdv_version": sdv.__version__, "fit_unit": "one_complete_session",
    "expected_responses": EXPECTED_TRIALS, "response_time_unit": "seconds", "timestamp_unit": "milliseconds",
    "train_sessions": len(train_sessions), "validation_sessions": len(validation_sessions), "test_sessions": len(test_sessions),
    "synthetic_sessions": len(synthetic_sessions), "synthetic_trials": len(synthetic_trials),
    "train_sessions_covered_by_generator": sum(len(g["records"]) for g in fitted_generators),
    "selected_model_by_validation": selected_name,
    "test_evaluated": bool(RUN_FINAL_TEST and selected_name is not None),
    "outcome_method": "joint observed (selected_option, selected_option_id, is_correct) category per item",
    "timing_method": "shifted into configured range + training-only order/gap resampling + generated response durations",
    "child_method": "new synthetic child per session; no cross-session learner dynamics claimed",
    "prediction_features": FEATURES,
}
(run_folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
print("已輸出至：", run_folder.resolve())

# %% [markdown]
# 文件：[GaussianCopulaSynthesizer](https://docs.sdv.dev/sdv/modeling/single-table-synthesizers/gaussiancopulasynthesizer)、
# [Metadata API](https://docs.sdv.dev/sdv/integration/metadata/metadata-api)、
# [Grouped cross-validation](https://scikit-learn.org/stable/modules/cross_validation.html)。
