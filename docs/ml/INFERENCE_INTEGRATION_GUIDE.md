# Inference Integration Guide

本指南供遊戲端開發者使用：輸入幼兒月齡、同場答前歷史與候選題目，取得各題答對機率，再依遊戲的適性選題政策決定下一題。

遊戲使用 [凍結 LR](FINAL_MODEL_HANDOFF.md) 及瀏覽器端 TypeScript 推論。直接重播可在根目錄執行 `npm run replay:lr --prefix web`。Python 使用者請選 Step 2 的 D，使用已驗證的受控交付包。

## 1. Step-by-step Integration

### Step 1 — 取得模型交付產物

T8 負責凍結並匯出模型，T9 負責載入、推論及生成跨語言測試向量。這些是執行 Pipeline 後產生的檔案，不是 `ml/src/` 內的原始碼。向 Training／Freeze 負責人取得同一次 run 的以下四項：

| Artifact | 用途 |
|---|---|
| 完整 Model Bundle 目錄 | 模型、已擬合前處理、特徵順序與版本契約 |
| Export Receipt（`Refit-full.log` 等） | 從可信交付紀錄取得 `model_version` |
| Test Vectors JSON | 驗證特徵、推論結果及跨語言一致性 |
| `content/question_bank.json` | 必須與模型訓練時的題庫配對 |

依來源選擇一組配對產物。遊戲用 v3，其他版本供歷史實驗及工程驗證。

| 來源 | Bundle（相對 run 根目錄） | Receipt | Vectors |
|---|---|---|---|
| Synthetic v1 Full（六模型） | `engineering-bundle-full/` | `logs/Refit-full.log` | `inference-vectors-full.json` |
| Synthetic v2（核准模型子集） | `experiment/v2-bundle/` | `logs/Approved-Refit.log` | `experiment/v2-vectors.json` |
| Real v2（歷史交付） | `delivery/v2-bundle/` | `delivery/logs/Approved-Refit.log` | `delivery/v2-vectors.json` |
| 遊戲 LR v3 | `bundle/` | `delivery-receipt.json` | `vectors.json` |

Bundle 必須完整保留：

```text
<bundle>/
├── manifest.json
├── feature_schema.json
├── refit_config.json
├── training_summary.json
├── inference_examples.json
└── models/
```

Git 提供遊戲 JSON、題庫、receipt 與向量。Python 重載需另取得可信的 `final-lr-handoff.zip`。推論無須原始作答或折模型。只載入來源已確認的本機 Bundle，Joblib 可能執行任意程式碼，SHA-256 不能取代來源信任。

### Step 2 — 設定環境與模型路徑

以下 PowerShell 指令在 repo 根目錄執行。使用 manifest 所列的 Python 實作及完整版本與模型依賴。以下安裝範例適用於對應的工程環境，遊戲 v3 依 [模型交接](FINAL_MODEL_HANDOFF.md) 安裝指定版本。

```powershell
python --version
python -m pip install -e './ml' 'numpy==2.1.3' 'scipy==1.15.3' 'scikit-learn==1.8.0' 'joblib==1.5.3' 'xgboost==3.2.0'
python -m pip check
Get-Command adaptive-ml
```

已安裝且版本一致者可跳過安裝。若使用另行交付的題庫，將下文的 `content/question_bank.json` 換成該檔，並在三個 Bundle／推論 CLI 指令中傳入 `--bank <題庫路徑>`。以下四組路徑**只執行其中一組**，若收到另行存放的產物，直接替換各路徑即可。

**A. Synthetic v1（六模型參考）**

```powershell
$run = Read-Host '輸入已取得的 Synthetic run 根目錄'
$env:T9_BUNDLE = "$run/engineering-bundle-full"
$receipt = "$run/logs/Refit-full.log"
$vectors = "$run/inference-vectors-full.json"
```

**B. Synthetic v2（自訂投影／交付子集參考）**

```powershell
$run = Read-Host '輸入已取得的 Synthetic run 根目錄'
$env:T9_BUNDLE = "$run/experiment/v2-bundle"
$receipt = "$run/logs/Approved-Refit.log"
$vectors = "$run/experiment/v2-vectors.json"
```

**C. Real v2（歷史交付）**

本機 `data/report/real/r1-01/delivery/` 包含 v2 LR 與 Static XGBoost。使用完整授權副本，確認含 `v2-bundle/refit_config.json` 且環境與 manifest 相符。遊戲版本請選 D。

```powershell
$run = Read-Host '輸入包含 delivery 的已交付 Real run 根目錄'
$env:T9_BUNDLE = "$run/delivery/v2-bundle"
$receipt = "$run/delivery/logs/Approved-Refit.log"
$vectors = "$run/delivery/v2-vectors.json"
```

**D. 遊戲 LR v3（混合資料重訓）**

依 [模型交接](FINAL_MODEL_HANDOFF.md) 安裝匹配環境並核對交付包。以下為本機位置，若另行解壓請替換 `$run`。

```powershell
$run = 'data/report/real/final-lr-delivery-20261212-01'
$env:T9_BUNDLE = "$run/bundle"
$receipt = "$run/delivery-receipt.json"
$vectors = "$run/vectors.json"
```

若收到的是單獨打包的三個產物，將上述變數直接設為本機對應位置。完成任一組設定後，執行共同檢查：

```powershell
foreach ($path in @("$env:T9_BUNDLE/manifest.json", $receipt, $vectors, 'content/question_bank.json')) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing: $path" }
}
$env:T9_MODEL_VERSION = (Get-Content -LiteralPath $receipt -Raw | ConvertFrom-Json).model_version
if (-not $env:T9_MODEL_VERSION) { throw 'Missing trusted model version' }
adaptive-ml validate-bundle --input "$env:T9_BUNDLE" --expected-model-version "$env:T9_MODEL_VERSION" --trusted-local
if ($LASTEXITCODE -ne 0) { throw 'Bundle validation failed' }
adaptive-ml reload-bundle --input "$env:T9_BUNDLE" --expected-model-version "$env:T9_MODEL_VERSION" --trusted-local
if ($LASTEXITCODE -ne 0) { throw 'Bundle reload failed' }
$manifest = Get-Content -LiteralPath "$env:T9_BUNDLE/manifest.json" -Raw | ConvertFrom-Json
$manifest.models.PSObject.Properties.Name
$env:T9_MODEL_ID = Read-Host 'Choose one delivered model ID'
if ($env:T9_MODEL_ID -notin $manifest.models.PSObject.Properties.Name) { throw 'Model not delivered' }
```

成功條件：所有檔案存在、驗證與重載成功、選定 ID 位於 Bundle 中。不要從待驗 manifest 自行取得可信版本；使用交付 receipt。v2 可能沒有 IRT 或其他模型，不能直接假設六模型皆存在。

### Step 3 — 執行第一次推論

用配對 vectors 的第一題情境生成 request，不需要手動猜題目 ID。下列程式會寫入 repo 根目錄的 `request.json`，若已存在請先改名或備份。

```powershell
if (Test-Path request.json) { throw 'request.json already exists; rename or back it up first' }
$test = Get-Content -LiteralPath $vectors -Raw | ConvertFrom-Json
if ($test.bundle.model_version -ne $env:T9_MODEL_VERSION) { throw 'Vector version mismatch' }
$request = $test.cases.empty_history.request
$request | Add-Member -NotePropertyName model_id -NotePropertyValue $env:T9_MODEL_ID
$json = $request | ConvertTo-Json -Depth 30
[IO.File]::WriteAllText((Join-Path (Get-Location).Path 'request.json'), $json, [Text.UTF8Encoding]::new($false))
adaptive-ml predict --input "$env:T9_BUNDLE" --expected-model-version "$env:T9_MODEL_VERSION" --trusted-local --request request.json
if ($LASTEXITCODE -ne 0) { throw 'Inference failed' }
```

成功：stdout 回傳 JSON，候選題順序與請求相同，每個 `p_correct` 位於 0–1。失敗：非法請求退出碼 2、stderr 原因、沒有成功 JSON。先修正版本、題庫、輸入或環境，不要略過驗證。

| CLI argument | 用途 |
|---|---|
| `--input` | Bundle 目錄 |
| `--expected-model-version` | 可信匯出版本 |
| `--trusted-local` | 明示來源可信 |
| `--request` | JSON 路徑；`-` 為 stdin |
| `--bank` | 配對題庫，預設 `content/question_bank.json` |

### Step 4 — 將遊戲狀態轉成 Inference Request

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

以下為舊版 Engineering Full IRT 的輸出格式示例，非本次 Bundle 的預期數值；實際版本及機率以配對 vectors 為準。

```json
{
  "model_id": "per_level_irt",
  "model_version": "<actual-model-version>",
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
| `purpose` / `formal_research_eligible` | 由已驗證的 Bundle 帶入；Engineering 為 engineering / false，合格 Real v2 為 research / true |

遊戲依政策選題，幼兒作答後加入歷史、更新題序及候選題，再呼叫推論。模型參數保持不變。若同時需要另一模型的答對率與 IRT 能力估計，使用相同情境分別呼叫兩個模型。

**可用模型與內部特徵（以下欄數為固定 Baseline；v2 以 manifest 實際投影為準）**（使用 CLI / Python API 時不用自行建立特徵）：

| Model ID | 模型實際輸入 / 前處理 | 格式 |
|---|---|---|
| `per_level_mean` | 關卡查表 | JSON |
| `per_level_irt` | 關卡、選項數及同場歷史，EAP 能力估計 | JSON |
| `logistic_regression` | 15 特徵，已擬合補值與標準化 | Joblib |
| `random_forest` | 15 特徵，已擬合補值 | Joblib |
| `xgboost_static` | 10 個必填靜態特徵 | XGBoost JSON |
| `xgboost_optimized` | 15 特徵，原生缺值分支 | XGBoost JSON |

題庫決定難度、選項數、題型及歷史正誤。10 個靜態特徵加上 5 個歷史特徵構成 optimized；空歷史筆數為 0，其餘四個歷史統計為 null。完整欄序與計算規則見 DATA_SCHEMA.md 和 Bundle feature schema。TypeScript 移植須重現特徵及已擬合前處理，不得重新 fit；Joblib 不能直接在 TypeScript 執行，XGBoost JSON 也需要相容的推論器。


### Step 5 — 選擇部署方式並實作推論

依團隊確認的部署架構擇一：

| 方式 | 要實作的內容 |
|---|---|
| Python 服務 | 重用現有 `InferencePredictor`，另外建立服務與遊戲呼叫介面；目前沒有現成 HTTP API |
| TypeScript 本機推論 | 依交付模型重現特徵工程、v2 投影、fitted preprocessing 與推論 codec；Joblib 不能直接執行，必要時需另做相容部署格式 |

**Python reference / API**


如果需要反覆推論，使用 Python API，在初始化時載入一次模型。建立 repo 根目錄的 `inference_example.py`，貼入以下程式。沿用 Step 2 的環境變數；程式會使用 Step 2 選定的模型。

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
    model_id=os.environ["T9_MODEL_ID"],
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


**TypeScript 移植**

- 參考 `ml/src/adaptive_ml/features/build.py`、`features/schema.py` 重現答前特徵，`delivery/inference_contract.py` 重現請求驗證。
- 依已驗 manifest 的 `models.<model_id>.ordered_feature_names` 決定實際欄序，依 Bundle 保存的前處理與模型參數預測。固定 v1 欄數不能硬套到 v2。
- 參考 `delivery/inference.py` 及 `models/` 中對應模型；不得重新 fit。只需實作所交付的模型，但正式選模後若換模型，必須確認新模型也受支援。
- 回傳 `t9-inference-v1` 契約；purpose、資格及版本來自已驗 Bundle，不從遊戲請求自行宣告。

### Step 6 — 驗證 Inference Parity

使用 Step 2 設定的 `$vectors`，不用重新生成 Synthetic Dataset。vectors 是已凍結模型對虛構輸入的參考答案，不是訓練資料。

| Case | 情境 |
|---|---|
| `empty_history` | Q1，沒有歷史 |
| `three_response_prefix` | Q4，已答三題 |
| `frozen_prefix` | Q8，固定三題前綴（僅評估） |

對每個 case 與每個已交付模型：

1. 取 `cases.<case>.request`，加入 `model_id`。
2. 比對完整 T4 特徵與 `cases.<case>.features`；欄序見頂層 `features.ordered_feature_names`。
3. v2 表格模型再比對 `cases.<case>.inputs_by_model[model_id]`，確認實際投影、順序與 null。Mean／IRT 不使用表格投影。
4. 比對 `cases.<case>.expected_by_model[model_id]` 的所有候選題機率及適用的 IRT θ、SE，使用下列容許誤差。核對模型版本、題庫及候選順序。

v1 Full 六模型、三種情境、每種五候選，共 90 筆預測。v2 按交付模型集合驗證，遊戲 v3 單一 LR 共 15 筆。

**數值比對門檻**


| Output | Python | Cross-language |
|---|---|---|
| 浮點特徵 | ≤ 1e-12 | ≤ 1e-12 |
| Mean / LR / RF | ≤ 1e-12 | ≤ 1e-12 |
| XGBoost（兩款） | ≤ 1e-7 | ≤ 1e-7 |
| IRT（p、θ、SE） | ≤ 1e-12 | < 1e-6 |

以上為絕對誤差，rtol = 0。實際模型門檻亦記錄在 Test Vectors 的 `models.<model_id>.tolerances`。Python 工程驗證已通過；TypeScript 實際比對仍須由遊戲端完成。


### Step 7 — 整合適性選題與遊戲流程

```mermaid
flowchart TD
    A[開始 B 場次 / 清空歷史] --> B[依政策建立候選題]
    B --> C[建立 Inference Request]
    C --> D[Predict: 各題答對機率]
    D --> E[依適性政策選下一題]
    E --> F[呈現題目並收集作答]
    F --> G[保存作答及推論紀錄]
    G --> H{場次完成?}
    H -->|否| B
    H -->|是| I[結束場次]
```

- Q1 歷史為空；之後只傳同場完整答前歷史，A/B 場次隔離。候選集合須由遊戲排除已答題與研究政策保留題。
- 依 [SPEC.md](../../SPEC.md) FR-9 與團隊選題政策選題；Inference 不會替遊戲選題。若同時需要其他模型機率及 IRT，分別呼叫已交付的兩個模型。
- 依 SPEC 與 [DATA_SCHEMA.md](DATA_SCHEMA.md) 寫入 Firebase 的作答、模型版本、答前及答後欄位；不要把答後資訊送進當題推論。

### Step 8 — 驗收及交付

| 驗收 | 成功條件 |
|---|---|
| Bundle | 版本、題庫、雜湊、模型集合、重載皆正確 |
| Feature / Prediction Parity | Step 6 全部交付模型、情境及候選通過 |
| 非法輸入 | 跨場／未來歷史、非法題目、未交付模型、錯版本拒絕 |
| 遊戲流程 | 完整 B 場次、A/B 隔離、不重複選題、保留題規則 |
| Firebase | 完整場次與推論／作答欄位符合資料契約 |
| Regression | 原 R1、固定選題、作答、上傳及重送正常 |
| 正式部署 | 使用合格 research / true Bundle，不使用工程模型收集正式 R2 |

遊戲端依實際 Web/TypeScript 測試框架執行自動測試，記錄指令、版本、結果與部署方式，交給研究報告負責人。從 repo 根目錄執行 `npm test --prefix web`；Firebase Emulator 整合入口為 `npm run test:integration --prefix web`。若未修改 ML 原始碼，無須重新訓練；若改動 ML 契約或 predictor，執行相關 targeted tests，合併前再跑 `test-automatic.ps1 -SkipInstall -Cleanup`。Python regression 不取代遊戲端驗收。



## 2. Optional — 重建 Engineering Bundle / Synthetic 驗證

只有缺少可用工程產物或需要重新驗證 ML Pipeline 時才執行本節。若只缺 vectors，可直接從已驗模型重建，無須跑下面的小型訓練。正常串接不需要跑訓練。正式模型的產生請由 Training／Freeze 負責人依 [Experiment Guide](EXPERIMENT_GUIDE.md) 操作。

**小型 v2 工程測試（含 v1 Smoke 六模型）**

```powershell
.\ml\scripts\run-synthetic.ps1 -Children 15 -Seed 42 -Budget smoke `
    -ExperimentConfig .\ml\configs\experiment_smoke.json `
    -EngineeringApprovalFixture `
    -EngineeringModels random_forest,xgboost_optimized -Cleanup
```

成功後由終端輸出的 Run directory 取得 `experiment/v2-bundle/`、`experiment/v2-vectors.json`、`logs/Approved-Refit.log`，或 v1 的 `engineering-bundle-smoke/`、`inference-vectors-smoke.json`、`logs/Refit-smoke.log`。回到 Step 2 修改路徑。此工程 v2 僅交付指定兩模型。

**已有 Bundle、只缺 vectors（不重訓）**

```powershell
$env:T9_MODEL_VERSION = (Get-Content -LiteralPath $receipt -Raw -Encoding UTF8 | ConvertFrom-Json).model_version
if (-not $env:T9_MODEL_VERSION) { throw 'Missing trusted model version' }
python ml/scripts/generate-inference-vectors.py --bundle "$env:T9_BUNDLE" --bank content/question_bank.json --expected-model-version "$env:T9_MODEL_VERSION" --trusted-local --out data/synthetic/t9_inference_vectors_rebuilt.json
```

輸出須是 Bundle 之外且尚未存在的檔案，成功後更新 `$vectors`。若只是缺 vectors，先以 Step 2 的版本與 Bundle 驗證指令確認來源；不需先執行要求 vectors 存在的共同檢查。Repo 內舊的 `data/synthetic/t9_inference_vectors.json` 僅在版本一致時可用。

完整 Full / Smoke 驗收及其他重播方式見 Experiment Guide 與 ML README；不需要為一般遊戲串接重新執行完整驗收。

## 3. 其他參考文件


| 文件 | 用途 |
|---|---|
| [ml/README.md](../../ml/README.md) | 環境、CLI、Automated Tests、Synthetic / Real 驗收 |
| [DATA_SCHEMA.md](DATA_SCHEMA.md) | T4 特徵、T8 Bundle、T9 完整資料契約 |
| [SPEC.md](../../SPEC.md) | IRT 演算法、適性選題 FR-9 及系統規格 |
| [RESEARCH_DECISIONS.md](RESEARCH_DECISIONS.md) | 研究限制及待決策事項 |
| [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md) | 最新工程進度與驗收紀錄 |
| [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) | 各 Task 實作範圍 |

## 4. Version Information

| Item | Contract / Version |
|---|---|
| Inference | `t9-inference-v1` |
| Bundle | `t8-engineering-bundle-v1` / `t8-engineering-bundle-v2` / `t8-engineering-bundle-v3`（混合 LR） |
| Test Vectors | `t9-cross-language-v1` / `t9-cross-language-v2` |
| Feature Schema | `m2-v1` |
| Current Question Bank | `prototype-0.5.0` |
| Reference Python | 依交付 manifest 選擇。遊戲 v3 為 CPython 3.13.7 |

實際 model_version、runtime、題庫與模型集合以同一次可信交付為準；不固定使用歷史版本雜湊。
