# Adaptive Learning Companion｜圖形尋寶

**Group 10 — Machine Learning Final Project**

Adaptive Learning Companion 是一套面向 3–5 歲幼兒的語音互動評量遊戲。幼兒聆聽指令後，從九宮格中選擇符合條件的圖片；系統根據幼兒月齡、題目特徵及先前作答表現，預測候選題的答對機率，並據此進行適性選題。

本專案由資工團隊與幼教團隊共同完成，包含遊戲平台、資料蒐集、機器學習模型開發及兩輪實驗。

- **遊戲網站：** [Adaptive Learning Companion](https://adaptive-learning-zeta.vercel.app/)
- **期末研究報告：** [Final Research Report](docs/final_report.pdf)
- **ML 操作手冊：** [ML README](ml/README.md)

> 建議助教使用網站的測試版或依下方 Quick Start 啟動本機測試版。測試版不需要 Firebase credentials，也不會寫入正式資料庫。網站目前的部署版本尚未與本機模型另行核對。

## 1. Project Overview

本研究探討兩個問題：模型能否預測新幼兒的作答正確性，以及依預測機率進行適性選題，是否能使不同幼兒的作答表現接近目標成功率。

| 研究階段 | 目的與方式 |
|---|---|
| Round 1 — Data Collection & Model Development | 使用預先規劃的題組收集作答資料，訓練、調參並比較六種 response prediction models。 |
| Round 2 — External Validation & Adaptive Assessment | 使用凍結的最終模型，讓未參與 Round 1 的幼兒分別完成固定與適性題組，評估預測效果與選題策略。 |

每場包含單格練習與 10 題正式題目。現行題庫為 `prototype-0.5.0`，包含五個難度等級、60 題正式題及 1 題練習。每題正式題目呈現九個選項，語音播放結束後才可作答。

Round 2 的兩種條件如下：

| Condition | Item Selection |
|---|---|
| A — Fixed | 固定 10 題，五個難度各 2 題，依預定順序呈現。 |
| B — Adaptive | 以 Logistic Regression 預測各候選題答對的機率，選擇最接近 0.92 的題目，排除 A 保留題與已作答題。 |

兩場使用相同匿名幼兒代號，但各自以空歷史開始；模型參數在施測期間保持固定。

## 2. System Architecture

```mermaid
flowchart TB
    subgraph Online["Online Game System"]
        Game["Game Platform · Vite / TypeScript"]
        DB["Firebase Realtime Database"]
        Infer["Browser-based Inference"]
        Game -->|Response logs| DB
        Game -->|Candidate items and response history| Infer
        Infer -->|Predicted probabilities| Game
    end

    subgraph Offline["Offline ML Pipeline · Python"]
        R1["Round 1 real dataset"]
        Prep["Data validation, feature extraction and splitting"]
        Train["Training and nested cross-validation"]
        Eval["Model evaluation and manual selection"]
        Synth["Synthetic data augmentation"]
        Refit["Final refit and freeze"]
        R1 --> Prep --> Train --> Eval --> Refit
        R1 --> Synth --> Refit
        Prep -->|Validated real data| Refit
    end

    DB -->|Authorized JSON export| R1
    Refit -->|Frozen LR parameters| Infer
```

正式版完成一場後寫入 Firebase RTDB，並透過 Google Apps Script 登記施測資訊。凍結模型匯出為 JSON，由瀏覽器直接推論，無須常駐 Python server。

| 模組 | 技術 |
|---|---|
| Frontend | Vite、TypeScript |
| Database & Deployment | Firebase Realtime Database、Vercel / Firebase Hosting |
| Offline ML | Python、NumPy、SciPy、scikit-learn、XGBoost、Joblib |
| Data Augmentation | Synthetic Data Vault (SDV)，Gaussian Copula |

完整系統架構見 [Final Research Report](docs/final_report.pdf) 的 Fig. 1；ML Pipeline 的詳細架構見 [ML README](ml/README.md)。

## 3. Quick Start

所有指令除另有說明外，均從 repository 根目錄執行。以下以 Windows PowerShell 為例，其他平台可將 `npm.cmd` 改為 `npm`。

### 3.1 Environment

| 用途 | 需求 |
|---|---|
| 遊戲與前端建置 | Node.js 24.12+、npm |
| 一般 ML Pipeline | Python 3.11+ |
| 最終 Python v3 Bundle 重載 | CPython 3.13.7 與指定套件版本 |
| Firebase Emulator 整合測試（選用） | Firebase CLI、Java 21+ |

### 3.2 Run the Game

```powershell
npm.cmd ci --prefix web
npm.cmd run dev:test --prefix web
```

1. 開啟 Vite 顯示的本機網址，加上 `/test?inspect=1`。
2. 選擇月齡、Round 2 及施測順序（例如 B→A）。
3. 完成教學與練習後即可遊玩，Inspect 模式可查看適性選題的候選機率。

不需設定 Firebase，也不會上傳作答資料。

### 3.3 Run Tests

```powershell
npm.cmd test --prefix web
npm.cmd run validate:audio --prefix web
npm.cmd run replay:lr --prefix web
npm.cmd run build --prefix web
npm.cmd run build:test --prefix web
```

完整測試需要 PATH 中可用的 Python；建置輸出為 `web/dist/` 與 `web/dist-test/`。LR replay 可核對實際部署用模型與保存的推論向量。

正式模式的本機模擬器測試、Firebase 設定及整合測試見 [Game Integration Guide](docs/game/LR_INTEGRATION.md)。環境設定範本為 `web/.env.example`，亦可使用根目錄的範本；同名設定以 `web/` 優先。不要使用正式資料庫進行無授權的測試。

部署設定見 [web/vercel.json](web/vercel.json)、[firebase.json](firebase.json) 與 [database.rules.json](database.rules.json)。Vercel Root Directory 為 `web/`、Output Directory 為 `dist`，建置須允許讀取根目錄 `content/` 與 `models/`。正式部署須確認 Firebase 環境設定及目標專案。

## 4. Repository Structure

以下列出主要目錄及交付檔案，省略歷史產物與本機暫存目錄。

```text
AdaptiveLearning/
├── web/                         遊戲、選題邏輯、Firebase 整合與測試
│   ├── src/
│   ├── scripts/
│   └── tests/
├── content/                     題庫、朗讀稿、語音及音效
│   ├── question_bank.json
│   ├── audio/
│   └── sounds/
├── ml/                          Python ML Pipeline
│   ├── configs/
│   ├── scripts/
│   ├── src/adaptive_ml/
│   ├── tests/
│   └── README.md
├── data/
│   ├── generator.py             研究用 SDV 合成資料生成器
│   ├── real/                    Round 1 的 Pipeline 輸入
│   ├── synthetic/               工程測試用合成資料
│   ├── processed/               特徵、混合資料及驗證摘要
│   └── report/real/             Round 1 實驗與模型交付產物
├── models/
│   └── game-lr.json             Round 2 實際使用的凍結模型
├── docs/
│   ├── ml/                      ML 規格、實驗、交接及操作指南
│   ├── game/                    遊戲整合及選題診斷
│   ├── google-sheets/
│   ├── assets/
│   └── final_report.pdf         期末研究報告
├── round1_data.json             Round 1 原始資料副本
├── synthetic_data.json          SDV 合成資料快照
├── round2_data.json              Round 2 原始資料
├── provenance.csv               合成資料來源紀錄
├── final-lr-handoff.zip         最終 LR Python 交付包
├── firebase.json
├── database.rules.json
├── SPEC.md
├── AGENTS.md
└── README.md
```

題庫及題目正解以 [content/question_bank.json](content/question_bank.json) 為準；語音生成清單見 [content/tts-scripts.tsv](content/tts-scripts.tsv)。目前題庫引用 39 個 MP3 音檔。

## 5. Datasets

六模型比較及最終超參數搜尋僅使用 Round 1 真實作答；合成資料只用於最終 LR 全量擬合。

| Dataset | 原始規模 | 納入研究 | 用途 |
|---|---:|---:|---|
| Round 1 Real | 39 場／390 筆 | 22 位／220 筆 | 模型比較、調參、最終重訓 |
| Synthetic | 101 場／1,010 筆 | 48 位模擬幼兒／480 筆 | 最終重訓 |
| Final Combined | — | 70 個資料個案／700 筆 | 最終 LR 擬合 |
| Round 2 Real | 30 位／60 場／600 筆 | A 300 筆、B 300 筆 | 外部驗證、選題策略比較 |

Round 1 與合成快照均依現行題庫版本篩選，排除舊版 `prototype-0.4.2` 的 17 場真實及 53 場合成資料。模擬幼兒不計入實際收案人數。

### 5.1 Data Availability

| 檔案 | 說明 |
|---|---|
| [round1_data.json](round1_data.json) | Round 1 原始匯出副本，也是 SDV 生成流程的資料來源。 |
| [data/real/round1.json](data/real/round1.json) | 與根目錄 Round 1 JSON 逐位元組相同；正式 Round 1 ML Experiment 使用此路徑。 |
| [synthetic_data.json](synthetic_data.json) | 研究使用的合成資料快照。 |
| [round2_data.json](round2_data.json) | Round 2 作答紀錄，不納入 Round 1 模型訓練或調參。 |
| `provenance.csv` | 合成資料來源對照，受資料存取政策約束。 |
| `data/processed/final-cohort-v1/` | 混合資料 manifest 及驗證摘要；700 筆混合資料可由兩份保存的 Round 1／Synthetic 快照重建。 |

**Data access:** 本 repository 為 Private。研究資料仍可能包含間接識別資訊（例如代碼、施測時間及裝置資訊）；資料及交付包僅限經授權的研究、課程驗收與重現用途，不應轉傳或公開。若 clone 後缺少受控檔案，請向專案團隊取得授權副本並放置於上列路徑。身分對照及憑證不得隨交付資料公開。詳見 [Audit Report](docs/ml/AUDIT_REPORT.md)。

## 6. Experiments & Results

### 6.1 Machine Learning Pipeline

| Stage | Description |
|---|---|
| T1–T3 | 資料匯入、合成工程測例及資料驗證 |
| T4–T5 | 答前特徵工程與幼兒層級分組切分 |
| T6–T7 | 六模型訓練及 OOF 評估 |
| T10 | Nested CV 調參、Baseline / Tuned 比較與最終設定搜尋 |
| T8–T9 | 人工選模後全量重訓、凍結交付及遊戲推論 |

Static Feature Set 使用 10 個月齡、題目及題序特徵；Optimized Feature Set 額外包含 5 個同場歷史特徵。特徵只使用當題作答前可取得的資訊。

### 6.2 Round 1 Model Comparison

下表為 220 筆真實作答的 pooled outer-fold OOF Brier Score（越低越好）。所有模型使用相同外折切分。

| Model | Baseline | Tuned |
|---|---:|---:|
| Per-level Mean | 0.080852 | 0.080852 |
| Per-level IRT | **0.077630** | **0.077630** |
| Logistic Regression | 0.084585 | 0.078193 |
| Random Forest | 0.080717 | 0.080320 |
| Static XGBoost | 0.079454 | 0.081654 |
| Optimized XGBoost | 0.081100 | 0.085459 |

Per-level Mean 與 IRT 維持固定設定。IRT 的 Brier Score 最低；綜合 LR 的 Log Loss、ECE、ROC-AUC 及部署需求，最終選擇 Logistic Regression。LR 相對 Baseline 的 Brier 改善約 7.56%，但配對信賴區間仍包含零。

完整評估產物：

- [Baseline Evaluation Report](data/report/real/r1-01/experiment/experiment/comparison/baseline/report/index.html)
- [Tuned Evaluation Report](data/report/real/r1-01/experiment/experiment/comparison/tuned/report/index.html)
- [Paired Bootstrap Intervals](data/report/real/r1-01/experiment/experiment/comparison/paired_bootstrap_intervals.csv)
- [Final Tuning Report](docs/ml/FINAL_TUNING_REPORT.md)

### 6.3 Final Model & Inference

| Item | Setting |
|---|---|
| Model | Logistic Regression |
| Feature Dimension | 15 |
| Hyperparameters | C = 0.1、L2、class_weight = None、lbfgs |
| Preprocessing | Median imputation、standardization |
| Final Tuning Data | 220 real responses |
| Final Training Data | 220 real + 480 synthetic = 700 responses |
| Target Probability | 0.92 |
| Runtime | Frozen parameters，browser-based inference |

| Artifact | Location |
|---|---|
| Game model | [models/game-lr.json](models/game-lr.json) |
| Python v3 handoff | [final-lr-handoff.zip](final-lr-handoff.zip) |
| Delivery receipt | [delivery-receipt.json](web/tests/fixtures/final-lr/delivery-receipt.json) |
| Cross-language vectors | [vectors.json](web/tests/fixtures/final-lr/vectors.json) |
| Reload instructions | [Final Model Handoff](docs/ml/FINAL_MODEL_HANDOFF.md) |

既有驗收已通過 v3 重載與遊戲參數核對。15 筆 Python／JS vectors 的最大預測差為 0；700 筆資料的 sklearn／遊戲 JSON 最大預測差為 2.22e-16。

歷史 v2 Bundle 使用 220 筆真實資料，並非 Round 2 實際使用的混合資料 v3 模型。

### 6.4 Round 2 External Validation & Adaptive Assessment

| Metric | Result |
|---|---:|
| Condition A — Brier Score | 0.108 |
| Condition A — ROC-AUC | 0.648 |
| Condition A — Observed Accuracy | 87.7% |
| Condition B — Observed Accuracy | 91.3% |
| Condition B — Mean Predicted Accuracy | 92.7% |
| Paired Accuracy Difference (B − A) | +3.7 percentage points |

兩條件的正確率差異之 95% CI 為 −1.0 至 8.7 percentage points，尚不足以確認適性選題的表現優於固定選題。完整結果、圖表及限制請見 [Final Research Report](docs/final_report.pdf)。

### 6.5 Reproducing Results

以下示範從根目錄進行工程驗證與研究重現。完整流程、輸入契約、設定與驗收指令請參考 [ML README](ml/README.md) 與各操作指南。新實驗須使用尚不存在的輸出目錄，避免覆寫已保存的正式結果。

**Install and verify the ML pipeline**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e './ml[dev]'
python -m pip check
.\ml\scripts\run-synthetic.ps1 -Children 15 -Budget smoke -ExperimentConfig .\ml\configs\experiment_smoke.json
```

此步使用工程測例，不是研究用 SDV 資料。

**Reproduce Round 1 model comparison**

```powershell
.\ml\scripts\run-real.ps1 -Stage Experiment -InputPath data/real/round1.json -Format root -Budget full `
    -ExperimentConfig data/report/real/r1-01/experiment-config.json `
    -OutputDir data/report/real/reproduce-01
```

需要經授權的 Round 1 資料。正式實驗的操作方式、調參結果與人工核准流程詳見 [Experiment Guide](docs/ml/EXPERIMENT_GUIDE.md)。此指令經現行參數核對，未於最終文件整理階段重跑完整 Nested CV。

**Rebuild the combined training dataset**

```powershell
python ml/scripts/prepare-final-cohort.py --real data/real/round1.json `
    --synthetic synthetic_data.json --out data/processed/reproduce-01
```

使用保存快照重建 700 筆混合資料；研究用 SDV generator 為 [data/generator.py](data/generator.py)。生成方式、混合資料驗證及最終 Refit 見 [Data Augmentation Guide](docs/ml/DATA_AUGMENTATION_DEVELOPMENT_GUIDE.md)。

**Reproduce Round 2 metrics**

```powershell
python docs/ml/round2/bootstrap_ci.py
```

使用 `round2_data.json` 與凍結模型重算 6.4 的指標，並以幼兒為單位重抽樣 2,000 次計算 95% CI。0.92 目標的門檻掃描及瀏覽器實玩摘要見 [Round 2 Analysis](docs/ml/round2/README.md)。

**Verify the final model**

```powershell
npm.cmd run replay:lr --prefix web
```

Python 重載須使用可信的 v3 交付包及與 Bundle 相符的 CPython 3.13.7 和套件版本。依 [Final Model Handoff](docs/ml/FINAL_MODEL_HANDOFF.md) 建立環境、解壓、驗證並重播參考推論，不需要重新訓練。

**Regression tests**

```powershell
.\ml\scripts\test-automatic.ps1 -SkipInstall -Cleanup
```

#### Reproducibility limitations

- SDV 原始生成環境未完整保存；使用保存的快照可重建混合資料，但重新生成合成資料不保證逐筆一致。
- 歷史實驗與現行跨平台分折實作的分派可能不同；歷史核准的 Final Tuning Brier 為 0.078423，跨平台修復後核對值為 0.077801。兩者不是 Round 1 outer OOF 或 Round 2 外部驗證分數。
- Round 2 的 Brier、AUC、正確率及 bootstrap CI 可由 [docs/ml/round2/](docs/ml/round2/) 的腳本重現；報告圖表的繪圖程式未隨 repo 交付，圖表以期末報告為準。
- 受控資料及 Python Bundle 僅限授權使用者存取。

## 7. Documentation

| Document | Purpose |
|---|---|
| [Final Research Report](docs/final_report.pdf) | 研究方法、模型比較、Round 2 分析及研究限制 |
| [ML README](ml/README.md) | ML Pipeline 架構、T1–T10、環境及驗收 |
| [Experiment Guide](docs/ml/EXPERIMENT_GUIDE.md) | Round 1 實驗、Nested CV、模型比較與人工核准 |
| [Data Augmentation Guide](docs/ml/DATA_AUGMENTATION_DEVELOPMENT_GUIDE.md) | SDV 生成、混合資料準備及重訓 |
| [Final Tuning Report](docs/ml/FINAL_TUNING_REPORT.md) | 模型比較、最終 LR 調參與研究證據 |
| [Final Model Handoff](docs/ml/FINAL_MODEL_HANDOFF.md) | v3 模型交付、環境、重載與驗證 |
| [Inference Integration Guide](docs/ml/INFERENCE_INTEGRATION_GUIDE.md) | Python Inference API、CLI 與 test vectors |
| [Game Integration Guide](docs/game/LR_INTEGRATION.md) | 遊戲整合、試玩、診斷及測試 |
| [SPEC](SPEC.md) | 遊戲與研究系統規格 |
| [Audit Report](docs/ml/AUDIT_REPORT.md) | 交付審查、資料存取及重現限制 |
