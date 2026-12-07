# Inference Integration Guide

## 1. 已實作項目 / 尚待完成 Task

Inference 的用途：遊戲傳入幼兒月齡、已完成的作答紀錄及候選題目，模型回傳各候選題的答對機率。遊戲端再依適性選題政策決定下一題。

| Task | Status | 說明 |
|---|---|---|
| T8 Model Refit & Export | Completed（Engineering） | 全量重訓、凍結、驗證及載入模型 |
| T9 Inference Contract | Completed | 統一輸入與輸出格式 |
| T9 Python Inference API / CLI | Completed | 支援六種模型及合法子集 |
| T9 Integration Guide / Test Vectors | Completed | 提供操作範例及跨語言比對資料 |
| T9 Automated Acceptance | Completed | 677 tests passed，Full / Smoke 驗收通過 |
| T10 Experiment Interface | Implemented | CLI 與工程核准交接支援 v2；完整 T10 驗收見現行進度 |
| 正式選模及 Research Bundle | Pending | 待合格真實 R1 資料與團隊核准，含 boosting rounds |
| 部署格式與 TypeScript 推論 | Pending | 由團隊確認格式，遊戲端組員負責移植及比對 |
| Adaptive Selection / Game Integration | Pending（遊戲端） | 候選題管理、選題、遊戲狀態與整合 |

目前交付的 Engineering Bundle 只供工程測試。Python API 是本機參考實作，不是 HTTP API；不負責選題，也不會重新訓練模型。

## 2. 如何完成 Inference

`validate-bundle`、`reload-bundle`、`predict` 和 Python `InferencePredictor` 可讀取 `t8-engineering-bundle-v1` 與 `t8-engineering-bundle-v2`。兩版都用 `t9-inference-v1` 請求／回應，並要求配對題庫、可信版本與本機信任。v1 沿用既有固定投影。v2 依 manifest 各模型的 `ordered_feature_names` 投影，再使用 Bundle 已擬合的前處理，XGBoost 用凍結輪數。核准、全量重訓與產物位置見 [Experiment Guide](EXPERIMENT_GUIDE.md)。

由 Synthetic 的工程核准測例取得 v2 時，可沿用既有推論指令。從同一 run 讀取配對的 Bundle 與版本。

```powershell
$run = 'data/report/synthetic/<run>'
$env:T9_BUNDLE = "$run/experiment/v2-bundle"
$env:T9_MODEL_VERSION = (Get-Content -LiteralPath "$run/logs/Approved-Refit.log" -Raw | ConvertFrom-Json).model_version
adaptive-ml predict --input "$env:T9_BUNDLE" --expected-model-version "$env:T9_MODEL_VERSION" --trusted-local --request request.json
```

### 2.1 Environment Setup

以下指令使用 Windows PowerShell，**一律從 `AdaptiveLearning/`（repo 根目錄）執行**，不是從 `ml/` 執行。

確認 Python 版本（本次 Bundle 為 CPython 3.13.2），安裝 Python 模組與依賴：

```powershell
python --version
python -m pip install -e './ml' 'numpy==2.1.3' 'scipy==1.15.3' 'scikit-learn==1.8.0' 'joblib==1.5.3' 'xgboost==3.2.0'
python -m pip check
Get-Command adaptive-ml
```

已有符合版本的環境且已安裝 adaptive-ml 時，不必重複安裝。`venv` 並非必要；只有想隔離其他專案套件時才需要。若要執行開發測試，依 [ml/README.md](../../ml/README.md) 安裝 dev extras。若只閱讀 Test Vectors，不需要安裝 Python。

### 2.2 Directory / Data Preparation

以下以 T9 最終驗收的 Full Bundle 為例。`<run>` 代表 `data/report/synthetic/20261207-032933-both-n140-seed42/`。

```text
AdaptiveLearning/
├── content/
│   └── question_bank.json          # 確認題庫與 Bundle 配對
├── ml/                            # 確認 Python 程式存在
├── data/report/synthetic/<run-id>/
│   ├── engineering-bundle-full/   # 取得完整目錄，不自行建立模型檔
│   │   ├── manifest.json
│   │   ├── feature_schema.json
│   │   ├── refit_config.json
│   │   ├── training_summary.json
│   │   ├── inference_examples.json
│   │   └── models/
│   ├── logs/Refit-full.log        # 可信匯出紀錄
│   └── inference-vectors-full.json # 選用：比對預期結果
├── request.json                   # 自行建立，CLI 輸入
└── inference_example.py           # 選用：自行建立，Python API 範例
```

若組員沒有上述驗收目錄（例如新 clone），須取得可信完整 Bundle、獨立可信匯出紀錄與配對題庫；Test Vectors 亦應取得同版本。可以放在其他位置，只需修改以下路徑。不需要原始訓練資料或 Fold Models。

```powershell
$run = 'data/report/synthetic/20261207-032933-both-n140-seed42'
$env:T9_BUNDLE = "$run/engineering-bundle-full"
$env:T9_MODEL_VERSION = (Get-Content -Raw "$run/logs/Refit-full.log" | ConvertFrom-Json).model_version
Test-Path "$env:T9_BUNDLE/manifest.json"
Test-Path content/question_bank.json
$env:T9_MODEL_VERSION
```

兩個 `Test-Path` 應為 True。版本應來自可信匯出紀錄，而非直接從待驗證的 manifest 取得。只載入可信本機 Bundle；Joblib 可能執行任意程式碼，SHA-256 檢查不能取代來源信任。

### 2.3 Command Usage

在 repo 根目錄建立 UTF-8 `request.json`，內容使用下一節的 JSON 範例。

```powershell
adaptive-ml predict --input "$env:T9_BUNDLE" --expected-model-version "$env:T9_MODEL_VERSION" --trusted-local --request request.json
```

| Argument | 用途 |
|---|---|
| `--input` | 完整 Bundle 目錄 |
| `--expected-model-version` | 可信匯出紀錄的版本 |
| `--trusted-local` | 明示信任本機模型來源 |
| `--request` | JSON 請求檔；`-` 表示 stdin |
| `--bank` | 選用：指定配對題庫 JSON（預設 `content/question_bank.json`） |

成功：stdout 回傳一筆 JSON。請求遭拒：退出碼 2，stderr 顯示原因，無成功 JSON。若版本、題庫或依賴不符，修正來源或環境，不要繞過驗證。

### 2.4 Input / Output Contract

**Input — request.json**

以下為 60 月齡、Round 2 B 場次、第一題尚未作答時，使用 IRT 比較兩個候選題。

```json
{
  "model_id": "per_level_irt",
  "child_profile": {
    "context": {
      "session_id": "vector-session-01",
      "child_id": "vector-child-01",
      "bank_version": "prototype-0.5.0",
      "round": 2,
      "condition": "B"
    },
    "age_month": 60
  },
  "response_history": [],
  "candidate_question_ids": [
    "v5_level1_04",
    "v5_level5_01"
  ],
  "seq_num": 1,
  "mode": "sequential"
}
```

| Field | 說明 |
|---|---|
| `model_id` | Bundle 中的一個模型 ID；每次請求使用一個模型 |
| `child_profile.age_month` | 月齡，24–96 的整數 |
| `child_profile.context` | 匿名幼兒 ID、場次 ID、題庫版本、round、condition；合法組合為 (1,R1)、(2,A)、(2,B) |
| `response_history` | 同場已完成的連續作答紀錄；第一題為 `[]` |
| `candidate_question_ids` | 題庫 item ID，唯一且未在歷史出現；保留傳入順序 |
| `seq_num` | 下一個正式題序，1–10 |
| `mode` | 正常遊戲為 `sequential`；`frozen_prefix` 僅用於固定前綴驗證 |

**有歷史作答時**：在 `response_history` 陣列中放入以下格式的紀錄。這是另一個 Test Vector 的單筆紀錄格式示例，不是上面請求的實際作答。

```json
{
  "context": {
    "session_id": "vector-session-01",
    "child_id": "vector-child-01",
    "bank_version": "prototype-0.5.0",
    "round": 2,
    "condition": "B"
  },
  "question_id": "v5_level1_01",
  "seq_num": 1,
  "selected_option_id": "A",
  "response_time": 3.0,
  "audio_replays": 0
}
```

`selected_option_id` 為題庫選項 ID；`response_time` 為音檔結束至作答的秒數（有限、非負）；`audio_replays` 為非負安全整數。歷史 context 必須與 child profile 一致。正常遊戲要預測 Q4 就傳 Q1–Q3，不可混場、傳入當題或未來作答。新場次重設歷史。

**Output — CLI Response**

以下取自 Full Test Vectors 中相同情境的 IRT 結果，僅保留上述兩個候選題（非重新執行所得）。

```json
{
  "model_id": "per_level_irt",
  "model_version": "t8-eng-0d45ac3ddfe993ef632ad4fc58cf29449b1fd9d43e39557ff6b6da5863b807db",
  "seq_num": 1,
  "predictions": [
    {
      "question_id": "v5_level1_04",
      "p_correct": 0.7654614348876785
    },
    {
      "question_id": "v5_level5_01",
      "p_correct": 0.35566503643408387
    }
  ],
  "irt": {
    "theta_before": 0.0,
    "se_before": 1.0
  },
  "schema_version": "t9-inference-v1",
  "purpose": "engineering",
  "formal_research_eligible": false
}
```

| Field | 說明 |
|---|---|
| `predictions` | 各候選題 ID 及 `p_correct`（0–1），順序與輸入相同 |
| `irt` | IRT 的共用答前 θ（能力估計）、SE（後驗標準差）；其他模型為 `null` |
| `model_id` / `model_version` | 使用的模型與 Bundle 版本 |
| `seq_num` | 本次預測題序 |
| `schema_version` | 推論契約版本 |
| `purpose` / `formal_research_eligible` | 用途及正式研究資格，目前 engineering / false |

遊戲依政策選題，幼兒作答後加入歷史、更新題序及候選題，再呼叫推論。模型參數保持不變。若同時需要另一模型的答對率與 IRT 能力估計，使用相同情境分別呼叫兩個模型。

**可用模型與內部特徵**（使用 CLI / Python API 時不用自行建立特徵）：

| Model ID | 模型實際輸入 / 前處理 | 格式 |
|---|---|---|
| `per_level_mean` | 關卡查表 | JSON |
| `per_level_irt` | 關卡、選項數及同場歷史，EAP 能力估計 | JSON |
| `logistic_regression` | 15 特徵，已擬合補值與標準化 | Joblib |
| `random_forest` | 15 特徵，已擬合補值 | Joblib |
| `xgboost_static` | 10 個必填靜態特徵 | XGBoost JSON |
| `xgboost_optimized` | 15 特徵，原生缺值分支 | XGBoost JSON |

題庫決定難度、選項數、題型及歷史正誤。10 個靜態特徵加上 5 個歷史特徵構成 optimized；空歷史筆數為 0，其餘四個歷史統計為 null。完整欄序與計算規則見 DATA_SCHEMA.md 和 Bundle feature schema。TypeScript 移植須重現特徵及已擬合前處理，不得重新 fit；Joblib 不能直接在 TypeScript 執行，XGBoost JSON 也需要相容的推論器。

### 2.5 Python API Usage

如果需要反覆推論，使用 Python API，在初始化時載入一次模型。建立 repo 根目錄的 `inference_example.py`，貼入以下程式。沿用 2.2 的環境變數。

```python
import json
import os
from dataclasses import asdict
from pathlib import Path

from adaptive_ml.delivery.inference import InferencePredictor
from adaptive_ml.delivery.inference_contract import InferenceRequest
from adaptive_ml.features.build import ChildProfile, SessionContext

bank = json.loads(Path("content/question_bank.json").read_bytes())
predictor = InferencePredictor(
    os.environ["T9_BUNDLE"],
    expected_model_version=os.environ["T9_MODEL_VERSION"],
    bank=bank,
    trusted_local=True,
)

context = SessionContext("vector-session-01", "vector-child-01", bank["bank_version"], 2, "B")
request = InferenceRequest(
    model_id="per_level_irt",
    child_profile=ChildProfile(context, 60),
    response_history=(),
    candidate_question_ids=("v5_level1_04", "v5_level5_01"),
    seq_num=1,
)
result = predictor.predict(request)
print(json.dumps(asdict(result), indent=2, allow_nan=False))
```

```powershell
python inference_example.py
```

之後重用 `predictor.predict(new_request)` 即可，不必重新載入模型。每次請求都應傳入該場次完整答前歷史；Python 的歷史使用 `HistoryResponse(context, question_id, seq_num, selected_option_id, response_time, audio_replays)` 組成 tuple。初始化失敗應檢查配對檔案及環境；不合法請求會拋出 `ValueError`。

### 2.6 Test Vectors（移植驗證用，非一般推論必須步驟）

使用 `$run/inference-vectors-full.json`。其中 `cases` 有空歷史 Q1、三題歷史 Q4、固定三題前綴 Q8；每種情境六模型、五個候選題，共 90 筆預測。

取 `cases.<case>.request` 並加入 `model_id`；將自行建立的前處理前特徵與 `features` 比對（欄序見頂層 `features.ordered_feature_names`），預測則與 `expected_by_model[model_id]` 比對。先核對模型版本、題庫、候選 ID、順序及缺值，再依第 4 節容許誤差檢查。

v2 工程 run 使用 `experiment/v2-vectors.json`（Real Fixture Delivery 為 `v2-vectors.json`）。包含同樣三種情境，模型集合依該 Bundle 為準。先用 `features` 核對完整 T4，再用 `cases.<case>.inputs_by_model[model_id]` 核對表格模型實際收到的有序欄位與缺值。Mean／IRT 保留原本結構化輸入與適用診斷。

若換 Bundle，使用配對題庫與可信版本重新生成向量，輸出路徑須尚不存在：

```powershell
python ml/scripts/generate-inference-vectors.py --bundle "$env:T9_BUNDLE" --bank content/question_bank.json --expected-model-version "$env:T9_MODEL_VERSION" --trusted-local --out data/synthetic/t9_inference_vectors_rebuilt.json
```

Repo 另有 `data/synthetic/t9_inference_vectors.json`；使用前確認其版本與所選 Bundle 一致。正式 Bundle 須待 Research Gate 解除及 loader 支援後才能替換。

## 3. 其他可參考文件

| 文件 | 用途 |
|---|---|
| [ml/README.md](../../ml/README.md) | 環境、CLI、Automated Tests、Synthetic / Real 驗收 |
| [DATA_SCHEMA.md](DATA_SCHEMA.md) | T4 特徵、T8 Bundle、T9 完整資料契約 |
| [SPEC.md](../../SPEC.md) | IRT 演算法、適性選題 FR-9 及系統規格 |
| [RESEARCH_DECISIONS.md](RESEARCH_DECISIONS.md) | 研究限制及待決策事項 |
| [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md) | 最新工程進度與驗收紀錄 |
| [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) | 各 Task 實作範圍 |

## 4. Version Info

以下為 2026-12-07 T9 最終工程驗收的 Full Bundle 資訊。換 Bundle 時，以配對的可信匯出紀錄、manifest 與 Test Vectors 為準。

| Item | Version |
|---|---|
| Inference Contract | `t9-inference-v1` |
| Test Vector Schema | `t9-cross-language-v1` |
| Bundle Schema | `t8-engineering-bundle-v1` |
| Feature Schema | `m2-v1` |
| Question Bank | `prototype-0.5.0` |
| Model Version | `t8-eng-0d45ac3ddfe993ef632ad4fc58cf29449b1fd9d43e39557ff6b6da5863b807db` |
| Python | CPython 3.13.2 |
| NumPy / SciPy | 2.1.3 / 1.15.3 |
| scikit-learn / Joblib | 1.8.0 / 1.5.3 |
| XGBoost | 3.2.0 |
| Purpose | Engineering（Synthetic） |

### 數值比對門檻

| Output | Python | Cross-language |
|---|---|---|
| 浮點特徵 | ≤ 1e-12 | ≤ 1e-12 |
| Mean / LR / RF | ≤ 1e-12 | ≤ 1e-12 |
| XGBoost（兩款） | ≤ 1e-7 | ≤ 1e-7 |
| IRT（p、θ、SE） | ≤ 1e-12 | < 1e-6 |

以上為絕對誤差，rtol = 0。實際模型門檻亦記錄在 Test Vectors 的 `models.<model_id>.tolerances`。目前 Python 驗證已通過，TypeScript 實際比對尚待完成。
