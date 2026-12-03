# Adaptive Learning — ML Pipeline

## 1. Development Status

| Task ID | Task Name | Description | Status |
|---|---|---|---|
| T1 | Data Ingestion | 匯入 Firebase JSON，轉換為逐題原始資料。 | 已完成 |
| T2 | Synthetic Data Generation | 依目前題庫與出題計畫生成合成測試資料。 | 已完成 |
| T3 | Data Validation & Cleaning | 驗證資料版本、欄位與正誤標籤，隔離不合法資料。 | 已完成 |
| T4 | Feature Engineering | 建立 m2-v1 答前特徵與 10／15 欄 Feature Sets。 | 已完成 |
| T5 | GroupKFold Splitting | 依 Child ID 建立共用的 5-fold 資料切分。 | Pending |
| T6 | Model Training | 訓練基準模型、分類模型與 IRT 模型。 | Pending |
| T7 | Model Evaluation | 比較模型預測表現、機率校準及 Cold-start 表現。 | Pending |
| T8 | Model Export | 以完整正式資料重新訓練選定模型並輸出版本化模型。 | Pending |
| T9 | Inference Interface | 提供幼兒資料、作答歷史與候選題目的答對機率預測介面。 | Pending |
| T10 | CLI & Pipeline Integration | 整合完整 ML Pipeline、執行指令及操作文件。 | Pending |

## 2. File Structure

```text
ml/
├── pyproject.toml                   # Package、CLI 入口與 pytest 設定
├── README.md                        # 進度、結構與操作
├── src/adaptive_ml/
│   ├── __init__.py                  # Package 初始化
│   ├── cli.py                       # T1–T4 指令與產物發布
│   ├── data/
│   │   ├── __init__.py              # 資料處理套件
│   │   ├── ingest.py                # T1 原始 JSON 匯入及指紋
│   │   ├── synthetic.py             # T2 合成資料生成
│   │   └── validate.py              # T3 資料驗證及整場隔離
│   └── features/
│       ├── __init__.py              # T4 公開 API
│       ├── build.py                 # T4 共用特徵計算與歷史前綴
│       ├── dataset.py               # T4 產物對帳、版本防護及資料集
│       └── schema.py                # T4 欄位定義與有序 Feature Sets
└── tests/
    ├── conftest.py                  # 共用測試設定與 fixtures
    ├── test_cli.py                   # T1–T3 CLI 回歸
    ├── test_current_metadata.py      # T1–T3 當前 metadata 相容性
    ├── test_feature_dataset.py      # T4 資料集、版本、CLI 與離線對照
    ├── test_features.py             # T4 schema、特徵計算與歷史隔離
    ├── test_ingest.py                # T1 匯入契約
    ├── test_policy_compatibility.py  # T3 政策相容性
    ├── test_synthetic.py             # T2 合成資料契約
    ├── test_validate.py              # T3 驗證規則
    └── fixtures/metadata/            # 回歸測試專用的固定 metadata
        └── prototype-0.3.3/          # 此版本的題庫、出題表與快照說明
```

## 3. Usage & Acceptance

以下指令使用 Windows PowerShell，從 Repository Root 執行。

### 3.1 Environment Setup

環境需求為 Python 3.11+ 與 pip。以下安裝方式擇一即可，`[dev]` 額外安裝測試依賴。

```powershell
python -m pip install -e ./ml

# 開發及測試安裝
python -m pip install -e "./ml[dev]"

```

### 3.2 CLI Reference

| 指令格式（中括號表示選填） | 用途及參數 |
|---|---|
| `adaptive-ml generate --children N --seed SEED --out DIR [--bank BANK] [--plans PLANS] [--app-version VERSION] [--anomaly NAME \| --all-anomalies]` | 指定人數與種子生成 Round 1 合成資料。App 版本預設為 `0.1.0`。可重複指定異常案例或產生全部案例，案例名稱見 `generate --help`。 |
| `adaptive-ml ingest --input FILE --source-kind KIND --out DIR [--format FORMAT] [--session-id ID] [--manifest FILE]` | 攤平 Firebase JSON 並記錄來源。`--input` 可重複。單一輸入可指定場次 ID 或附 manifest。格式可選 `auto`（預設）、`root`、`sessions`、`single`。 |
| `adaptive-ml validate --input RAW_DIR --out DIR [--bank BANK] [--plans PLANS \| --no-plans] [--long-rt-seconds SECONDS]` | 驗證 ingest 產物並輸出品質報告。可重複指定 bank 或 plans。長反應時間警示門檻預設為 60 秒。 |
| `adaptive-ml features --input CLEAN_DIR --source-kind KIND --out DIR` | 讀取 validate 產物，為符合資格的 Round 1 作答建立逐題答前特徵。 |

- `--source-kind`：`fixture`、`synthetic` 或 `real`。
- `generate`、`validate` 預設使用 `content/question_bank.json` 與 `web/src/setup/question-plans.json`，自動取得題庫版本。
- `--bank`、`--plans` 可覆寫預設路徑，兩份 metadata 的版本必須相符；`validate --no-plans` 可略過出題表比對。覆寫模式不作為一般正式研究流程。
- 所有 `--out` 皆須指定尚未存在的目錄。

完整參數：

```powershell
adaptive-ml generate --help
adaptive-ml ingest --help
adaptive-ml validate --help
adaptive-ml features --help
```

### 3.3 Synthetic Data Pipeline

生成 140 位虛構幼兒的測試資料。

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

adaptive-ml features --input "$run/clean" --source-kind synthetic --out "$run/features"
if ($LASTEXITCODE -ne 0) { throw "features failed" }
```

合成資料僅供工程測試，不納入正式研究。

### 3.4 Real Data Pipeline

將經研究團隊確認、授權的 Firebase JSON 匯出檔放在 `data/raw/round1.json`。

```powershell
$run = "data/processed/real/run-" + [guid]::NewGuid().ToString("N")

adaptive-ml ingest --source-kind real --format root `
    --input data/raw/round1.json --out "$run/raw"
if ($LASTEXITCODE -ne 0) { throw "ingest failed" }

adaptive-ml validate --input "$run/raw" --out "$run/clean"
if ($LASTEXITCODE -ne 0) { throw "validate failed" }

adaptive-ml features --input "$run/clean" --source-kind real --out "$run/features"
if ($LASTEXITCODE -ne 0) { throw "features failed" }
```

正式流程只接受當前題庫及出題表，特徵僅使用 `eligible_formal_round1` 的場次。單場匯出須提供可信的 `--session-id`。禁止將 `data/raw/` 與 `data/processed/` 的研究資料提交至 Git。

各階段產物依序寫入 `data/processed/real/run-<GUID>/` 下的 `raw/`、`clean/` 與 `features/`。

### 3.5 Automated Tests

T4 最近一次完整測試結果為 **168 passed**。

```powershell
python -m pytest -q ml -p no:cacheprovider
```

若 Windows 出現 pytest 暫存目錄或 cache 權限錯誤，可改用：

```powershell
$testDir = Join-Path $env:TEMP ("adaptive-ml-test-" + [guid]::NewGuid().ToString("N"))
python -m pytest -q ml --basetemp "$testDir" -p no:cacheprovider
```

### 3.6 Manual Acceptance

在同一個 PowerShell 視窗完成 3.3 後，沿用該次的 `$run` 檢查產物。

| 階段 | 主要輸出（相對於 `$run`） |
|---|---|
| Generate | `generated/round1.json` 為合成輸入，`generated/round1.manifest.json` 記錄生成參數與版本。 |
| Ingest | `raw/raw_responses.jsonl` 為逐題資料，`raw/session_index.jsonl` 為場次索引，`raw/ingestion_summary.json` 彙整匯入結果。 |
| Validate | `clean/cleaned.jsonl` 與 `clean/sessions.jsonl` 提供作答與場次資料，`clean/quality_report.json` 彙整品質及資格統計。 |
| Features | `features/features.jsonl` 為逐題特徵，`features/feature_schema.json` 定義欄位與特徵集，`features/feature_report.json` 彙整列數與標籤。 |

```powershell
Get-Content "$run/generated/round1.manifest.json" -Raw
Get-Content "$run/raw/ingestion_summary.json" -Raw
Get-Content "$run/clean/quality_report.json" -Raw
Get-Content "$run/features/feature_report.json" -Raw
$schema = Get-Content "$run/features/feature_schema.json" -Raw | ConvertFrom-Json
$schema | Select-Object static_feature_count, historical_feature_count
$schema.feature_sets.optimized.feature_count
$rows = @(Get-Content "$run/features/features.jsonl" | ForEach-Object { $_ | ConvertFrom-Json })
$rows.Count
$rows | ForEach-Object { $_.features } | Group-Object history_count | Select-Object Name, Count
foreach ($field in $schema.nullable_fields) {
    [pscustomobject]@{ Field = $field; NullCount = @($rows | Where-Object { $null -eq $_.features.$field }).Count }
}
```

下表為最近一次固定 Synthetic Acceptance Dataset（140 人、seed 42、題庫 `prototype-0.4.1`）的驗收基準。其他資料集的筆數、標籤與歷史分布依實際輸入而異。

| 驗收項目 | 預期結果 |
|---|---|
| Valid Children | 140 |
| Valid Sessions | 140 |
| Valid Responses | 1,400 |
| Correct Responses | 791 |
| Incorrect Responses | 609 |
| Feature Rows | 1,400 |
| Static Features | 10 |
| Historical Features | 5 |
| Optimized Features | 15 |
| `history_count` | 0–9 各 140 筆 |
| 四個 Historical Aggregate Features | 各 140 筆 null |
| Rejected Sessions | 0 |
| Pending Sessions | 0 |
| Formal Eligible Sessions | 0 |

## 4. Version Information

| Item | Value |
|---|---|
| Current Milestone | M2 — Checkpoint A |
| Completed Tasks | T1–T4 |
| Latest Accepted Bank Version | prototype-0.4.1 |
| Validation Policy Version | m1-v2 |
| Feature Schema Version | m2-v1 |
| Static Feature Count | 10 |
| Optimized Feature Count | 15 |
| Automated Tests | 168 passed |
| Last Updated | 2026-12-03 |

詳細規格與歷次驗收見 [Implementation Plan](../docs/ml/IMPLEMENTATION_PLAN.md)、[Data Schema](../docs/ml/DATA_SCHEMA.md)、[Validation Policy](../docs/ml/VALIDATION_POLICY.md) 與 [Development Progress](../docs/ml/DEVELOPMENT_PROGRESS.md)。
