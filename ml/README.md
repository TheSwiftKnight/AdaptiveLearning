# Adaptive Learning — ML Pipeline

### 角色交接導覽

| 角色 | 先讀 | 操作與交付 |
|---|---|---|
| Training / Experiment | Experiment Guide 第 2–3 章、Research Decisions | 執行 Experiment，保存完整 run，提供經檢查的彙總結果 |
| Research Report | Research Decisions、Experiment Guide 第 3 章 Step 3 | 分析 outer OOF、配對 CI、校準與冷啟動；共同選模，不需要重訓 |
| Final Tuning / Freeze | Experiment Guide 第 3 章 Step 4–7 | 在原受控訓練電腦接續 FinalTuning、人工確認及 Delivery，交付 Bundle、vectors、可信 receipt |
| Game / Inference | Inference Integration Guide | 使用配對 Bundle 及向量做 feature/prediction parity，再整合遊戲 |

Git 僅保留 `data/real/` 與 `data/report/real/` 的 .gitkeep。前者存放使用者提供的授權匯出，後者在執行後存放受控 run。測試產物可在保存驗收摘要及所需工程模型後刪除。現行 Experiment receipt 保存 `data_root` 絕對路徑，跨電腦續跑尚未驗證；原機可直接續跑，換機交接與路徑處理見 [Experiment Guide Step 7](../docs/ml/EXPERIMENT_GUIDE.md#step-7--保留產物及交接)。報告與推論端只需各自所需的經檢查產物。

## 1. Overall Architecture

本模組負責預測幼兒的答對機率，包含資料處理、六種模型的訓練與評估、自動調參，以及凍結模型與遊戲端推論介面。Synthetic 資料供工程驗證，Real 資料供後續研究。

**工程狀態：** T1–T10 已通過完整驗收；合格當前 Real R1 可用既有三階段完成六模型比較、人工確認及子集交付。

![Round 1 ML pipeline 架構圖](../docs/assets/image.png)

### T1–T10 Task Description Table

| Task | 工作內容 | 主要輸出 |
|---|---|---|
| T1 · Data Ingestion | 攤平 Firebase JSON，保留來源與欄位存在狀態。 | 作答、場次索引、匯入摘要 |
| T2 · Synthetic Data Generation | 按題庫、出題計畫與 seed 生成虛構作答。 | 合成 JSON 與來源 manifest |
| T3 · Validation & Cleaning | 核對題庫、作答與場次資格，隔離異常。 | 乾淨資料與品質報告 |
| T4 · Feature Engineering | 依幼兒、題目與同場答前歷史建立 15 欄特徵。 | 特徵資料、schema 與指紋 |
| T5 · GroupKFold Splitting | 依 `child_id` 建立六模型共用的外折。 | 幼兒／作答切分及報告 |
| T6 · Baseline Training | 逐折擬合六種固定配置模型。 | Baseline 折模型及 OOF |
| T7 · Evaluation | 比較逐題與固定前綴預測、校準和幼兒 bootstrap 區間。 | Canonical 表與離線 HTML／CSV／SVG |
| T8 · Refit & Freeze | 依明示設定或核准證據全量重訓、驗證並凍結。 | Model Bundle 與匯出版本 |
| T9 · Inference | 以凍結模型及同場答前歷史推論候選題。 | 答對機率、適用的 IRT 診斷及跨語言向量 |
| T10 · Experiment Interface | 執行 Nested Search、T7 配對比較、人工選模後的最終搜尋與核准交接。 | Tuned run、比較報告、最終搜尋證據與核准請求 |

### Synthetic／Real Workflow

```mermaid
flowchart TD
    START[ML Pipeline] --> S1
    START --> R1
    subgraph S["Synthetic — Engineering Validation"]
        S1[T2 Generate Synthetic Data] --> S2[T1 / T3–T5 Data Preparation]
        S2 --> S3[T6 / T10 Baseline and Nested CV]
        S3 --> S4[T7 Model Comparison]
        S4 --> S5[Explicit Engineering Model Selection]
        S5 --> S6[Final Tuning and Test Approval]
        S6 --> S7[T8 Engineering Bundle]
        S7 --> S8[T9 Inference Validation]
    end
    subgraph R["Real — Research Workflow"]
        R1[Round 1 Firebase Export] --> R2[T1 / T3–T5 Data Preparation]
        R2 --> R3[T6 / T10 Baseline and Nested CV]
        R3 --> R4[T7 Model Comparison]
        R4 --> R5[Manual Model Selection]
        R5 --> R6[Final Tuning]
        R6 --> R7{Confirm Final Configuration}
        R7 -->|Not approved| R8[Stop / Review]
        R7 -->|Approved| R9[T8 Refit and Freeze]
        R9 --> R10[T9 Inference and Round 2 Integration]
    end
```

未指定 `-ExperimentConfig` 時，腳本執行既有 Baseline 流程；Synthetic 的 T10 流程可在比較報告後停止，也可繼續工程交付。正式 Research Delivery 讀取 FinalTuningRun 的 `approval.json`。

## 2. File Structure & Documentation

### 2.1 File Structure

```text
ml/
├── pyproject.toml         套件、依賴與 adaptive-ml 入口
├── configs/               Full／Smoke 訓練、評估與實驗設定
├── scripts/               PowerShell 流程、驗證與推論向量工具
├── src/adaptive_ml/
│   ├── data/              生成、匯入、清理與幼兒分折
│   ├── features/          同場答前特徵與資料集
│   ├── models/            六模型、固定設定與逐折訓練
│   ├── evaluation/        Sequential、Cold-start 與配對評估
│   ├── experiments/       Nested CV、最終調參與核准綁定
│   └── delivery/          全量重訓、Bundle 與本機推論
└── tests/                 自動測試與 fixtures
```

### 2.2 Documentation

| docs/ml 文件 | 何時查閱 |
|---|---|
| [EXPERIMENT_GUIDE.md](../docs/ml/EXPERIMENT_GUIDE.md) | 設定搜尋空間、執行實驗、讀比較報告及交接核准。 |
| [INFERENCE_INTEGRATION_GUIDE.md](../docs/ml/INFERENCE_INTEGRATION_GUIDE.md) | 串接 T9 推論、準備請求與重播測試向量。 |
| [DATA_SCHEMA.md](../docs/ml/DATA_SCHEMA.md) | 核對各階段的輸入、輸出欄位及指紋綁定。 |
| [VALIDATION_POLICY.md](../docs/ml/VALIDATION_POLICY.md) | 判讀清理規則、異常與場次資格。 |
| [RESEARCH_DECISIONS.md](../docs/ml/RESEARCH_DECISIONS.md) | 查詢已核准方法與待決的研究政策。 |
| [VERSION_MANAGEMENT.md](../docs/ml/VERSION_MANAGEMENT.md) | 確認題庫、出題表及產物的版本關係。 |
| [AUDIT_REPORT.md](../docs/ml/AUDIT_REPORT.md) | 查閱相容性分析與稽核風險。 |
| [IMPLEMENTATION_PLAN.md](../docs/ml/IMPLEMENTATION_PLAN.md) | 查閱任務相依、Checkpoint 與驗收門檻。 |
| [DEVELOPMENT_PROGRESS.md](../docs/ml/DEVELOPMENT_PROGRESS.md) | 查詢實測結果、目前進度及待辦事項。 |

<a id="3-usage--acceptance"></a>

## 3. Usage Guide

所有 PowerShell 指令均從 repository 根目錄執行。若不確定要使用哪個入口，先看下表。

| 目的 | 使用方式 |
|---|---|
| 檢查程式是否正常 | `test-automatic.ps1` |
| 使用合成資料測試模型與整套流程 | `run-synthetic.ps1` |
| 使用實際 Round 1 資料進行實驗 | `run-real.ps1` |
| 單獨執行某個 Task | `adaptive-ml <command>` |
| 使用已凍結的模型 | [Inference Integration Guide](../docs/ml/INFERENCE_INTEGRATION_GUIDE.md) |

### Run Directory

每次執行 Pipeline 時，系統會自動建立一個獨立的輸出目錄，以執行時間命名，避免覆蓋先前的實驗結果。

本文中的 `<run>` 代表該次執行所建立的目錄名稱。

| Pipeline | 命名格式 | 範例 |
|---|---|---|
| Automatic | `yyyyMMdd-HHmmss` | `20261207-184134` |
| Synthetic | `yyyyMMdd-HHmmss-<budget>-n<children>-seed<seed>` | `20261207-184905-both-n140-seed42` |
| Real | `yyyyMMdd-HHmmss-<budget>-<stage>`（Experiment/Baseline）；FinalTuning/Delivery 使用 stage 後綴 | `20261207-190000-full-experiment` |

所有執行結果預設儲存在：

```text
data/report/
├── automatic/<run>/
├── synthetic/<run>/
└── real/<run>/
```

每次執行結束後，終端會顯示實際輸出路徑。也可以透過 `-OutputDir` 自訂輸出目錄，但指定的目錄必須尚未存在，且父目錄必須已存在。

### 3.1 Environment Setup

需要 Python 3.11+ 與 PowerShell。選定 Python 環境後執行：

```powershell
python -m pip install -e './ml[dev]'
python -m pip check
adaptive-ml --help
```

僅執行 pipeline 可安裝 `./ml`。若 PowerShell 阻擋腳本，可在允許的工作階段執行 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force`。

### 3.2 Automated Tests

```powershell
.\ml\scripts\test-automatic.ps1 -SkipInstall -Cleanup
```

| 選項 | 用途 |
|---|---|
| `-SkipInstall` | 已安裝開發依賴時跳過安裝 |
| `-Scope Experiment` | 僅測試 T10；省略時執行完整回歸 |
| `-Cleanup` / `-KeepTemp` | 成功後清理暫存（預設）或保留暫存；互斥 |

輸出：`data/report/automatic/<run>/`，包含 `report.txt`、`junit.xml` 和 `logs/`。Research Gate 簡化後完整工程基準為 728/728 tests passed；歷次結果見 Development Progress。

### 3.3 Synthetic Data Pipeline

**快速試跑 T10（15 人）：**

```powershell
.\ml\scripts\run-synthetic.ps1 -Children 15 -Budget smoke `
    -ExperimentConfig .\ml\configs\experiment_smoke.json
```

**完整工程驗收（140 人，含模型交付）：**

```powershell
.\ml\scripts\run-synthetic.ps1 -Children 140 -Seed 42 -Budget both `
    -ExperimentConfig .\ml\configs\experiment_full.json `
    -EngineeringApprovalFixture -EngineeringModels random_forest,xgboost_optimized -Cleanup
```

| 選項 | 用途 |
|---|---|
| `-Children` / `-Seed` | 人數、隨機種子（預設 140、42） |
| `-Budget` | `full`（預設）、`smoke` 或 `both` |
| `-ExperimentConfig` | 啟用 T10；省略則只執行 Baseline |
| `-EngineeringApprovalFixture` / `-EngineeringModels` | 明示工程測試模型並演練核准及交付，非正式研究核准 |
| `-Cleanup` | 成功後清理可重建的中間檔；預設保留 |

輸出：`data/report/synthetic/<run>/`。`both` 共用資料與外折，T10 只依指定 Config 執行一次 Nested Search。

### 3.4 Real Data Pipeline

**執行六模型比較：** 將授權匯出放在 `data/real/`；先建立 `data/report/real/r1-01/`，複製現有 Full Config 為 `experiment-config.json`，並設 `purpose=research`。

```powershell
.\ml\scripts\run-real.ps1 -Stage Experiment `
    -InputPath '.\data\real\round1.json' -Format root -Budget full `
    -ExperimentConfig .\data\report\real\r1-01\experiment-config.json `
    -OutputDir .\data\report\real\r1-01\experiment
```

| Stage | 用途 |
|---|---|
| `Baseline`（預設） | 固定設定的六模型評估 |
| `Experiment` | Baseline + Nested CV + 比較報告 |
| `FinalTuning` | 人工選模後，以完整資料搜尋最終配置 |
| `Delivery` | 核對人工核准後重訓與交付 |

輸出：`data/report/real/<run>/`，保留全部產物。`-Format` 支援 `auto`（預設）、`root`、`sessions`、`single`；測試樣本須明示 `-Fixture`。各階段操作與核准方式見 [Experiment Guide](../docs/ml/EXPERIMENT_GUIDE.md)。`approval.json` 預設放在 `final-tuning/`；Delivery 驗證完整證據並在 `delivery/v2-bundle/` 發布核准模型。

### 3.5 CLI Reference

上述腳本已整合各 Task。需要單獨操作時，用 `adaptive-ml <command> --help` 查閱完整參數。

| 指令 | 用途 |
|---|---|
| `generate` | 建立 Round 1 合成測試資料。 |
| `ingest` | 讀入 Firebase JSON 並攤平成逐題作答。 |
| `validate` | 檢查欄位、題目、正誤及場次資格。 |
| `features` | 為合格的 Round 1 作答建立模型輸入，歷史特徵只使用該題之前的作答。 |
| `split` | 依幼兒劃分各折的訓練集和測試集。 |
| `train` | 沿用已建立的分組做交叉驗證訓練。 |
| `evaluate` | 用保存的 held-out OOF 評估 Sequential，或重載各折模型做 Cold-start 評估。 |
| `validate-experiment-config` | 核對 T10 設定。 |
| `train-nested` | 重用外折執行 Nested Group CV。 |
| `compare-experiment` | 在共同評估鍵比較 Baseline 與 Tuned。 |
| `tune-final` | 在全資料針對人工指定模型搜尋。 |
| `request-approval` | 建立待人工核准的請求。 |
| `refit-approved` | 核對人工核准後重訓與匯出。 |
| `refit` | 對 Synthetic／Fixture T4 全量重訓、匯出並驗證預測一致性。 |
| `validate-bundle` | 核對 manifest、檔案雜湊、題庫、特徵契約與環境。 |
| `reload-bundle` | 先完成完整性檢查，再重載已擬合模型並檢查狀態。 |
| `predict` | 使用可信 v1 Engineering 或 v2 Engineering／Research Bundle 對同場當題的候選題推論。 |

產物指令以 `--out` 指定新位置；驗證、重載與推論結果輸出至 stdout。僅在本機模型來源可信且目錄於載入期間穩定時使用 `--trusted-local`。`--expected-model-version` 取自可信的匯出紀錄。推論輸入及輸出見 [Inference Integration Guide](../docs/ml/INFERENCE_INTEGRATION_GUIDE.md)。

### 3.6 Output Artifacts

每次執行使用新的 run 目錄。三支腳本皆支援 `-Help` 和 `-OutputDir`（父目錄須存在，目標不得存在）。失敗時保留診斷；真實資料與逐筆紀錄須保存在受控本機位置。

| 位置（相對於 run） | 內容 |
|---|---|
| `report.txt`、`logs/` | 執行結果、耗時及原始日誌 |
| `junit.xml` | Automatic 測試結果 |
| `features/`、`folds/`、`models-<budget>/` | 特徵、切分與 Baseline 折模型 |
| `evaluation-<budget>/report/index.html` | Baseline HTML 評估報告 |
| `experiment/comparison/` | T10 Baseline／Tuned 報告及配對比較 |
| `engineering-bundle-<budget>/` | Synthetic Baseline 模型 Bundle |
| `inference-vectors-<budget>.json` | Baseline 跨語言測試向量 |
| `experiment/` | T10 搜尋、比較及選用的工程核准、v2 Bundle 與向量 |

Synthetic 使用 `-Cleanup` 後，部分資料與 Baseline 折模型需要重建，報告、主 Bundle、向量及 T10 experiment 產物仍保留。詳細輸出格式見 Data Schema。

## 4. Version Information

| 階段 | 現行版本或識別方式 |
|---|---|
| T1 匯入 | 保留來源檔案雜湊與原始題庫版號；當前題庫及出題表為 `prototype-0.5.0`。 |
| T2 生成／T3 清理 | Generator `round1-v1`；Validation Policy `m1-v2`。 |
| T4 特徵／T5 分折 | Feature Schema `m2-v1`；T5 的 `split_fingerprint` 綁定 T4、分組配置、實際 splitter 版本與折次。 |
| T6 訓練 | `t6-config-v5`、`t6-artifacts-v1`；參數格式 `t6-per-level-mean-v1`、`t6-per-level-irt-v1`。 |
| T7 評估 | `t7-config-v1`、`t7-artifacts-v1`、`t7-report-v1`；執行識別為 `t7-<mode>-v2`。 |
| T8 重訓與匯出 | 固定設定 `t8-refit-v1`、`t8-engineering-bundle-v1`；核准設定 `t8-approved-refit-v2`、`t8-engineering-bundle-v2`。 |
| T9 推論 | 請求／回應 `t9-inference-v1`；跨語言向量 `t9-cross-language-v1`、`t9-cross-language-v2`。 |
| T10 實驗 | `t10-experiment-v1`、`t10-tuned-artifacts-v1`、`t10-comparison-v1`、`t10-final-tuning-v1`、`t10-manual-approval-v1`。 |

