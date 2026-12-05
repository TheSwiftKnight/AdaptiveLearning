# Adaptive Learning — ML Pipeline

## 1. Development Status

| Task ID | Task Name | Description | Status |
|---|---|---|---|
| T1 | Data Ingestion | 將 Firebase JSON 匯出轉為一列一筆的作答資料，並記錄匯入來源。 | Completed |
| T2 | Synthetic Data Generation | 依題庫與出題計畫模擬幼兒作答，供開發與功能驗證。 | Completed |
| T3 | Data Validation & Cleaning | 核對題庫版本、作答欄位與正誤，將異常場次隔離。 | Completed |
| T4 | Feature Engineering | 根據幼兒資訊、題目特徵及先前作答紀錄建立模型輸入特徵，避免使用作答當下還不知道的資訊。 | Completed |
| T5 | GroupKFold Splitting | 依幼兒 ID 建立六種模型共用的五折交叉驗證分組，同一位幼兒的資料在每折都只會落在訓練集或測試集其中一側。 | Completed |
| T6 | Model Training | 建立共用訓練流程來預測幼兒答對題目的機率，已實作 6 / 6 種模型。 | Completed |
| T7 | Model Evaluation | 比較模型的預測表現、預測機率與實際答對率是否一致，以及作答歷史有限時的表現。 | Pending |
| T8 | Model Export | 用完整正式資料重新訓練選定模型，保存模型與版本資訊。 | Pending |
| T9 | Inference Interface | 根據幼兒資訊、先前作答與候選題目，提供逐題答對機率。 | Pending |
| T10 | CLI & Pipeline Integration | 串接資料處理、訓練和評估指令，提供完整操作指南。 | Pending |

| Checkpoint | Description | Status |
|---|---|---|
| A | 共用訓練框架、分折預測及模型保存與重載。 | Completed |
| B | Per-level Mean、Logistic Regression 和 Random Forest。 | Completed |
| C | Static XGBoost 和 Optimized XGBoost。 | Completed |
| D | Per-level IRT。 | Completed |
| M3.1 | 九宮格題庫相容性與歷史回歸。工程驗收及本機人工驗收均為 PASS，merge commit 與整合至 `model-opt` 待辦。 | In Progress |

## 2. File Structure

```text
ml/
├── pyproject.toml                    # Python 套件依賴、CLI 入口及測試設定
├── configs/
│   ├── training_full.json            # 完整規模的模型訓練設定
│   └── training_smoke.json           # 小規模的快速訓練驗證設定
├── src/adaptive_ml/
│   ├── __init__.py                   # 標示 adaptive_ml 套件入口
│   ├── cli.py                        # 解析命令列參數並執行各階段程式
│   ├── data/
│   │   ├── __init__.py               # 標示作答資料處理套件
│   │   ├── ingest.py                 # 將 Firebase JSON 轉為逐題作答資料並記錄來源
│   │   ├── metadata.py               # 定位目前使用的題庫與出題計畫
│   │   ├── split.py                  # 依幼兒分組，建立及讀取交叉驗證切分結果
│   │   ├── synthetic.py              # 生成虛構幼兒的作答紀錄和異常範例
│   │   └── validate.py               # 核對作答欄位、題目與正誤，隔離異常場次
│   ├── features/
│   │   ├── __init__.py               # 匯出特徵建立與欄位查詢介面
│   │   ├── artifacts.py              # 讀取特徵資料集並驗證欄位、筆數和版本
│   │   ├── build.py                  # 根據幼兒、題目與先前作答計算特徵
│   │   ├── dataset.py                # 將符合條件的作答轉成逐題特徵和正誤標籤
│   │   └── schema.py                 # 定義特徵名稱、型別、順序及特徵集合
│   └── models/
│       ├── __init__.py               # 標示模型訓練套件
│       ├── artifacts.py              # 保存訓練結果、核對檔案完整性並重載模型
│       ├── config.py                 # 讀取訓練設定並檢查資料是否符合用途
│       ├── inputs.py                 # 建立特徵矩陣與標籤，檢查預測機率
│       ├── irt.py                    # 校準五關難度並依同場答前歷史預測
│       ├── mean.py                   # 根據各難度的訓練答對比例預測答對機率
│       ├── sklearn_models.py         # 訓練 LR 和 RF，管理補值、標準化及模型重載
│       ├── registry.py               # 記錄各模型使用的輸入格式與可用狀態
│       ├── train.py                  # 依交叉驗證分組訓練模型並保存測試集預測
│       └── xgboost_models.py          # 執行兩版 XGBoost 的分組選輪、完整重訓與重載
└── tests/
    ├── conftest.py                   # 提供共用題庫、出題計畫與作答測試資料
    ├── fixtures/metadata/prototype-0.4.2/ # 歷史題庫、出題計畫與來源紀錄
    ├── test_bank_compatibility.py    # 核對新版工程資料及兩版的隔離行為
    ├── test_cli.py                   # 測試生成、匯入及驗證指令如何傳遞和檢查資料
    ├── test_current_metadata.py      # 測試預設題庫與出題計畫的定位、版本及題型檢查
    ├── test_feature_dataset.py       # 測試特徵資料集建立、場次資格和輸入版本檢查
    ├── test_features.py              # 測試特徵計算與是否誤用當題或後續作答
    ├── test_ingest.py                # 測試不同 Firebase JSON 格式的匯入
    ├── test_irt.py                   # 核對 IRT 校準、場次隔離、重載與 Python／TypeScript 一致性
    ├── test_mean.py                  # 核對各難度答對率、平滑及缺少某難度的訓練資料時的處理
    ├── test_sklearn_models.py        # 核對 LR／RF 前處理、訓練、重載及測試資料隔離
    ├── test_policy_compatibility.py  # 測試各版驗證規則如何處理舊資料與異常場次
    ├── test_split.py                 # 測試依幼兒切分、折間覆蓋及重跑結果
    ├── test_synthetic.py             # 測試合成資料及異常案例的生成
    ├── test_training.py              # 測試共用訓練流程及每筆作答是否都有測試集預測
    ├── test_training_artifacts.py    # 測試模型保存、重載及檔案完整性
    ├── test_training_cli.py          # 測試訓練指令、錯誤處理及輸出目錄保護
    ├── test_training_config.py       # 測試訓練設定及研究資料資格檢查
    ├── test_validate.py              # 測試欄位與作答驗證、異常場次隔離
    ├── test_xgboost_models.py        # 核對原生缺值處理、選輪、重訓、隔離與 JSON 重載
    └── training_support.py           # 提供測試專用模型及資料建立函式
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
```

兩種安裝方式都可用以下指令核對環境。

```powershell
adaptive-ml --help
python -m pip check
python -c "import numpy, scipy, sklearn, joblib, xgboost; print(numpy.__version__, scipy.__version__, sklearn.__version__, joblib.__version__, xgboost.__version__)"
```

預期 pip 回報相依性正常，NumPy 版本為 >=2.1.3、<3，SciPy 為 >=1.15.3、<2，scikit-learn 為 1.8.0，joblib 為 >=1.5.3、<2，XGBoost 為 3.2.0。XGBoost 和 IRT 訓練使用 CPU。

### 3.2 CLI Reference

安裝完成後可用 `adaptive-ml <指令> --help` 查詢完整參數。後續兩節提供可直接執行的命令。每個指令都需要 `--out` 指定新的輸出目錄。

| 指令 | 用途 | 輸入與重點參數 | 輸出 |
|---|---|---|---|
| `generate` | 建立 Round 1 合成測試資料。 | 題庫及出題計畫。以 `--children` 指定人數、`--seed` 固定隨機種子。用 `--anomaly` 或 `--all-anomalies` 生成異常案例。 | `round1.json` 和記錄生成設定的 `round1.manifest.json`。 |
| `ingest` | 讀入 Firebase JSON 並攤平成逐題作答。 | `--input` 可指定多個檔案，各檔重複寫一次參數。必須標示 `--source-kind`。`--format` 預設為 `auto`，也可指定 `root`、`sessions` 或 `single`。 | 逐題作答 `raw_responses.jsonl`、場次索引與匯入摘要。 |
| `validate` | 檢查欄位、題目、正誤及場次資格。 | `--input` 指向匯入目錄。`--long-rt-seconds` 可調整長反應時間的警示門檻，預設 60 秒。 | 通過驗證的作答 `cleaned.jsonl`、場次與異常記錄，以及 `quality_report.json`。 |
| `features` | 為合格的 Round 1 作答建立模型輸入，歷史特徵只使用該題之前的作答。 | `--input` 指向驗證目錄，`--source-kind` 必須與匯入時一致。 | `features.jsonl`、特徵欄位定義及統計報告。 |
| `split` | 依幼兒劃分各折的訓練集和測試集。 | `--input` 指向特徵目錄。`--mode formal` 為預設，固定五折且至少要有五位幼兒。`--mode smoke` 供小樣本試跑，可用 `--n-splits` 指定 2–5 折，幼兒數不足時會縮減折數，至少需要兩位幼兒。 | 幼兒及作答的測試折對照表，以及 `split_report.json`。 |
| `train` | 沿用已建立的分組做交叉驗證訓練。 | `--input` 和 `--folds` 須指向同一次特徵資料集及其分折，並提供 `--config` 和 `--purpose engineering` 或 `--purpose research`。預設執行設定檔中的全部模型，可用 `--models` 指定子集。 | 各折模型、OOF 預測與訓練報告。 |

- `--source-kind` 可用 `synthetic`（合成資料）、`real`（實際匯出）或 `fixture`（固定測試樣本）。`ingest` 的 `--manifest` 和 `--session-id` 只可搭配單一輸入。
- `generate` 與 `validate` 預設使用 `content/question_bank.json` 和 `web/src/setup/question-plans.json`。工程測試可用 `--bank`、`--plans` 各指定一份檔案，兩者的題庫版本須一致。`validate --no-plans` 可略過出題計畫比對。
- 可用模型為 `per_level_mean`、`logistic_regression`、`random_forest`、`xgboost_static`、`xgboost_optimized`、`per_level_irt`。`research` 要求符合資格的當前真實資料、正式五折、完整預算與全六模型。

### 3.3 Synthetic Data Pipeline

使用已安裝的 CLI 和 `prototype-0.5.0` 預設題庫，以 seed 42 生成 140 位幼兒的作答，再依序匯入、驗證、建立特徵及分折。合成資料僅供工程驗收。

```powershell
$run = Join-Path $env:TEMP ("m31-manual-" + [guid]::NewGuid().ToString("N"))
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

預期在 `$run` 下依序產生 `generated/`、`raw/`、`clean/`、`features/`、`folds/`。依 3.6 核對筆數與分折。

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

安裝 3.1 的開發依賴後，從根目錄執行完整 ML 回歸測試。IRT 跨語言測試需要 PATH 上可執行 TypeScript 的 Node.js（本次使用 22.22.2）。

```powershell
$testDir = Join-Path ([System.IO.Path]::GetTempPath()) (
    "adaptive-ml-tests-" + [guid]::NewGuid().ToString("N")
)
New-Item -ItemType Directory -Path $testDir -ErrorAction Stop | Out-Null
python -m pytest ml -q -p no:cacheprovider --basetemp "$testDir/all"
if ($LASTEXITCODE -ne 0) { throw "ML regression failed" }
```

預期摘要為 `480 passed`，結束代碼為 0。驗收後，在同一個 PowerShell 工作階段清除本次測試目錄。

```powershell
$cleanup = Get-Item -LiteralPath $testDir -ErrorAction Stop
if ($cleanup.Parent.FullName -eq (Get-Item ([IO.Path]::GetTempPath())).FullName.TrimEnd('\') -and
    $cleanup.Name -match '^adaptive-ml-tests-[0-9a-f]{32}$') {
    Remove-Item -LiteralPath $cleanup.FullName -Recurse -Force
}
```

<a id="36-manual-acceptance"></a>

### 3.6 T1–T5 Manual Acceptance

先完成 3.3，在同一個 PowerShell 工作階段沿用該次的 `$run`。下列固定數值與 Fingerprint 只適用於 `prototype-0.5.0`、140 位合成幼兒、seed 42 的驗收批次。

#### Generate & Ingest

**驗收目的**　核對生成設定及匯入完整性。

```powershell
$manifest = Get-Content "$run/generated/round1.manifest.json" -Raw | ConvertFrom-Json
$manifest | Format-List bank_version, seed, n_children
$ingestion = Get-Content "$run/raw/ingestion_summary.json" -Raw | ConvertFrom-Json
$ingestion | Format-List sessions_read, responses_read, responses_skipped, input_failed
```

**預期結果**　題庫 prototype-0.5.0、seed 42、140 位幼兒。讀入 140 場、1,400 筆作答，responses_skipped 為 0，input_failed 為 False。

#### Validate

**驗收目的**　核對場次資格及作答正誤。

```powershell
$quality = Get-Content "$run/clean/quality_report.json" -Raw | ConvertFrom-Json
$quality.bank_fingerprints | Format-List
$quality.children | Format-List valid
$quality.sessions | Format-List valid, rejected, pending
$quality.responses | Format-List valid, correct, incorrect
$quality.formal_round1_eligible_sessions
```

**預期結果**　有效幼兒 140 位、場次 140 場、作答 1,400 筆（787 對、613 錯）。拒絕、待確認、正式研究合格場次皆為 0。

#### Features

**驗收目的**　核對特徵維度與首題歷史欄位。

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

**預期結果**　共 1,400 列，Static 10 欄、Optimized 15 欄，含 5 個歷史特徵。`n_options` 固定為 9，`type_hybrid` 固定為 0。history_count 0–9 各有 140 筆。140 筆首題的 history_count 皆為 0，四個歷史彙總欄位各有 140 筆 null，全部出現在首題。

#### Split

**驗收目的**　核對五折的資料量及幼兒隔離。

```powershell
$splitReport = Get-Content "$run/folds/split_report.json" -Raw | ConvertFrom-Json
$splitReport.dataset_summary | Format-List
$splitReport.split_configuration.actual_n_splits
$splitReport.folds | Format-Table fold_id, train_child_count, test_child_count, `
    train_response_count, test_response_count, child_overlap_count, response_overlap_count
$splitReport.integrity_checks | Format-List
```

**預期結果**　共 140 筆幼兒對照、1,400 筆作答對照。每折訓練 112 人／1,120 筆，測試 28 人／280 筆。幼兒及作答重疊數均為 0，所有 integrity_checks 皆為 true，每筆作答恰好進入一個測試折。

#### Fingerprints

**驗收目的**　核對特徵資料與分折的內容指紋。

```powershell
(Get-Content "$run/features/feature_report.json" -Raw | ConvertFrom-Json).feature_dataset_fingerprint
(Get-Content "$run/folds/split_report.json" -Raw | ConvertFrom-Json).fingerprints.split_fingerprint
```

**預期結果**　兩個值應與下表一致。

| 驗收項目 | 預期 Fingerprint |
|---|---|
| Feature Dataset | `f04b8e3562fb5bb457f239c47d97dd06af5fb5921e609a5251a81cf284528bbc` |
| Split | `499bc82c052460cd578286c3c3b0c6bc3e4f897b5dfd62c5a63a3c52e33be567` |

#### Optional Reproducibility Check

**驗收目的**　使用同一份特徵重新分折，檢查可重現性。

```powershell
$repeatFolds = "$run/folds-recheck-" + [guid]::NewGuid().ToString("N")
adaptive-ml split --input "$run/features" --out "$repeatFolds"
if ($LASTEXITCODE -ne 0) { throw "split failed" }
$originalFolds = Get-Content "$run/folds/split_report.json" -Raw | ConvertFrom-Json
$repeatedFolds = Get-Content "$repeatFolds/split_report.json" -Raw | ConvertFrom-Json
Compare-Object $originalFolds.fingerprints.PSObject.Properties $repeatedFolds.fingerprints.PSObject.Properties -Property Name, Value
```

**預期結果**　幼兒分組、作答分組、整份切分的指紋分別相同，Compare-Object 沒有輸出。

<a id="37-t6-checkpoint-a-驗收"></a>

### 3.7 T6 Model Training Acceptance

#### Input Preparation

沿用 3.3 的 `$run`，或指定既有合成批次。讀取特徵與分折並驗證指紋。

```powershell
if (-not $run) { throw "Set $run to the verified output from section 3.3" }
python -c "import sys; from adaptive_ml.data.split import load_splits; r = load_splits(sys.argv[1], sys.argv[2]).report['dataset_summary']; print(r['child_count'], r['response_count'])" "$run/features" "$run/folds"
```

預期輸出 `140 1400`。若資料缺少或驗證失敗，依 3.3 重建並重新核對。

#### Model Training

使用已核對的輸入和 full-budget 設定，預設訓練六個模型並寫入新目錄。快速確認流程時，可改用 `ml/configs/training_smoke.json` 並另外指定新輸出目錄。兩種預算共用 IRT `optimizer_ftol=1e-13`，均要求每折訓練資料涵蓋五關。

```powershell
$models = @("per_level_mean", "logistic_regression", "random_forest", "xgboost_static", "xgboost_optimized", "per_level_irt")
$t6Inputs = @("--input", "$run/features", "--folds", "$run/folds",
    "--config", "ml/configs/training_full.json")
$out = "$run/models-six"
if (Test-Path -LiteralPath $out) {
    $out = "$out-" + [guid]::NewGuid().ToString("N")
}
adaptive-ml train @t6Inputs --purpose engineering --out "$out"
if ($LASTEXITCODE -ne 0) { throw "Model training failed" }
```

成功時結束代碼為 0，模型和訓練報告位於 `$out`。v0.5.0、seed 42 的 full／smoke 六模型工程驗收均通過。逐折診斷見 [Development Progress](../docs/ml/DEVELOPMENT_PROGRESS.md)。

#### Output Verification

核對本次輸出的分折、OOF（Out-of-Fold）預測、資料資格與指紋。

```powershell
Get-ChildItem -LiteralPath $out
foreach ($model in $models) {
    $modelDir = Join-Path $out $model
    $foldCount = @(Get-ChildItem -LiteralPath $modelDir -Directory).Count
    $artifact = switch -Wildcard ($model) {
        "per_level_mean" { "parameters.json" }
        "per_level_irt" { "parameters.json" }
        "xgboost_*" { "model.json" }
        default { "pipeline.joblib" }
    }
    foreach ($fold in 0..4) {
        Get-Item -LiteralPath "$modelDir/fold_$fold/fold_manifest.json", "$modelDir/fold_$fold/$artifact" -ErrorAction Stop | Out-Null
    }
    $oofCount = (Get-Content "$modelDir/oof_predictions.jsonl" | Measure-Object -Line).Lines
    Write-Output "$model folds=$foldCount OOF=$oofCount"
    if ($foldCount -ne 5 -or $oofCount -ne 1400) { throw "Unexpected output count for $model" }
}
$report = Get-Content "$out/training_report.json" -Raw | ConvertFrom-Json
$report.run | Format-List
$report.integrity | Format-List
$report.inputs | Format-List bank_version, feature_dataset_fingerprint, split_fingerprint, formal_research_eligible
```

每模型應有 5 份 fold manifest、5 個 fold model、1,400 筆 OOF 預測，合計 30 個模型、8,400 筆預測。run 應為 completed、engineering、full，comparison_complete 和 test_only 均為 false。九項共用 integrity 檢查和 IRT 序列檢查均應為 true，formal_research_eligible 為 false，題庫版本和兩個指紋應與 3.6 相符。完整報告可用 `Get-Content "$out/training_report.json" -Raw` 讀取。

#### Model-specific Verification

使用同一份訓練報告，核對各模型的參數和五折診斷。

```powershell
0..4 | ForEach-Object { Get-Content "$out/per_level_mean/fold_$_/parameters.json" -Raw }
$report.folds.logistic_regression | ForEach-Object {
    $_.training_diagnostics | Format-List feature_dimension, classes, n_iter, convergence_status, `
        imputer_statistics, entirely_missing_training_features, scaler_mean, scaler_scale
}
$report.folds.random_forest | ForEach-Object {
    $_.training_diagnostics | Format-List feature_dimension, n_estimators, fold_seed, tree_depth_summary
}
foreach ($model in @("xgboost_static", "xgboost_optimized")) {
    $report.folds.$model | ForEach-Object {
        $_ | Format-List fold_id, reload_verified, reload_max_abs_probability_difference, reload_absolute_tolerance
        $_.training_diagnostics | Format-List inner_split_fingerprint, inner_train_child_count, `
            inner_validation_child_count, best_iteration, selected_rounds, final_boosted_rounds, `
            final_training_response_count, fallback_used, fallback_reason
    }
}
$cfg = Get-Content "$out/training_config.json" -Raw | ConvertFrom-Json
$cfg.schema_version
$cfg.model_settings.per_level_irt.optimizer_ftol
$report.folds.per_level_irt[3].training_diagnostics | Format-List final_objective, gradient_infinity_norm
$report.folds.per_level_irt | ForEach-Object {
    $_ | Format-List fold_id, reload_max_abs_probability_difference, theta_reload_max_abs_difference, se_reload_max_abs_difference
    $_.training_diagnostics | Format-List estimated_b, optimizer_success, gradient_infinity_norm, b_local_sd, `
        hessian_condition_number, cold_start_prediction_count, session_reset_count, warnings
}
```

| 模型 | 每折預期結果 |
|---|---|
| per_level_mean | 五個難度各有答對機率及訓練計數。 |
| logistic_regression | 15 個特徵，五折皆收斂。補值、標準化平均值與尺度各有 15 筆。 |
| random_forest | 15 個特徵，每折 300 棵樹，五折 seed 依序為 42–46。 |
| xgboost_static | 10 個特徵，每折以 89／23 位幼兒選輪，以 1,120 筆作答重訓，booster 輪數等於所選輪數。 |
| xgboost_optimized | 15 個特徵，與 Static 同折的內切指紋相同，獨立選輪並使用同一組外折訓練作答。 |
| per_level_irt | 五個有限難度，Optimizer 成功且梯度無窮範數 ≤1e-4。每折 280 筆預測，28 場重置及 28 筆首題預測。重載機率、θ 和 SE 的最大差均 ≤1e-12。 |

這份合成資料的兩種 XGBoost 均應進行探索訓練，各折 `selected_rounds = best_iteration + 1`，兩種模型的最大重載機率差均應在 `1e-7` 以內。

#### CLI Protection Tests

沿用已完成的 `$out` 及同一組輸入，檢查未知模型、輸出路徑及研究資料資格。

```powershell
$tag = [guid]::NewGuid().ToString("N")
$blocked = "$run/unknown-model-$tag"
adaptive-ml train @t6Inputs --purpose engineering --models unknown_model --out "$blocked"
if ($LASTEXITCODE -ne 2 -or (Test-Path -LiteralPath $blocked)) { throw "Unknown model guard failed" }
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

預期每次呼叫都回傳 2 並說明拒絕原因。被拒絕的新路徑應不存在，既有輸出的 manifest 雜湊應維持原值。

## 4. Version Information

| Item | Value |
|---|---|
| Question Bank Version | `prototype-0.5.0` |
| Validation Policy | `m1-v2` |
| Feature Schema | `m2-v1` |
| Training Config Version | `t6-config-v5` |
| Training Artifact Version | `t6-artifacts-v1` |
| Per-level Mean Parameter Schema | `t6-per-level-mean-v1` |
| Python Requirement | >=3.11 |
| Last Updated | 2026-12-05 |
