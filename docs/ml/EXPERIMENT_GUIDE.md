# Experiment Guide

本文件說明如何使用 T10 執行模型實驗、修改特徵與搜尋空間、比較六模型，以及選模後的交付流程。所有指令從 repository 根目錄執行；環境設定見 [ML README](../../ml/README.md#31-environment-setup)。

## 1. Experiment Overview

```mermaid
flowchart TD
    A[Experiment Config and Data] --> B[Baseline Training]
    A --> C[Nested CV Tuning]
    B --> D[T7 Compare Six Models]
    C --> D
    D --> E[Manual Model Selection]
    E --> F[Final Full-data Tuning]
    F --> G{Manual Approval}
    G -->|Approved| H[T8 Refit and T9 Inference]
    G -->|Not approved| I[Stop / Review]
```

Nested CV 在每個 Outer Train 中進行 Inner CV 調參，再以完整 Outer Train 重訓，最後預測該折未見幼兒。六模型使用相同外折，所有特徵與超參數搜尋均限於內層資料。各外折可以選到不同設定；Final Tuning 才會決定交付模型的最終配置。

| 我想做什麼 | 操作章節 |
|---|---|
| 先用合成資料試跑 | 第 2 章 |
| 使用實際資料、比較模型與交付 | 第 3 章 |
| 更改特徵、超參數或搜尋預算 | 第 4 章 |
| 完整驗收、重用產物或單階段 CLI | 第 5 章 |

> Research Gate：合格當前 Real R1 支援六模型研究比較與人工確認後的 v2 交付。Synthetic／Fixture 只能交付 Engineering Bundle。

## 2. Synthetic Experiments

### 2.1 選擇實驗規模

| Config | Outer / Inner | 搜尋 | 每投影預算 | 用途 |
|---|---|---|---|---|
| `experiment_smoke.json` | 5 / 2 | Grid | 2 | 快速確認流程與自訂特徵 |
| `experiment_full.json` | 5 / 4 | Random | 24 | 完整搜尋與比較 |

兩份範本預設 seed 42、Sequential Brier。Full 範本維持各模型原本的特徵集合；需要特徵搜尋時另行修改 Config。

### 2.2 快速實驗

```powershell
.\ml\scripts\run-synthetic.ps1 -Children 15 -Seed 42 -Budget smoke `
    -ExperimentConfig .\ml\configs\experiment_smoke.json
```

此指令執行到六模型比較報告即停止。開啟 `data/report/synthetic/<run>/experiment/comparison/` 下的兩組 HTML（報告解讀見第 3 章 Step 3）。

### 2.3 完整工程交付演練

```powershell
.\ml\scripts\run-synthetic.ps1 -Children 140 -Seed 42 -Budget both `
    -ExperimentConfig .\ml\configs\experiment_full.json `
    -EngineeringApprovalFixture -EngineeringModels random_forest,xgboost_optimized -Cleanup
```

`-EngineeringModels` 明確指定測試模型，不代表比較報告的勝出模型；`-EngineeringApprovalFixture` 只建立與本次 Synthetic 證據綁定的測試核准。`both` 會驗證 Full/Smoke Baseline，但只執行一次 Full Nested Search。完整驗收也使用這條指令，無須重複搜尋。

## 3. Real Data — Step-by-step Workflow

本章前半適用 Round 1 六模型比較。Step 4–6 是同一批真實資料的 v2 交付流程。重現遊戲 LR 時，完成 Step 3 後改依 [增強指南](DATA_AUGMENTATION_DEVELOPMENT_GUIDE.md) 執行專用調參與混合重訓。先確認 [研究政策](RESEARCH_DECISIONS.md) 與資料授權。

### Step 0 — 安裝環境與準備輸入

從 repo 根目錄執行（Python 3.11+）。歷史 r1-01 使用 CPython 3.11.18、numpy 2.4.6、scipy 1.17.1、scikit-learn 1.8.0、joblib 1.6.0、xgboost 3.2.0。重載需匹配原始環境。

```powershell
python -m pip install -e './ml[dev]'
python -m pip check
adaptive-ml --help
New-Item -ItemType Directory -Force -Path '.\data\real','.\data\report\real' | Out-Null
```

將授權 Firebase root JSON 放到 `data/real/round1.json`。若是 sessions 或 single 匯出，使用相應 `-Format`，不可自行猜測來源。題庫 `content/question_bank.json` 與出題表 `web/src/setup/question-plans.json` 隨 Git 提供，須與施測版本一致。Real single 匯出須以 `-SessionId` 提供原始 Firebase session key。若 PowerShell 阻擋腳本，在允許的工作階段執行 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force`。新環境可先跑第 2.2 節；無須為每次實驗重跑完整 regression。

### Step 1 — 建立本次 Config

```powershell
$run = '.\data\report\real\reproduce-01'
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
$config = "$run\experiment-config.json"
Copy-Item .\ml\configs\experiment_full.json $config
notepad $config
```

本次重現只將 `"purpose": "engineering"` 改為 `"purpose": "research"`。保留 Full 設定、特徵、搜尋空間及五折外層／四折內層。其他新研究設定見第 4 章。後續階段保留原 Config。

```powershell
adaptive-ml validate-experiment-config --config $config
if ($LASTEXITCODE -ne 0) { throw 'Invalid config' }
```

成功後確認 resolved config 與 `planned_nested_fits`。Config 通過只表示設定合法，尚不代表資料具研究資格。

### Step 2 — Experiment（第一次 Script）

```powershell
.\ml\scripts\run-real.ps1 -Stage Experiment `
    -InputPath .\data\real\round1.json -Format root `
    -ExperimentConfig $config -OutputDir "$run\experiment"
if ($LASTEXITCODE -ne 0) { throw 'Experiment failed' }
```

預設 Full/formal；三階段從同一 Config 取得 purpose，明示 `-Purpose` 時須一致。系統依序 ingestion、validation、features、split、Baseline、Nested CV、比較及驗證；不會自動選模。此路徑的單獨 Evaluate 步驟標為 SKIPPED（已由 comparison 涵蓋），不是失敗。

預期 22 位、22 場、220 筆，200 對／20 錯。17 場舊版隔離。確認 `report.txt` 為 PASS，`experiment/tuned/run_report.json` 完成 1,630 次 fits。兩組 `evaluation_report.json` 應有 `outer_fold_count=5`、`six_model_coverage=true` 與 `formal_evaluation_eligible=true`。若不符，保留 `clean/` 及 logs，請團隊核對收案。

### Step 3 — 讀取報告、人工選模

查看已保存的結果時，從根目錄執行下列指令。若剛完成 Step 2，沿用原本的 `$run`，略過第一行。歷史 run 使用 sklearn GroupKFold，現行新分組使用 PortableGroupKFold-v1。

```powershell
$run = 'data/report/real/r1-01'
$comparison = "$run/experiment/experiment/comparison"
Invoke-Item "$comparison\baseline\report\index.html"
Invoke-Item "$comparison\tuned\report\index.html"
```

| 檔案（相對於 comparison） | 用途 |
|---|---|
| `baseline/report/index.html` | 固定設定的六模型評估 |
| `tuned/report/index.html` | 內折調參後的外折評估 |
| `baseline/report/`、`tuned/report/` | HTML、CSV、SVG；保留完整相對目錄 |
| `paired_comparisons.csv` | 同一模型 Tuned 減 Baseline |
| `paired_bootstrap_intervals.csv` | 幼兒層級配對 95% CI |
| `fold_settings.jsonl` | 各折勝出特徵及超參數 |
| `search_cost.json` | 搜尋次數與耗時 |
| `../tuned/<model>/fold_<id>/search.jsonl` | 可調模型各外折候選搜尋 |
| `../../models-full/<model>/oof_predictions.jsonl`、`../tuned/<model>/oof_predictions.jsonl` | 受控逐筆外折預測 |

| Metric | 解讀 | 方向 |
|---|---|---|
| Brier | 預測機率與實際正誤平方誤差 | 越低越好 |
| Log Loss | 高信心錯誤的懲罰 | 越低越好 |
| AUC | 區分答對／答錯能力 | 越高越好 |
| Accuracy | 0.5 門檻分類正確率 | 越高越好 |
| ECE | 分箱後機率校準誤差 | 越低越好 |
| Calibration | Intercept / Slope | 接近 0 / 1 |

`delta = tuned − baseline`：Brier、Log Loss、ECE 負值代表改善；AUC、Accuracy 正值代表改善。CI 包含 0 時，證據不足以明確判定方向；區間條件於既有 OOF，不涵蓋全部重訓變異。Sequential 使用每題之前的歷史；Cold-start 以固定 k=0/3/5 筆歷史預測共同 Q6–Q10。依預先討論的準則、校準、冷啟動及部署成本共同選模。Outer CV 評估各模型程序；依外折結果選出的模型仍有選擇偏差，獨立 Round 2 才能提供外部驗證。

Git 保存完整歷史 `r1-01`，包括逐筆預測及分折。先確認 [資料存取範圍](AUDIT_REPORT.md)，再使用授權工作副本。模型 ID 見第 4.1 節。

### Step 4 — FinalTuning（第二次 Script）

同一台電腦、同一 run 執行：

```powershell
$selected = (Read-Host '輸入團隊已選模型 ID，以逗號分隔').Split(',') |
    ForEach-Object { $_.Trim() }
.\ml\scripts\run-real.ps1 -Stage FinalTuning `
    -ExperimentRun "$run\experiment" -ExperimentConfig $config `
    -Models $selected -OutputDir "$run\final-tuning"
if ($LASTEXITCODE -ne 0) { throw 'Final tuning failed' }
```

核對 `final-tuning/report.txt` 與 `final-tuning/final/manifest.json` 的模型、欄序、參數及 XGBoost 固定輪數；搜尋紀錄及成本位於 `final/`。固定模型不做超參數搜尋。全資料 CV 分數標記 `tuning_only`，不可當獨立測試分數。

### Step 5 — 人工確認最終配置

```powershell
if (Test-Path "$run\final-tuning\approval.json") { throw 'approval.json already exists' }
Copy-Item "$run\final-tuning\approval-request.json" "$run\final-tuning\approval.json"
notepad "$run\final-tuning\approval.json"
```

保留原 `schema_version` 和完整 `binding`，在 JSON 頂層加入三個欄位（填真實姓名及紀錄參照）：

```json
"decision": "approved",
"reviewer": "實際審核人",
"review_reference": "團隊討論日期或紀錄名稱"
```

上方為要加入的欄位片段，不是完整 JSON；注意逗號，不要覆寫原 binding。未確認就停止。操作者不需要計算或手動輸入 Approval Fingerprint；程式核對實際資料及實驗證據後自行計算。舊 `-ApprovalPath`、`-ApprovalFingerprint` 仍可選用，提供 pin 則須相符。

### Step 6 — Delivery（第三次 Script）

```powershell
.\ml\scripts\run-real.ps1 -Stage Delivery `
    -ExperimentRun "$run\experiment" -FinalTuningRun "$run\final-tuning" `
    -ExperimentConfig $config -OutputDir "$run\delivery"
if ($LASTEXITCODE -ne 0) { throw 'Delivery failed' }
```

預設讀取 `final-tuning/approval.json`，核對資料、Config、比較、最終選擇及檔案雜湊，只重訓核准子集，驗證重載與向量重播。查看 `delivery/report.txt` 的 PASS，並從可信 `delivery/logs/Approved-Refit.log` 取得模型版本。核對 manifest 中 `purpose=research`、`formal_research_eligible=true` 及選定模型。Fixture 工程演練每階段須明示 `-Fixture` 並使用 engineering Config；普通 refit 不允許正式研究交付。

### Step 7 — 保留產物及交接

```text
data/
├── real/round1.json                         # 授權原始資料，受控保存
└── report/real/reproduce-01/
    ├── experiment-config.json
    ├── experiment/                          # 保留整個階段，不只 HTML
    │   ├── report.txt
    │   ├── logs/
    │   ├── experiment-inputs.json
    │   ├── raw/
    │   ├── clean/
    │   ├── features/
    │   ├── folds/
    │   ├── models-full/
    │   └── experiment/
    │       ├── tuned/
    │       └── comparison/
    ├── final-tuning/
    │   ├── report.txt
    │   ├── logs/
    │   ├── final/
    │   ├── approval-request.json
    │   └── approval.json
    └── delivery/
        ├── report.txt
        ├── logs/Approved-Refit.log
        ├── v2-bundle/
        └── v2-vectors.json
```

- Training → Freeze：完整 Experiment run、同一 Config、選模紀錄；若重用 Baseline，還須保留原 Baseline run。已完成 FinalTuning 時亦交接整個該階段及確認檔。
- Training → Report：經檢查的彙總報告、Config、資料品質摘要、方法及選模理由。不要無條件分享含 child/session ID 的逐筆 OOF、分折或原始資料。
- Freeze → Inference：完整 Bundle、配對 vectors、可信 refit receipt、題庫 JSON/版本及交付報告，不需提供原始作答資料。

**跨電腦交接。** 授權環境可讀取 Git 中的 `r1-01`。完整重載與續跑使用原始位元組的工作副本，核對 Config、bank/plans、Python 及套件版本。若另有封存，解壓至獨立目錄。

原機續跑可直接用 Step 4–6。現有腳本用 `experiment-inputs.json` 的絕對 `data_root` 尋找 T4。換機時若路徑不同，最小調整是保留原件，在**受控的工作副本**中只更新這個定位欄位；其他證據及 receipt 保持原始 bytes。一般 run 的新資料根是接收端的 `$run\experiment`；曾用 `-BaselineRun` 時則是交接的 Baseline 根。以下在接收端設定好 `$run`、`$config` 後、Step 4 或 6 前執行：

```powershell
$dataRoot = (Resolve-Path -LiteralPath (Read-Host '輸入包含 features 的資料根目錄')).ProviderPath
$locator = (Resolve-Path -LiteralPath "$run/experiment/experiment-inputs.json").ProviderPath
$comparisonManifest = Get-Content -ErrorAction Stop -LiteralPath "$run/experiment/experiment/comparison/manifest.json" -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($name in 'features.jsonl','feature_report.json','feature_schema.json') {
    $hash = (Get-FileHash -ErrorAction Stop -LiteralPath "$dataRoot/features/$name" -Algorithm SHA256).Hash
    if ($hash -ne $comparisonManifest.feature_raw_sha256.$name) { throw "T4 hash mismatch: $name" }
}
$binding = Get-Content -LiteralPath $locator -Raw -Encoding UTF8 | ConvertFrom-Json
$binding.data_root = $dataRoot
[IO.File]::WriteAllText($locator, ($binding | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
```

FinalTuning 與 Delivery 仍會檢查 Config、資料與 comparison 的語意指紋和檔案雜湊，Delivery 另核對 final 及人工確認。實際跨機器的完整續跑尚待驗收。

保留原件與完整 run。歷史配對 CSV 有兩份須依原始換行核對，勿直接修改 Git 中的檔案。詳見 [稽核報告](AUDIT_REPORT.md) 及 [Inference Integration Guide](INFERENCE_INTEGRATION_GUIDE.md)。

## 4. Experiment Configuration

### 4.1 選擇模型與範本

| Model ID | 模型 | 可搜尋特徵及超參數 |
|---|---|---|
| `per_level_mean` | Per-level Mean | 否 |
| `logistic_regression` | Logistic Regression | 是 |
| `random_forest` | Random Forest | 是 |
| `xgboost_static` | Static XGBoost | 是，僅靜態欄位 |
| `xgboost_optimized` | Optimized XGBoost | 是 |
| `per_level_irt` | Per-level IRT | 否 |

六模型皆納入比較，模型 ID 的人工選擇發生在 Final Tuning，而非 Nested CV 開始前。複製範本為新的 Config 再修改，保留原始 Baseline 與標準範本。

### 4.2 Config Reference

從 [Smoke 設定](../../ml/configs/experiment_smoke.json) 或 [Full 設定](../../ml/configs/experiment_full.json) 開始。下表的值是範本選擇。解析器要求所有頂層欄位及下列結構，會拒絕缺鍵、額外鍵與重複鍵。

| 欄位 | 合法值與用途 | Smoke / Full 範本 |
|---|---|---|
| `schema_version`、`purpose` | `t10-experiment-v1`；`engineering` 或 `research` | 兩份範本預設 engineering |
| `baseline.training_budget` | `smoke` 或 `full`，須與比較用的 T6 配置一致 | smoke / full |
| `baseline.evaluation_profile` | `smoke` 或 `full`，各以幼兒為單位 bootstrap 50 或 1,000 次 | smoke / full |
| `feature_sets` | 四個表格模型各列 1–16 組投影，解析後不得重複 | 詳見下方 JSON |
| `tuning.outer_folds`、`inner_folds` | 各為 2–5 的整數；外折數須等於 T5 實際折數，每個 outer train 的幼兒數至少等於 inner 折數 | 5、2 / 5、4 |
| `tuning.seed` | 整數 0–4294967295，用於搜尋與 Tuned 擬合 | 42 / 42 |
| `tuning.primary_metric` | `sequential_brier` 或 `sequential_log_loss`，合併 inner validation 作答後取最小損失 | sequential_brier / sequential_brier |
| `tuning.search.strategy` | `grid` 窮舉；`random` 以固定 seed 按 family 無放回抽樣 | grid / random |
| `tuning.search.max_trials_per_feature_set` | 每個投影最多 1–128 組參數。Grid 乘積超出上限即拒收，Random 至多取上限組 | 2 / 24 |
| `tuning.spaces` | 必須有 `logistic_regression`、`random_forest`、`xgboost` 三個物件。每個列出的參數提供 1–64 個相異候選值 | 詳見兩份範本 |

六模型共用 T5 outer folds。每個 outer train 內以 `GroupKFold(child_id)` 分組、關閉 shuffle，前處理與搜尋只使用該折訓練資料。損失相同先取較少特徵，再按候選的 canonical JSON 升序決定。以勝出配置重新擬合整個 outer train，對 outer test 產生 OOF 預測。任一 fit 失敗即中止。

### 4.3 Feature Set

| kind | 欄位與語意 |
|---|---|
| `static` | 10 欄：`age_month`、`question_difficulty`、`n_options`、`seq_num`，加上 `type_color`、`type_shape`、`type_size`、`type_hybrid`、`type_knowledge`、`type_logic`。 |
| `optimized` | Static 加同場答前的 `history_count`、`historical_accuracy`、`recent_accuracy`、`historical_mean_response_time`、`historical_mean_audio_replays`。 |
| `custom` | `columns` 明列上述欄位的非空子集。 |
| `ablation` | `base` 選 `static` 或 `optimized`，`drop` 列出該 base 中要移除的欄位，至少移除一欄且保留一欄。 |

欄名不可重複，投影一律採 T4 欄序與缺值語意。`xgboost_static` 的所有投影限 Static 欄。Full 範本為它選 Static，其餘三個表格模型選 Optimized。`per_level_mean` 與 `per_level_irt` 使用固定配置，參與六模型比較。

### 4.4 Hyperparameters & Search Space

表內為單一候選值的範圍。未列入搜尋的可選參數沿用 T6 的對應設定。兩種 XGBoost 共用搜尋空間與抽樣候選，分別評分。

| Family | 參數 | 合法值 | 省略時的值（Smoke / Full） |
|---|---|---|---|
| Logistic Regression | `C` | 0.0001–100 | 1.0 |
| Logistic Regression、Random Forest | `class_weight` | `null`、`"balanced"` | `null` |
| Random Forest | `n_estimators` | 整數 1–300 | 12 / 300 |
| Random Forest | `max_depth`、`min_samples_leaf` | 整數 1–16、1–50 | 分別為 4、10 |
| Random Forest | `max_features` | `null`、`"sqrt"`、`"log2"` | `"sqrt"` |
| XGBoost | `n_estimators` | 整數 1–20（Smoke）或 1–500（Full） | 必填，作為固定 boosting 輪數 |
| XGBoost | `max_depth`、`learning_rate` | 整數 1–8、數值 0.001–1 | 分別為 3、0.05 |
| XGBoost | `min_child_weight`、`reg_lambda`、`reg_alpha`、`gamma` | 各為 0–100 | 依序為 5、2、0、0 |
| XGBoost | `subsample`、`colsample_bytree` | 大於 0 且小於等於 1 | 均為 0.8 |

### 4.5 JSON Example

完整 Smoke 設定同時示範四種 Feature Set。Full 範本的搜尋值與預算見 [experiment_full.json](../../ml/configs/experiment_full.json)。

```json
{
  "schema_version": "t10-experiment-v1",
  "purpose": "engineering",
  "baseline": {"training_budget": "smoke", "evaluation_profile": "smoke"},
  "feature_sets": {
    "logistic_regression": [{"kind": "optimized"}],
    "random_forest": [{"kind": "custom", "columns": ["age_month", "question_difficulty", "history_count"]}],
    "xgboost_static": [{"kind": "static"}],
    "xgboost_optimized": [{"kind": "ablation", "base": "optimized", "drop": ["historical_mean_audio_replays"]}]
  },
  "tuning": {
    "outer_folds": 5,
    "inner_folds": 2,
    "seed": 42,
    "primary_metric": "sequential_brier",
    "search": {"strategy": "grid", "max_trials_per_feature_set": 2},
    "spaces": {
      "logistic_regression": {"C": [1.0]},
      "random_forest": {"n_estimators": [12]},
      "xgboost": {"n_estimators": [2, 3]}
    }
  }
}
```

```powershell
adaptive-ml validate-experiment-config --config .\ml\configs\experiment_smoke.json
adaptive-ml validate-experiment-config --config .\ml\configs\experiment_full.json
```

stdout JSON 列出 resolved config、配置指紋與 `planned_nested_fits`。總預算為外折數 ×（四個表格模型的投影與參數組合數總和 × 內折數 + 六次外折 refit）。調高候選數或增加投影後，可先重算成本。

例如，要讓搜尋程序在「保留或移除語音重播歷史」之間選擇，可將 Smoke 設定中 `feature_sets.xgboost_optimized` 的值換成以下陣列，再驗證整份設定。兩個投影會用相同的 XGBoost 參數候選評分。這是 Inner CV 特徵選擇，而非獨立的 Feature Ablation 效果估計。若要評估移除特徵的影響，應建立兩份各自固定投影的 Config，使用相同資料、外折、搜尋政策與評估方式比較 Outer OOF。

```json
[
  {"kind": "optimized"},
  {"kind": "ablation", "base": "optimized", "drop": ["historical_mean_audio_replays"]}
]
```

資料欄位、產物 schema 及指紋定義見 [Data Schema](DATA_SCHEMA.md)。

## 5. Validation & Advanced Usage

### 完整驗收

先執行回歸，再以同一批合成資料驗證 Full 和 Smoke Baseline。`-ExperimentConfig` 指向其中一個 budget，因此只執行一次對應的 Nested Search。

```powershell
.\ml\scripts\test-automatic.ps1 -SkipInstall -Cleanup
.\ml\scripts\run-synthetic.ps1 -Children 140 -Seed 42 -Budget both `
    -ExperimentConfig .\ml\configs\experiment_full.json -EngineeringApprovalFixture `
    -EngineeringModels random_forest,xgboost_optimized -Cleanup
```

核對 `junit.xml` 的測試結果，並在 Synthetic 的 `report.txt`、`logs/` 檢查 Golden 指紋、六模型共用 OOF 覆蓋、配對區間、重現性、未核准請求與 synthetic research 的拒絕紀錄，以及 v1／v2 向量重播。成功清理後會再驗保留產物。失敗保留診斷，Real 資料與產物全程保留。歷次實測數字見 [Development Progress](DEVELOPMENT_PROGRESS.md)。

### 產物重用

- **Real Baseline → Experiment**：在第 3 章 Step 2 指令中以 `-BaselineRun $acceptedRun` 取代 `-InputPath .\data\real\round1.json -Format root`。`$acceptedRun` 須保有同來源的 `features/`、`folds/` 和相符的 `models-<budget>/`。Research 重用的 Baseline 須已以 `-Purpose research -Budget full -SplitMode formal` 產生；Baseline 預設用途是 engineering，其 T6 配置指紋不同。新 run 的 `experiment-inputs.json` 記錄資料根目錄；後續階段需要它及原產物。
- **Synthetic Bundle → T9**：已有可信的 Baseline Bundle 與匯出紀錄時，使用 `.\ml\scripts\run-synthetic.ps1 -Budget both -ReuseBundleRun $acceptedRun` 在新 run 重播兩組向量。此模式須有兩種 budget 的 Bundle，與 `-ExperimentConfig` 互斥。

### 單階段 CLI

以下使用可信 synthetic／fixture run 的 `$features`、`$folds`、`$baseline`（對應 T4、T5、T6 目錄），以及相符的 `$config` 和新的 `$out`。逐步確認指令成功後，再將 stdout JSON receipt 的指紋傳入下一步。`--trusted-local` 須由呼叫端確認本機模型來源可信，且載入期間目錄穩定。比較完成後依第 3 章 Step 4 設定 `$selected`。

```powershell
$nested = adaptive-ml train-nested --input $features --folds $folds --config $config --out "$out/tuned" | ConvertFrom-Json
$comparison = adaptive-ml compare-experiment --input $features --folds $folds --config $config `
    --baseline $baseline --tuned "$out/tuned" --expected-tuned-fingerprint $nested.run_fingerprint `
    --trusted-local --mode both --out "$out/comparison" | ConvertFrom-Json
$search = adaptive-ml tune-final --input $features --config $config --comparison "$out/comparison" `
    --expected-comparison-fingerprint $comparison.comparison_fingerprint --models $selected --out "$out/final" | ConvertFrom-Json
adaptive-ml request-approval --final "$out/final" --expected-final-fingerprint $search.final_tuning_fingerprint `
    --out "$out/approval-request.json"
```

取得本次搜尋的人工確認檔 `$approval` 後，以工程用途重訓。下例的 `$request` 指向符合 T9 契約的 JSON；推論版本取自可信的匯出 receipt。[Inference Integration Guide](INFERENCE_INTEGRATION_GUIDE.md)

```powershell
$bundle = adaptive-ml refit-approved --input $features --config $config --comparison "$out/comparison" `
    --final "$out/final" --approval $approval --purpose engineering `
    --out "$out/v2-bundle" | ConvertFrom-Json
adaptive-ml predict --input "$out/v2-bundle" --expected-model-version $bundle.model_version --trusted-local --request $request
```

### Research Gate

工程 Pipeline 會標記研究資格為 false。正式研究需要合格的當前 Real Round 1 資料，Synthetic 或 Fixture 僅供工程驗證。團隊於執行前確認適用的收案與研究政策。驗證失敗時查閱該次報告與 [Research Decisions](RESEARCH_DECISIONS.md)。
