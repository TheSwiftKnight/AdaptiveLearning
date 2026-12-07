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

> Research Gate：目前工程實作及驗收已完成，但正式研究評估與交付仍待團隊核准。Synthetic／Fixture 只能交付 Engineering Bundle。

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

此指令執行到六模型比較報告即停止。開啟 `data/report/synthetic/<run>/experiment/comparison/` 下的兩組 HTML（報告解讀見第 3 章 Step 2）。

### 2.3 完整工程交付演練

```powershell
.\ml\scripts\run-synthetic.ps1 -Children 140 -Seed 42 -Budget both `
    -ExperimentConfig .\ml\configs\experiment_full.json `
    -EngineeringApprovalFixture -EngineeringModels random_forest,xgboost_optimized -Cleanup
```

`-EngineeringModels` 明確指定測試模型，不代表比較報告的勝出模型；`-EngineeringApprovalFixture` 只建立與本次 Synthetic 證據綁定的測試核准。`both` 會驗證 Full/Smoke Baseline，但只執行一次 Full Nested Search。完整驗收也使用這條指令，無須重複搜尋。

## 3. Real Data — Step-by-step Workflow

### Step 1 — Run Experiment

使用授權的本機匯出，將 `$export` 換成實際路徑。以下各階段的 `-OutputDir` 都須位於既有父目錄下，且每次使用新目錄。

```powershell
$config = '.\ml\configs\experiment_full.json'
$export = '.\data\raw\round1.json'
$experiment = '.\data\report\r1-experiment'
.\ml\scripts\run-real.ps1 -Stage Experiment -InputPath $export -Format root `
    -Budget full -ExperimentConfig $config -OutputDir $experiment
```

### Step 2 — Read Reports & Select Models

先閱讀下方報告，再執行 Step 3。

| 檔案（位於 `$experiment/experiment/comparison/`） | 看什麼 |
|---|---|
| `baseline/report/index.html` | 原始固定設定的六模型表現 |
| `tuned/report/index.html` | 各模型經內折搜尋後的外折表現 |
| `paired_comparisons.csv` | 同模型調參前後的差值 |
| `paired_bootstrap_intervals.csv` | 差值的 95% 幼兒層級 bootstrap CI |
| `fold_settings.jsonl` | 各外折選出的特徵及超參數 |
| `search_cost.json` | 搜尋成本 |

| Metric | 解讀 | 方向 |
|---|---|---|
| Brier | 預測機率與實際正誤的平方誤差 | 越低越好 |
| Log Loss | 對高信心的錯誤預測給予較重懲罰 | 越低越好 |
| AUC | 區分答對與答錯的能力 | 越高越好 |
| Accuracy | 以 0.5 為分類門檻的正確率 | 越高越好 |
| ECE | 分箱後的機率校準誤差 | 越低越好 |
| Calibration | 截距理想為 0，斜率理想為 1 | 接近理想值 |

`delta = tuned − baseline`：Brier、Log Loss、ECE 的負值代表改善；AUC、Accuracy 的正值代表改善。CI 包含 0 時，不宜宣稱有明確改善；這些區間基於既有 OOF 預測的幼兒抽樣，不包含重新訓練的全部變異。

Sequential 使用每題之前的作答；Cold-start 比較固定 k=0、3、5 筆歷史對相同 Q6–Q10 的預測。選模須兼顧機率品質、Cold-start、校準及部署需求，不必選單一指標最高的模型。Outer CV 用於比較模型程序；人工選出的勝出模型仍可能存在選擇偏誤，應以後續獨立 Round 2 資料驗證。

### Step 3 — Final Tuning

輸入團隊已選定的一個或多個模型 ID（見第 4 章）。固定模型沿用既定設定。

```powershell
$selected = (Read-Host '輸入已人工選定的模型 ID，以逗號分隔').Split(',') | ForEach-Object { $_.Trim() }
$final = '.\data\report\r1-final'
.\ml\scripts\run-real.ps1 -Stage FinalTuning -ExperimentRun $experiment `
    -ExperimentConfig $config -Models $selected -OutputDir $final
```

Final Tuning 在全資料上對所選表格模型執行分組 CV。`$final/final/manifest.json` 記錄勝出設定，`$final/approval-request.json` 提供待審核的綁定。此階段分數僅供調參；泛化表現讀前一階段的 outer OOF。

### Step 4 — Review & Approve

審核人核對資料、模型清單、比較證據與最終設定，以新檔保留請求中的 `schema_version`、`binding`，加入 `decision`（值為 `approved`）、非空的 `reviewer`、`review_reference`。從獨立可信的審核紀錄取得核准檔 canonical JSON 的 SHA-256（64 位小寫十六進位）。下例先計算手上檔案的指紋供比對，傳給 Delivery 的 `$pin` 則取自審核紀錄。

### Step 5 — Delivery

```powershell
$approval = '.\data\raw\r1-model-approval.json'
python -c "import json,sys; from pathlib import Path; from adaptive_ml.data.ingest import fingerprint; print(fingerprint(json.loads(Path(sys.argv[1]).read_bytes())))" $approval
$pin = Read-Host '輸入可信審核紀錄中的核准指紋'
.\ml\scripts\run-real.ps1 -Stage Delivery -Purpose research -ExperimentRun $experiment `
    -FinalTuningRun $final -ExperimentConfig $config -ApprovalPath $approval `
    -ApprovalFingerprint $pin -OutputDir '.\data\report\r1-delivery'
```

Real Delivery 必須指定 `research`，目前會受到 Research Gate 阻擋。Fixture 工程演練從 Experiment 起每階段都要指定 `-Fixture`，以對應資料的明示核准紀錄與 `-Purpose engineering` 交付。

### Output map

```text
Experiment run/
└── experiment/
    ├── tuned/                # Nested CV 搜尋、外折模型與 OOF
    └── comparison/           # 比較報告、配對 CI 與各折設定
FinalTuning run/
├── final/                    # manifest、assignments、候選評分及 cost
└── approval-request.json      # 待審查的核准請求
Delivery run/                 # 工程交付成功時
├── v2-bundle/
└── v2-vectors.json
```

Synthetic 的最終搜尋、核准與 v2 交付均保存於同一個 `experiment/`。不要修改已綁定的證據檔案。詳細 schema 見 Data Schema。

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
| `schema_version`、`purpose` | 固定為 `t10-experiment-v1`、`engineering` | 兩者相同 |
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

- **Real Baseline → Experiment**：在第 3 章 Step 1 指令中以 `-BaselineRun $acceptedRun` 取代 `-InputPath $export -Format root`。`$acceptedRun` 須保有同來源的 `features/`、`folds/` 和相符的 `models-<budget>/`。新 run 的 `experiment-inputs.json` 記錄資料根目錄；後續階段需要它及原產物。
- **Synthetic Bundle → T9**：已有可信的 Baseline Bundle 與匯出紀錄時，使用 `.\ml\scripts\run-synthetic.ps1 -Budget both -ReuseBundleRun $acceptedRun` 在新 run 重播兩組向量。此模式須有兩種 budget 的 Bundle，與 `-ExperimentConfig` 互斥。

### 單階段 CLI

以下使用可信 synthetic／fixture run 的 `$features`、`$folds`、`$baseline`（對應 T4、T5、T6 目錄），以及相符的 `$config` 和新的 `$out`。逐步確認指令成功後，再將 stdout JSON receipt 的指紋傳入下一步。`--trusted-local` 須由呼叫端確認本機模型來源可信，且載入期間目錄穩定。比較完成後依第 3 章 Step 3 設定 `$selected`。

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

取得本次搜尋的明示核准檔 `$approval` 與獨立可信指紋 `$pin` 後，以工程用途重訓。下例的 `$request` 指向符合 T9 契約的 JSON；推論版本取自可信的匯出 receipt。[Inference Integration Guide](INFERENCE_INTEGRATION_GUIDE.md)

```powershell
$bundle = adaptive-ml refit-approved --input $features --config $config --comparison "$out/comparison" `
    --final "$out/final" --approval $approval --expected-approval-fingerprint $pin --purpose engineering `
    --out "$out/v2-bundle" | ConvertFrom-Json
adaptive-ml predict --input "$out/v2-bundle" --expected-model-version $bundle.model_version --trusted-local --request $request
```

### Research Gate

工程 Pipeline 會標記研究資格為 false。正式研究需要合格的當前 Real Round 1 資料，Synthetic 或 Fixture 僅供工程驗證。即使核准檔、指紋與產物全部相符，正式 T7 研究協定與 Research Refit 發布政策仍待團隊核准。遇到 `BLOCKED` 時查閱該次報告與 [Research Decisions](RESEARCH_DECISIONS.md)。
