# Adaptive Learning — ML Pipeline

## 1. Development Status

| ID | Task Name | Description | Status |
|---|---|---|---|
| T1 | Data Ingestion | 匯入 Firebase JSON，轉換為逐題原始資料。 | 已完成 |
| T2 | Synthetic Data Generation | 依目前題庫與出題計畫生成合成測試資料。 | 已完成 |
| T3 | Data Validation & Cleaning | 驗證資料版本、欄位與正誤標籤，隔離不合法資料。 | 已完成 |
| T4 | Feature Engineering | 建立 10 個 Static Features 與 5 個 Historical Features。 | Pending |
| T5 | GroupKFold Splitting | 依 Child ID 建立共用的 5-fold 資料切分。 | Pending |
| T6 | Model Training | 訓練 Per-level Mean、Logistic Regression、Random Forest、Static XGBoost、Optimized XGBoost、Per-level IRT。 | Pending |
| T7 | Model Evaluation | 比較模型預測表現、機率校準及 Cold-start 表現。 | Pending |
| T8 | Model Export | 以完整正式資料重新訓練選定模型並輸出版本化模型。 | Pending |
| T9 | Inference Interface | 提供幼兒資料、作答歷史與候選題目的答對機率預測介面。 | Pending |
| T10 | CLI & Pipeline Integration | 整合完整 ML Pipeline、執行指令及操作文件。 | Pending |

## 2. Usage & Acceptance

以下指令使用 Windows PowerShell，從 Repository Root 執行。

### 2.1 Environment Setup

環境需求：Python 3.11 以上、pip。

```powershell
# 安裝依賴
python -m pip install -e "./ml[dev]"

# 確認安裝成功
adaptive-ml --help
```

### 2.2 CLI Reference

| Command | Usage |
|---|---|
| `generate` | `adaptive-ml generate --children N --seed SEED --out DIR` |
| `ingest` | `adaptive-ml ingest --input FILE --source-kind KIND --out DIR` |
| `validate` | `adaptive-ml validate --input DIR --out DIR` |

- `--source-kind`：`fixture`、`synthetic` 或 `real`。
- `generate`、`validate` 預設使用 `content/question_bank.json` 與 `web/src/setup/question-plans.json`，自動取得題庫版本。
- `--bank`、`--plans` 可覆寫預設路徑，兩份 metadata 的版本必須相符；`validate --no-plans` 可略過出題表比對。覆寫模式不作為一般正式研究流程。
- 所有 `--out` 皆須指定尚未存在的目錄。

完整參數：

```powershell
adaptive-ml generate --help
adaptive-ml ingest --help
adaptive-ml validate --help
```

### 2.3 Run — Synthetic Data Pipeline

生成 140 位虛構幼兒的測試資料，執行 Generate → Ingest → Validate。

```powershell
$run = "data/processed/synthetic/run-" + [guid]::NewGuid().ToString("N")

adaptive-ml generate --children 140 --seed 42 --out "$run/generated"
if ($LASTEXITCODE -ne 0) { throw "generate failed" }

adaptive-ml ingest --source-kind synthetic `
    --input "$run/generated/round1.json" `
    --manifest "$run/generated/round1.manifest.json" --out "$run/raw"
if ($LASTEXITCODE -ne 0) { throw "ingest failed" }

adaptive-ml validate --input "$run/raw" --out "$run/clean"
if ($LASTEXITCODE -ne 0) { throw "validate failed" }
```

合成資料僅供工程測試，不納入正式研究。

### 2.4 Run — Real Data Pipeline

將經研究團隊確認、授權的 Firebase JSON 匯出檔放在 `data/raw/round1.json`，執行 Ingest → Validate。

```powershell
$run = "data/processed/real/run-" + [guid]::NewGuid().ToString("N")

adaptive-ml ingest --source-kind real --format root `
    --input data/raw/round1.json --out "$run/raw"
if ($LASTEXITCODE -ne 0) { throw "ingest failed" }

adaptive-ml validate --input "$run/raw" --out "$run/clean"
if ($LASTEXITCODE -ne 0) { throw "validate failed" }
```

正式流程只接受當前題庫版本，後續模型僅使用 `eligible_formal_round1` 的合格資料。單場匯出須提供可信的 `--session-id`；其他格式見 `ingest --help`。禁止將 `data/raw/` 與 `data/processed/` 的研究資料提交至 Git。

### 2.5 Automated Tests

```powershell
python -m pytest -q ml
```

目前驗收基準：`86 passed`。

若 Windows 出現 pytest 暫存目錄或 cache 權限錯誤，可改用：

```powershell
$testDir = Join-Path $env:TEMP ("adaptive-ml-test-" + [guid]::NewGuid().ToString("N"))
python -m pytest -q ml --basetemp "$testDir" -p no:cacheprovider
```

### 2.6 Manual Acceptance

執行 2.3 的 Synthetic Data Pipeline 後，檢查：

```powershell
Get-Content "$run/clean/quality_report.json" -Raw
(Get-Content "$run/clean/cleaned.jsonl" | Measure-Object -Line).Lines
```

以下基準適用於 `prototype-0.4.1`、`m1-v2`、140 人、seed 42，以及目前相同的題庫、plans 與 generator。

| Acceptance Item | Expected Result |
|---|---|
| Metadata Mode | current |
| Valid Children / Sessions | 140 / 140 |
| Valid Responses | 1,400 |
| Correct / Incorrect | 791 / 609 |
| Rejected / Pending Sessions | 0 / 0 |
| Warnings | 0 |
| Structural Missing | 7,280（R1 不適用欄位） |
| R1 Eligible Sessions | 140 |
| Formal Eligible Sessions | 0 |
| Bank / Plans Fingerprints | 與本次使用的 metadata 一致 |

正式資料不預設人數、答對率或拒收數量，應核對 `quality_report.json` 的有效、隔離、待覆核與版本分布。CLI 成功不代表每筆資料均通過驗證。

主要驗收產物：

| Stage | Output | Purpose |
|---|---|---|
| generate | `round1.json`、`round1.manifest.json` | 合成資料與生成設定 |
| ingest | `ingestion_summary.json`、`raw_responses.jsonl`、`session_index.jsonl` | 匯入統計與原始資料 |
| validate | `cleaned.jsonl`、`sessions.jsonl` | 有效作答與場次狀態 |
| validate | `quality_report.json`、`rejects.jsonl`、`issues.jsonl`、`warnings.jsonl`、`structural_missing.jsonl` | 品質統計與問題診斷 |

## 3. Version Information

| Item | Version / Status |
|---|---|
| Current Milestone | M1.2 — Current Bank Compatibility |
| Question Bank（最近驗收版本） | prototype-0.4.1 |
| Validation Policy | m1-v2 |
| Automated Tests | 86 passed |
| Last Updated | 2026-12-03 |

詳細規格與開發紀錄：[Implementation Plan](../docs/ml/IMPLEMENTATION_PLAN.md) · [Data Schema](../docs/ml/DATA_SCHEMA.md) · [Validation Policy](../docs/ml/VALIDATION_POLICY.md) · [Version Management](../docs/ml/VERSION_MANAGEMENT.md) · [Development Progress](../docs/ml/DEVELOPMENT_PROGRESS.md)
