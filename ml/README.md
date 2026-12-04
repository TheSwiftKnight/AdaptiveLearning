# Adaptive Learning — ML Pipeline

這個 Python 套件將 Round 1 的 Firebase 作答匯出轉為模型可用的資料。你可以先用合成資料練習從匯入到交叉驗證分組的完整流程，再依研究團隊確認的資料來源處理正式匯出。

## 1. Development Status

| Task ID | Task Name | Description | Status |
|---|---|---|---|
| T1 | Data Ingestion | 將 Firebase JSON 匯出轉為一列一筆的作答資料，並記錄匯入來源。 | 已完成 |
| T2 | Synthetic Data Generation | 依題庫與出題計畫模擬幼兒作答，供開發與功能驗證。 | 已完成 |
| T3 | Data Validation & Cleaning | 核對題庫版本、作答欄位與正誤，將異常場次隔離。 | 已完成 |
| T4 | Feature Engineering | 根據幼兒資訊、題目特徵及先前作答紀錄建立模型輸入特徵，避免使用作答當下還不知道的資訊。 | 已完成 |
| T5 | GroupKFold Splitting | 依幼兒 ID 建立六種模型共用的五折交叉驗證分組，同一位幼兒的資料在每折都只會落在訓練集或測試集其中一側。 | 已完成 |
| T6 | Model Training | 建立共用訓練流程，並分階段實作六種模型來預測幼兒答對題目的機率。 | In Progress |
| T7 | Model Evaluation | 比較模型的預測表現、預測機率與實際答對率是否一致，以及作答歷史有限時的表現。 | Pending |
| T8 | Model Export | 用完整正式資料重新訓練選定模型，保存模型與版本資訊。 | Pending |
| T9 | Inference Interface | 根據幼兒資訊、先前作答與候選題目，提供逐題答對機率。 | Pending |
| T10 | CLI & Pipeline Integration | 串接資料處理、訓練和評估指令，提供完整操作指南。 | Pending |

T6 進行中。公開 CLI 可執行三種模型的工程訓練（3 / 6）。完整六模型研究比較及 T7 評估仍待完成。

| Checkpoint | 內容 | 狀態 |
|---|---|---|
| A — Shared Training Infrastructure | 共用訓練框架，負責讀取分折、產生測試集預測、保存並重新載入模型。 | Completed |
| B — Baseline Models | Per-level Mean（PASS）、Logistic Regression（PASS）、Random Forest（PASS） | Implementation Completed。Engineering Acceptance 與 Local Model Training Acceptance 均為 PASS。 |
| C — XGBoost Models | Static XGBoost、Optimized XGBoost | Pending / Next |
| D | Per-level IRT | Pending |

## 2. File Structure

```text
ml/
├── pyproject.toml                    # Python 套件依賴、CLI 入口及測試設定
├── README.md                         # 開發進度、程式架構與操作指南
├── configs/
│   ├── training_full.json            # 完整規模的模型訓練設定
│   └── training_smoke.json           # 小規模的快速訓練驗證設定
├── src/adaptive_ml/
│   ├── __init__.py
│   ├── cli.py                        # 解析命令列參數並執行各階段程式
│   ├── data/
│   │   ├── __init__.py
│   │   ├── ingest.py                 # 將 Firebase JSON 轉為逐題作答資料並記錄來源
│   │   ├── metadata.py               # 定位目前使用的題庫與出題計畫
│   │   ├── split.py                  # 依幼兒分組，建立及讀取交叉驗證切分結果
│   │   ├── synthetic.py              # 生成虛構幼兒的作答紀錄和異常範例
│   │   └── validate.py               # 核對作答欄位、題目與正誤，隔離異常場次
│   ├── features/
│   │   ├── __init__.py
│   │   ├── artifacts.py              # 讀取特徵資料集並驗證欄位、筆數和版本
│   │   ├── build.py                  # 根據幼兒、題目與先前作答計算特徵
│   │   ├── dataset.py                # 將符合條件的作答轉成逐題特徵和正誤標籤
│   │   └── schema.py                 # 定義特徵名稱、型別、順序及特徵集合
│   └── models/
│       ├── __init__.py
│       ├── artifacts.py              # 保存訓練結果、核對檔案完整性並重載模型
│       ├── config.py                 # 讀取訓練設定並檢查資料是否符合用途
│       ├── inputs.py                 # 建立特徵矩陣與標籤，檢查預測機率
│       ├── mean.py                   # 根據各難度的訓練答對比例預測答對機率
│       ├── sklearn_models.py         # 訓練 LR 和 RF，管理補值、標準化及模型重載
│       ├── registry.py               # 記錄各模型使用的輸入格式與可用狀態
│       └── train.py                  # 依交叉驗證分組訓練模型並保存測試集預測
└── tests/
    ├── conftest.py                   # 提供共用題庫、出題計畫與作答測試資料
    ├── test_cli.py                   # 測試生成、匯入及驗證指令如何傳遞和檢查資料
    ├── test_current_metadata.py      # 測試預設題庫與出題計畫的定位、版本及題型檢查
    ├── test_feature_dataset.py       # 測試特徵資料集建立、場次資格和輸入版本檢查
    ├── test_features.py              # 測試特徵計算與是否誤用當題或後續作答
    ├── test_ingest.py                # 測試不同 Firebase JSON 格式的匯入
    ├── test_mean.py                  # 核對分關答對率、平滑及缺關時的處理
    ├── test_sklearn_models.py        # 核對 LR／RF 前處理、訓練、重載及測試資料隔離
    ├── test_policy_compatibility.py  # 測試各版驗證規則如何處理舊資料與異常場次
    ├── test_split.py                 # 測試依幼兒切分、折間覆蓋及重跑結果
    ├── test_synthetic.py             # 測試合成資料及異常案例的生成
    ├── test_training.py              # 測試共用訓練流程及每筆作答是否都有測試集預測
    ├── test_training_artifacts.py    # 測試模型保存、重載及檔案完整性
    ├── test_training_cli.py          # 測試訓練指令、錯誤處理及輸出目錄保護
    ├── test_training_config.py       # 測試訓練設定及研究資料資格檢查
    ├── test_validate.py              # 測試欄位與作答驗證、異常場次隔離
    ├── training_support.py           # 提供測試專用模型及資料建立函式
    └── fixtures/metadata/            # 保存歷史題庫與出題計畫，供回歸測試使用
```

## 3. Usage & Acceptance

所有指令都從儲存庫根目錄用 Windows PowerShell 執行。請先完成 3.1。3.6 可沿用 3.3 的 `$run`，3.7 說明如何驗證及沿用既有的合成資料。

### 3.1 Environment Setup

需要 Python 3.11+ 和 pip。執行下列其中一種安裝方式即可。安裝完成後，`adaptive-ml --help` 應列出可用的子指令。

一般使用安裝 CLI 及執行所需的依賴。

```powershell
python -m pip install -e ./ml
```

開發與測試另安裝 pytest。

```powershell
python -m pip install -e "./ml[dev]"
python -m pip check
python -c "import numpy, sklearn, joblib; print(numpy.__version__, sklearn.__version__, joblib.__version__)"
```

NumPy（`>=2.1.3,<3`）負責建立和處理訓練用的數值陣列。scikit-learn 固定為 `1.8.0`，用於 GroupKFold 及 LR／RF pipeline。joblib（`>=1.5.3,<2`）保存和載入這兩種 pipeline。

### 3.2 CLI Reference

安裝完成後可用 `adaptive-ml <指令> --help` 查詢完整參數。後續兩節提供可直接執行的命令。每個指令都需要 `--out` 指定新的輸出目錄。

| 指令 | 用途 | 輸入與重點參數 | 輸出 |
|---|---|---|---|
| `generate` | 建立 Round 1 合成測試資料。 | 題庫及出題計畫。以 `--children` 指定人數、`--seed` 固定隨機種子。用 `--anomaly` 或 `--all-anomalies` 生成異常案例。 | `round1.json` 和記錄生成設定的 `round1.manifest.json`。 |
| `ingest` | 讀入 Firebase JSON 並攤平成逐題作答。 | `--input` 可指定多個檔案，各檔重複寫一次參數。必須標示 `--source-kind`。`--format` 預設為 `auto`，也可指定 `root`、`sessions` 或 `single`。 | 逐題作答 `raw_responses.jsonl`、場次索引與匯入摘要。 |
| `validate` | 檢查欄位、題目、正誤及場次資格。 | `--input` 指向匯入目錄。`--long-rt-seconds` 可調整長反應時間的警示門檻，預設 60 秒。 | 通過驗證的作答 `cleaned.jsonl`、場次與異常記錄，以及 `quality_report.json`。 |
| `features` | 為合格的 Round 1 作答建立模型輸入，歷史特徵只使用該題之前的作答。 | `--input` 指向驗證目錄，`--source-kind` 必須與匯入時一致。 | `features.jsonl`、特徵欄位定義及統計報告。 |
| `split` | 依幼兒劃分各折的訓練集和測試集。 | `--input` 指向特徵目錄。`--mode formal` 為預設，固定五折且至少要有五位幼兒。`--mode smoke` 供小樣本試跑，可用 `--n-splits` 指定 2–5 折，幼兒數不足時會縮減折數，至少需要兩位幼兒。 | 幼兒及作答的測試折對照表，以及 `split_report.json`。 |
| `train` | 沿用已建立的分組做交叉驗證訓練。 | `--input` 和 `--folds` 須指向同一次特徵資料集及其分折，並提供 `--config` 和 `--purpose engineering` 或 `--purpose research`。可用 `--models` 選擇設定中的模型。 | 各折模型、OOF 預測與訓練報告。Checkpoint B 請用 `--models` 指定已實作的三種模型或其子集。 |

- `--source-kind` 可用 `synthetic`（合成資料）、`real`（實際匯出）或 `fixture`（固定測試樣本）。`ingest` 的 `--manifest` 和 `--session-id` 只可搭配單一輸入。
- `generate` 與 `validate` 預設使用 `content/question_bank.json` 和 `web/src/setup/question-plans.json`。工程測試可用 `--bank`、`--plans` 各指定一份檔案，兩者的題庫版本須一致。`validate --no-plans` 可略過出題計畫比對。

### 3.3 Synthetic Data Pipeline

安裝 CLI 後，執行以下流程即可依目前題庫與出題計畫，模擬 140 位幼兒各回答 10 題，共 1,400 筆作答。固定 seed 42 讓相同版本的程式、題庫與出題計畫能重建可比較的資料。合成資料僅供開發與功能驗證，正式研究使用 3.4 的授權匯出資料。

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

adaptive-ml split --input "$run/features" --out "$run/folds"
if ($LASTEXITCODE -ne 0) { throw "split failed" }
```

成功時，`$run` 下會有五個目錄。每一階段把輸出交給下一階段，最後產生五折的分組結果。筆數和分組可依 3.6 核對。

| 目錄 | 內容與下一步 |
|---|---|
| `generated/` | 原始合成 JSON 及其 manifest，供匯入。 |
| `raw/` | 匯入後的逐題作答、場次索引和摘要，供驗證。 |
| `clean/` | 通過驗證的作答、場次紀錄和品質報告，供建立特徵。 |
| `features/` | 逐題模型輸入特徵和正誤標籤，供交叉驗證分組。 |
| `folds/` | 幼兒與作答的測試折對照表。後續訓練會和 `features/` 一併讀取。 |

### 3.4 Real Data Pipeline

先取得研究團隊授權的 Round 1 Firebase JSON 匯出，由團隊確認資料來源、研究資格，以及本次應使用的正式題庫與出題計畫。下列範例以完整資料庫匯出 `data/raw/round1.json` 為輸入，直接從 `ingest` 開始。單場匯出請改用 `--format single` 並提供可信的 `--session-id`。

```powershell
$realRun = "data/processed/real/run-" + [guid]::NewGuid().ToString("N")

adaptive-ml ingest --source-kind real --format root `
    --input data/raw/round1.json --out "$realRun/raw"
if ($LASTEXITCODE -ne 0) { throw "ingest failed" }

adaptive-ml validate --input "$realRun/raw" --out "$realRun/clean"
if ($LASTEXITCODE -ne 0) { throw "validate failed" }

adaptive-ml features --input "$realRun/clean" --source-kind real --out "$realRun/features"
if ($LASTEXITCODE -ne 0) { throw "features failed" }

adaptive-ml split --input "$realRun/features" --out "$realRun/folds" --mode formal
if ($LASTEXITCODE -ne 0) { throw "split failed" }
```

成功時，`$realRun` 下會依序產生 `raw/`、`clean/`、`features/` 和 `folds/`。先查看 `clean/quality_report.json` 的拒絕、待確認及資格統計，再核對特徵報告與切分報告。只有標記 `eligible_formal_round1` 且與目前題庫及出題計畫相符的場次會納入正式特徵。筆數以實際資料為準。`data/raw/` 和 `data/processed/` 內的正式研究資料不得提交至 Git。

### 3.5 Automated Tests

完成 3.1 後，從根目錄執行整套 ML 回歸測試。命令先建立系統暫存父目錄，pytest 再於其中建立 `all`。成功時摘要只列 passed，且結束代碼為 0。實測結果見 [Development Progress](../docs/ml/DEVELOPMENT_PROGRESS.md#m3--t6-checkpoint-b)。

```powershell
$testDir = Join-Path ([System.IO.Path]::GetTempPath()) (
    "adaptive-ml-checkpoint-b-" + [guid]::NewGuid().ToString("N")
)
New-Item -ItemType Directory -Path $testDir -ErrorAction Stop | Out-Null
python -m pytest ml -q -p no:cacheprovider --basetemp "$testDir/all"
if ($LASTEXITCODE -ne 0) { throw "ML regression failed" }
```

<a id="36-manual-acceptance"></a>

### 3.6 T1–T5 Manual Acceptance

先完成 3.3，在同一個 PowerShell 工作階段沿用該次的 `$run`。下列固定數值與 Fingerprint 只適用於 `prototype-0.4.2`、140 位合成幼兒、seed 42 的驗收批次。

#### Generate & Ingest

確認生成資料使用正確的題庫版本、種子和人數，並成功匯入 140 場、1,400 筆作答。`responses_skipped` 應為 0，`input_failed` 應為 `False`。

```powershell
$manifest = Get-Content "$run/generated/round1.manifest.json" -Raw | ConvertFrom-Json
$manifest | Format-List bank_version, seed, n_children

$ingestion = Get-Content "$run/raw/ingestion_summary.json" -Raw | ConvertFrom-Json
$ingestion | Format-List sessions_read, responses_read, responses_skipped, input_failed
```

#### Validate

確認題庫版本、題目資訊、正誤欄位與場次通過檢查。預期為 140 位有效幼兒、140 場有效場次、1,400 筆有效作答（791 對、609 錯）。拒絕、待確認及具正式研究資格的場次皆為 0。

```powershell
$quality = Get-Content "$run/clean/quality_report.json" -Raw | ConvertFrom-Json
$quality.bank_fingerprints | Format-List
$quality.children | Format-List valid
$quality.sessions | Format-List valid, rejected, pending
$quality.responses | Format-List valid, correct, incorrect
$quality.formal_round1_eligible_sessions
```

#### Features

確認每筆作答都有特徵，共 1,400 列。Static 有 10 個特徵，Optimized 加上 5 個歷史特徵後共有 15 個。`history_count` 表示該題之前已作答的題數，0–9 應各有 140 筆。每位幼兒第一題的 `history_count` 是 0，且四個歷史彙總欄位都應為 `null`，因此各欄有 140 筆 `null`。

```powershell
$featureReport = Get-Content "$run/features/feature_report.json" -Raw | ConvertFrom-Json
$schema = Get-Content "$run/features/feature_schema.json" -Raw | ConvertFrom-Json
$featureReport.feature_row_count
$featureReport.feature_set_dimensions | Format-List
$schema.historical_feature_count
$featureReport.history_count_distribution | Format-List
$featureReport.missing_feature_counts | Format-List

$rows = @(Get-Content "$run/features/features.jsonl" | ForEach-Object { $_ | ConvertFrom-Json })
$firstRows = @($rows | Where-Object { $_.seq_num -eq 1 })
$firstRows.Count
$firstRows | ForEach-Object { $_.features } | Group-Object history_count | Format-Table Name, Count
$firstQuestionNullCounts = foreach ($field in $schema.nullable_fields) {
    [pscustomobject]@{
        Field = $field
        FirstQuestionNullCount = @($firstRows | Where-Object { $null -eq $_.features.$field }).Count
    }
}
$firstQuestionNullCounts | Format-Table -AutoSize
```

#### Split

讀取 3.3 產生的切分報告。預期有 140 筆幼兒對照、1,400 筆作答對照和五折。每折訓練集為 112 位幼兒、1,120 筆作答，測試集為 28 位幼兒、280 筆作答。每折的幼兒與作答重疊數都應為 0，`integrity_checks` 全為 `true`，包含每筆作答恰好被分到一個測試折。

```powershell
$splitReport = Get-Content "$run/folds/split_report.json" -Raw | ConvertFrom-Json
$splitReport.dataset_summary | Format-List
$splitReport.split_configuration.actual_n_splits
$splitReport.folds | Format-Table fold_id, train_child_count, test_child_count, `
    train_response_count, test_response_count, child_overlap_count, response_overlap_count
$splitReport.integrity_checks | Format-List
```

#### Fingerprints

Fingerprint 是根據資料內容計算的雜湊值，用來確認重新生成的特徵資料與分組結果是否和先前驗收一致。讀取本次的兩個指紋並核對下表。

```powershell
(Get-Content "$run/features/feature_report.json" -Raw | ConvertFrom-Json).feature_dataset_fingerprint
(Get-Content "$run/folds/split_report.json" -Raw | ConvertFrom-Json).fingerprints.split_fingerprint
```

| 驗收項目 | 預期 Fingerprint |
|---|---|
| Feature Dataset | `67949c3f5917fe7a0f2bea25f3bbad23280c04b5ac97ec8b65d88b676a442616` |
| Split | `3a6942dece4d2e880e37ecacc294a1747781bf23bab9d8f193f324023349bb14` |

歷次驗收指紋見 [Development Progress](../docs/ml/DEVELOPMENT_PROGRESS.md#指紋與產物版本)。

#### Optional Reproducibility Check

若要單獨確認 T5 切分可重現，可用同一份特徵重跑至新目錄。三個指紋（幼兒分組、作答分組、整份切分）應分別一致，因此 `Compare-Object` 預期沒有輸出。

```powershell
$repeatFolds = "$run/folds-recheck-" + [guid]::NewGuid().ToString("N")
adaptive-ml split --input "$run/features" --out "$repeatFolds"
if ($LASTEXITCODE -ne 0) { throw "split failed" }

$originalFolds = Get-Content "$run/folds/split_report.json" -Raw | ConvertFrom-Json
$repeatedFolds = Get-Content "$repeatFolds/split_report.json" -Raw | ConvertFrom-Json
Compare-Object $originalFolds.fingerprints.PSObject.Properties $repeatedFolds.fingerprints.PSObject.Properties -Property Name, Value
```

<a id="37-t6-checkpoint-a-驗收"></a>

### 3.7 T6 Model Training Acceptance

#### 核對輸入

完成 3.1 後，優先核對既有的 T4 `features/` 和 T5 `folds/`。`load_splits` 會驗證檔案及指紋。這組 140 人合成資料應輸出 `140 1400`。若資料缺少、無法讀取或驗證失敗，依 3.3 用新路徑重建 T1–T5，沿用該節建立的 `$run`。

```powershell
$run = "data/processed/synthetic/manual_test_v042_140"
python -c "import sys; from adaptive_ml.data.split import load_splits; r = load_splits(sys.argv[1], sys.argv[2]).report['dataset_summary']; print(r['child_count'], r['response_count'])" "$run/features" "$run/folds"
```

#### 三模型 Full-budget Engineering Run

用已核對的 T4/T5 資料訓練三個模型。每種模型預期有五折。若預設輸出已存在，以下命令會改用新的目錄。`--models` 必須明列可用模型。設定檔預設列出六種模型，省略 `--models` 時 CLI 會拒絕尚未實作的模型。

```powershell
$models = @("per_level_mean", "logistic_regression", "random_forest")
$t6Inputs = @("--input", "$run/features", "--folds", "$run/folds",
    "--config", "ml/configs/training_full.json")
$out = "$run/models-baseline"
if (Test-Path -LiteralPath $out) {
    $out = "$out-" + [guid]::NewGuid().ToString("N")
}
adaptive-ml train @t6Inputs --purpose engineering --models @models --out "$out"
if ($LASTEXITCODE -ne 0) { throw "Checkpoint B training failed" }
```

#### 核對模型與逐題預測

用剛完成的 `$out` 檢查模型檔案及報告。每模型應有五份 fold manifest、五份模型和 1,400 筆 OOF（Out-of-Fold）預測，合計 15 份模型及 4,200 筆預測。每筆預測來自該幼兒所屬測試折的模型，訓練時未使用該幼兒。T7 將以同一組作答鍵對齊模型機率與真值。

```powershell
Get-ChildItem -LiteralPath $out
foreach ($model in $models) {
    $modelDir = Join-Path $out $model
    $foldCount = @(Get-ChildItem -LiteralPath $modelDir -Directory).Count
    $oofCount = (Get-Content "$modelDir/oof_predictions.jsonl" | Measure-Object -Line).Lines
    Write-Output "$model folds=$foldCount OOF=$oofCount"
    if ($foldCount -ne 5 -or $oofCount -ne 1400) { throw "Unexpected output count for $model" }
}
$report = Get-Content "$out/training_report.json" -Raw | ConvertFrom-Json
$report.run | Format-List
$report.integrity | Format-List
$report.inputs | Format-List bank_version, feature_dataset_fingerprint, split_fingerprint, formal_research_eligible
Get-Content "$out/per_level_mean/fold_0/parameters.json" -Raw
$report.folds.logistic_regression | ForEach-Object {
    $_.training_diagnostics | Format-List feature_dimension, classes, n_iter, convergence_status, `
        imputer_statistics, entirely_missing_training_features, scaler_mean, scaler_scale
}
$report.folds.random_forest | ForEach-Object {
    $_.training_diagnostics | Format-List feature_dimension, n_estimators, fold_seed, tree_depth_summary
}
```

`run` 應顯示 `completed`、`engineering`、`full`、`comparison_complete=false`、`test_only=false`。`integrity` 欄位應全為 `true`，合成資料的 `formal_research_eligible` 應為 `false`，兩個指紋應與 3.6 相符。Mean 應有五關機率及計數，LR 應在五折皆收斂並保存 15 個補值和標準化統計，RF 應每折 300 棵，seed 42–46。完整報告可用 `Get-Content "$out/training_report.json" -Raw` 讀取。

#### CLI 防護

使用同一組輸入及已完成的 `$out`。下列呼叫應各回傳 2。未實作模型、輸入內的輸出、研究申請應分別回報原因且路徑不存在。覆蓋測試應回報目錄已存在，且既有 manifest 雜湊相同。

```powershell
$tag = [guid]::NewGuid().ToString("N")
$blocked = "$run/not-implemented-$tag"
adaptive-ml train @t6Inputs --purpose engineering --models xgboost_static --out "$blocked"
if ($LASTEXITCODE -ne 2 -or (Test-Path -LiteralPath $blocked)) { throw "Availability guard failed" }

$before = (Get-FileHash "$out/manifest.json").Hash
adaptive-ml train @t6Inputs --purpose engineering --models @models --out "$out"
if ($LASTEXITCODE -ne 2 -or (Get-FileHash "$out/manifest.json").Hash -ne $before) { throw "Overwrite guard failed" }

foreach ($inputDir in @("$run/features", "$run/folds")) {
    $blocked = "$inputDir/forbidden-$tag"
    adaptive-ml train @t6Inputs --purpose engineering --models @models --out "$blocked"
    if ($LASTEXITCODE -ne 2 -or (Test-Path -LiteralPath $blocked)) { throw "Input protection failed" }
}

$blocked = "$run/research-$tag"
adaptive-ml train @t6Inputs --purpose research --out "$blocked"
if ($LASTEXITCODE -ne 2 -or (Test-Path -LiteralPath $blocked)) { throw "Research eligibility guard failed" }
```

使用合成資料時，research 會在資料資格檢查遭拒。完整六模型可用性另由自動測試以通過資料資格檢查的測試輸入驗證。

## 4. Version Information

| Item | Value |
|---|---|
| Current Milestone | M3 |
| Current Task | T6 Model Training — In Progress |
| Completed Tasks | T1–T5 |
| Pending Tasks | T7–T10 |
| Checkpoint A — Shared Training Infrastructure | Completed |
| Checkpoint B — Baseline Models | Implementation Completed |
| Checkpoint C — XGBoost Models | Pending / Next |
| Checkpoint D — Per-level IRT | Pending |
| Current Accepted Bank Version | `prototype-0.4.2` |
| Validation Policy | `m1-v2` |
| Feature Schema | `m2-v1` |
| Training Config Version | `t6-config-v2` |
| Training Artifact Version | `t6-artifacts-v1` |
| Static / Optimized Feature Count | 10 / 15 |
| Split Protocol | 五折 GroupKFold |
| Grouping Key | `child_id` |
| Implemented Formal Models | 3 / 6 |
| Checkpoint B Engineering Acceptance | PASS |
| Checkpoint B Codex Automated Tests | 379 passed，0 failed，0 skipped |
| Checkpoint B Local Model Training Acceptance | PASS（使用者提供的 full-budget Training Report） |
| Full-budget Training Artifacts | 15 個 fold models，4,200 筆 OOF predictions |
| Training Report Integrity Checks | 9 / 9 通過 |
| Input Semantic Fingerprints | 7 / 7 與 M2.1 驗收基準一致 |
| Training Purpose / Source | `engineering` / `synthetic`（`formal_research_eligible=false`） |
| Checkpoint B Local Manual Acceptance | Pending |
| 本機完整 pytest | Pending（待提供執行結果） |
| 本機 CLI Protection Tests | Pending（待提供執行結果） |
| 本機 Git Diff Review | Pending（待提供審查結果） |
| Checkpoint A CLI Manual Acceptance | Pending |
| Last Updated | 2026-12-04 |

後續 Checkpoint 更新時，請以檔案的實際用途和當前可執行的操作為準，同步更新測試基準和資料路徑。每個驗收步驟先交代目的，再列指令和預期結果。完整測試已涵蓋的子集可保留為選用指令。詳細規格與歷次開發驗收紀錄請見 [Implementation Plan](../docs/ml/IMPLEMENTATION_PLAN.md)、[Data Schema](../docs/ml/DATA_SCHEMA.md)、[Validation Policy](../docs/ml/VALIDATION_POLICY.md) 與 [Development Progress](../docs/ml/DEVELOPMENT_PROGRESS.md)。
