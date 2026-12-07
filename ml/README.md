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
| T7 | Model Evaluation Report, Figures & Data | 每次實驗依實際模型集合自動交付 HTML、CSV、SVG 及統計分析。 | Completed |
| T8 | Engineering Bundle | A–D 工程驗收完成。正式選模、Research Bundle、正式 boosting rounds 與部署格式均為 Pending。 | Completed |
| T9 | Inference Module & Integration Guide | A–D 工程驗收完成。提供 Python 參考實作、輸入輸出契約、操作手冊與跨語言 test vectors。TypeScript 移植為 Pending，由遊戲端組員接續適性選題與整合。 | Completed |
| T10 | Experiment Guide & Interface | 透過 Config、CLI 與既有 scripts 免改原始碼執行及比較實驗。P0 為固定 baseline 比較、調參與模型子集比較，P1 為特徵消融與 seed 敏感度，P2 的學習曲線與合成資料擴增待核准。 | Pending |


## 2. File Structure

```text
ml/
├── pyproject.toml                    # Python 套件依賴、CLI 入口及測試設定
├── configs/
│   ├── training_full.json            # 完整規模的模型訓練設定
│   ├── training_smoke.json           # 小規模的快速訓練驗證設定
│   ├── evaluation_full.json          # Full 工程評估 profile
│   └── evaluation_smoke.json         # Smoke 工程評估 profile
├── scripts/
│   ├── test-automatic.ps1             # 安裝或確認 Python 環境並執行 ML 回歸
│   ├── run-synthetic.ps1              # 生成資料並執行端到端工程驗收
│   ├── run-real.ps1                   # 從本機 Firebase 匯出執行工程 pipeline
│   ├── _common.ps1                    # 共用階段、原始 log、報告與 pipeline 呼叫
│   ├── _verify-pipeline.py            # 獨立核對合成資料、評估、工程 Bundle 與推論
│   └── generate-inference-vectors.py  # 由可信的凍結 Bundle 生成跨語言測試向量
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
│   ├── models/
│   │   ├── __init__.py               # 標示模型訓練套件
│   │   ├── artifacts.py              # 保存訓練結果、核對檔案完整性並重載模型
│   │   ├── config.py                 # 讀取訓練設定並檢查資料是否符合用途
│   │   ├── inputs.py                 # 建立特徵矩陣與標籤，檢查預測機率
│   │   ├── irt.py                    # 校準五關難度並依同場答前歷史預測
│   │   ├── mean.py                   # 根據各難度的訓練答對比例預測答對機率
│   │   ├── sklearn_models.py         # 訓練 LR 和 RF，管理補值、標準化及模型重載
│   │   ├── registry.py               # 記錄各模型使用的輸入格式與可用狀態
│   │   ├── train.py                  # 依交叉驗證分組訓練模型並保存測試集預測
│   │   └── xgboost_models.py         # 執行兩版 XGBoost 的分組選輪、完整重訓與重載
│   ├── delivery/                   # T8 指定模型全量重訓與本機工程交付
│   │   ├── refit.py                # 驗證 T4 並訓練明示的模型
│   │   ├── bundle.py               # 原子發布 Engineering Bundle
│   │   ├── reload.py               # 檢查完整性及可信本機重載
│   │   ├── parity.py               # 核對匯出前後的機率及 IRT 診斷
│   │   ├── inference.py            # 用記憶體中的凍結模型批次推論
│   │   └── inference_contract.py   # 驗證 JSON／Python 請求與推論結果
│   └── evaluation/
│       ├── __init__.py               # 標示評估套件
│       ├── cold_start.py             # 重載各折模型，以固定前綴預測 Q6–Q10
│       ├── config.py                 # 解析固定的工程評估政策
│       ├── inputs.py                 # 驗證完整 T6 run 並依作答鍵對齊 OOF
│       ├── metrics.py                # 計算機率指標、校準及直方圖
│       ├── comparison.py             # 計算配對差值及核對 XGBoost 診斷
│       ├── bootstrap.py              # 幼兒抽樣與配對信賴區間
│       ├── sequential.py             # 彙總逐題預測指標與分母
│       ├── report.py                 # 發布 canonical 表及語意指紋
│       ├── presentation.py           # 以 canonical 表產出離線 HTML、CSV 與 SVG
│       └── runner.py                 # 驗證輸入並原子發布評估結果
└── tests/
    ├── conftest.py                   # 提供共用題庫、出題計畫與作答測試資料
    ├── fixtures/metadata/prototype-0.4.2/ # 歷史題庫、出題計畫與來源紀錄
    ├── test_bank_compatibility.py    # 核對新版工程資料及兩版的隔離行為
    ├── test_bundle.py                # 驗證工程匯出、完整性與發布防護
    ├── test_bundle_reload.py         # 驗證重載、預測一致性及 IRT 跨語言相容
    ├── test_cli.py                   # 測試生成、匯入及驗證指令如何傳遞和檢查資料
    ├── test_current_metadata.py      # 測試預設題庫與出題計畫的定位、版本及題型檢查
    ├── test_delivery_cli.py          # 驗證 T8 CLI、六模型重現性與拒絕路徑
    ├── test_inference_cli.py         # 核對 JSON 輸入輸出及錯誤契約
    ├── test_evaluation_cold_start.py # 驗證固定前綴、模型重載、共同覆蓋及重現性
    ├── test_evaluation_bootstrap.py  # 驗證群集重數、配對及未定義區間
    ├── test_evaluation_inputs.py     # 測試訓練產物綁定、完整性和逐鍵對齊
    ├── test_evaluation_metrics.py    # 驗證設定、機率指標及校準邊界
    ├── test_evaluation_runner.py     # 驗證彙總、比較、CLI、重現性及發布
    ├── test_feature_dataset.py       # 測試特徵資料集建立、場次資格和輸入版本檢查
    ├── test_features.py              # 測試特徵計算與是否誤用當題或後續作答
    ├── test_ingest.py                # 測試不同 Firebase JSON 格式的匯入
    ├── test_irt.py                   # 核對 IRT 校準、場次隔離、重載與 Python／TypeScript 一致性
    ├── test_mean.py                  # 核對各難度答對率、平滑及缺少某難度的訓練資料時的處理
    ├── test_sklearn_models.py        # 核對 LR／RF 前處理、訓練、重載及測試資料隔離
    ├── test_policy_compatibility.py  # 測試各版驗證規則如何處理舊資料與異常場次
    ├── test_refit.py                 # 驗證全量重訓、來源及固定輪數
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

以下 PowerShell 指令從儲存庫根目錄執行。三支腳本皆可加 `-Help` 查看參數。

### 3.1 Environment Setup

需要 Python 3.11+ 和 pip。先選定要使用的 Python 環境。跑自動測試時由腳本安裝開發依賴。只需使用 pipeline 或單一 CLI 階段時，可安裝執行依賴。

```powershell
python -m pip install -e ./ml
python -m pip check
adaptive-ml --help
```

預期 pip 回報 `No broken requirements found.`。

### 3.2 CLI Reference

開發者可用 `adaptive-ml <指令> --help` 查詢完整參數。產生檔案的指令需要 `--out` 指定新目錄。

| 指令 | 用途 | 輸入與重點參數 | 輸出 |
|---|---|---|---|
| `generate` | 建立 Round 1 合成測試資料。 | 題庫及出題計畫。以 `--children` 指定人數、`--seed` 固定隨機種子。用 `--anomaly` 或 `--all-anomalies` 生成異常案例。 | `round1.json` 和記錄生成設定的 `round1.manifest.json`。 |
| `ingest` | 讀入 Firebase JSON 並攤平成逐題作答。 | `--input` 可指定多個檔案，各檔重複寫一次參數。必須標示 `--source-kind`。`--format` 預設為 `auto`，也可指定 `root`、`sessions` 或 `single`。 | 逐題作答 `raw_responses.jsonl`、場次索引與匯入摘要。 |
| `validate` | 檢查欄位、題目、正誤及場次資格。 | `--input` 指向匯入目錄。`--long-rt-seconds` 可調整長反應時間的警示門檻，預設 60 秒。 | 通過驗證的作答 `cleaned.jsonl`、場次與異常記錄，以及 `quality_report.json`。 |
| `features` | 為合格的 Round 1 作答建立模型輸入，歷史特徵只使用該題之前的作答。 | `--input` 指向驗證目錄，`--source-kind` 必須與匯入時一致。 | `features.jsonl`、特徵欄位定義及統計報告。 |
| `split` | 依幼兒劃分各折的訓練集和測試集。 | `--input` 指向特徵目錄。`--mode formal` 為預設，固定五折且至少要有五位幼兒。`--mode smoke` 供小樣本試跑，可用 `--n-splits` 指定 2–5 折，幼兒數不足時會縮減折數，至少需要兩位幼兒。 | 幼兒及作答的測試折對照表，以及 `split_report.json`。 |
| `train` | 沿用已建立的分組做交叉驗證訓練。 | `--input` 和 `--folds` 須指向同一次特徵資料集及其分折，並提供 `--config` 和 `--purpose engineering` 或 `--purpose research`。預設執行設定檔中的全部模型，可用 `--models` 指定子集。 | 各折模型、OOF 預測與訓練報告。 |
| `evaluate` | 用保存的 held-out OOF 評估 Sequential，或重載各折模型做 Cold-start 評估。 | 提供相互綁定的 `--input`、`--folds`、`--training`、`--config` 及 `--purpose engineering`。模式為 `--mode sequential`（預設）、`cold-start` 或 `both`。可用 `--models` 指定已訓練模型的子集。 | 依模式輸出 Sequential 或 Cold-start 指標與資料。各模式皆產出 pooled／配對 bootstrap 區間、離線 HTML／CSV／SVG 及 manifest。 |
| `refit` | 對 Synthetic／Fixture T4 全量重訓、匯出並驗證預測一致性。 | `--input` 指向 T4。明示 `--config`、`--purpose engineering`、`--models`，各指定的 XGBoost 需提供一次 `--xgboost-rounds MODEL_ID=INTEGER`。 | Engineering Bundle 與 stdout JSON 匯出紀錄，含 `model_version`。 |
| `validate-bundle` | 核對 manifest、檔案雜湊、題庫、特徵契約與環境。 | `--input`、`--expected-model-version`、`--trusted-local`。 | stdout JSON 結果。 |
| `reload-bundle` | 先完成完整性檢查，再重載已擬合模型並檢查狀態。 | 同 `validate-bundle`。 | stdout JSON 結果及已重載模型 ID。 |
| `predict` | 使用可信 Engineering Bundle 對同場當題的候選題推論。 | 同 `reload-bundle`，另加 `--request <JSON檔>` 或 `--request -` 讀取標準輸入。 | stdout 一筆 `t9-inference-v1` JSON。錯誤用 stderr 並回傳 2。 |

- `--source-kind` 可用 `synthetic`（合成資料）、`real`（實際匯出）或 `fixture`（固定測試樣本）。`ingest` 的 `--manifest` 和 `--session-id` 只可搭配單一輸入。
- `generate` 與 `validate` 預設使用 `content/question_bank.json` 和 `web/src/setup/question-plans.json`。工程測試可用 `--bank`、`--plans` 各指定一份檔案，兩者的題庫版本須一致。`validate --no-plans` 可略過出題計畫比對。
- 可用模型為 `per_level_mean`、`logistic_regression`、`random_forest`、`xgboost_static`、`xgboost_optimized`、`per_level_irt`。訓練的 `research` 要求符合資格的當前真實資料、正式五折、完整預算與全六模型。T7 的 `evaluate` 各模式目前僅接受 `engineering`。
- T8 三個指令皆可用 `--bank` 明示題庫，預設使用 repo 當前題庫。重載的預期版本取自可信匯出紀錄，`--trusted-local` 表示呼叫端確認目錄可信且在載入期間保持穩定。工程輪數須介於 1 與所用 profile 的 `max_rounds`。Research Gate 維持封鎖。

```powershell
$features = 'path/to/synthetic-run/features'
$bundle = 'data/report/engineering-subset'
$receipt = adaptive-ml refit --input $features --out $bundle --config ml/configs/training_smoke.json --purpose engineering --models per_level_mean xgboost_static --xgboost-rounds xgboost_static=2 | ConvertFrom-Json
adaptive-ml validate-bundle --input $bundle --expected-model-version $receipt.model_version --trusted-local
adaptive-ml reload-bundle --input $bundle --expected-model-version $receipt.model_version --trusted-local
```

已持有 Bundle 與可信匯出版本時，可直接執行 `adaptive-ml predict --input $bundle --expected-model-version $version --trusted-local --request request.json`。完整請求範例與向量重播方式見 [Inference Integration Guide](../docs/ml/INFERENCE_INTEGRATION_GUIDE.md)。

### 3.3 Automated Tests

```powershell
.\ml\scripts\test-automatic.ps1
.\ml\scripts\test-automatic.ps1 -KeepTemp
```

若 Windows PowerShell 的執行政策阻擋腳本，可在目前終端執行下列命令。設定只對該 PowerShell process 生效，新終端可能需要重新執行。

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
```

也可為單次執行啟動獨立 process。若組織 Group Policy 有限制，依該政策操作。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ".\ml\scripts\test-automatic.ps1"
```

- 在目前 Python 環境安裝 `./ml[dev]`、執行 `pip check`，並記錄 Python 路徑和套件版本。已安裝開發依賴時可加 `-SkipInstall`。
- 執行完整 ML pytest 回歸，涵蓋 T8 Synthetic 六模型與 Fixture 子集、CLI 防護、預測一致性及 Bundle 重現性。T9 推論契約、Python API 與 CLI 亦納入回歸。Regression Baseline 為 **677 passed，0 failed/errors/skipped**，Automatic Cleanup 通過。成功以 pytest 退出碼及結果判定。 [現行開發進度](../docs/ml/DEVELOPMENT_PROGRESS.md)
- 終端顯示 pytest 已完成數、收集總數、百分比、通過／失敗／錯誤數及耗時。彙總仍以 JUnit XML 為準，原始 pytest 輸出與計數快照分別保存於 `logs/Regression.log` 及 `logs/pytest-progress.txt`。
- 預設輸出到 `data/report/automatic/`。pytest 使用 `-p no:cacheprovider`、`--basetemp <run>/pytest-temp` 和 `--junitxml <run>/junit.xml`。
- 測試成功後預設或明確指定 `-Cleanup` 都會移除本次 pytest 暫存。可用 `-KeepTemp` 保留，兩個選項互斥。流程失敗時會保留暫存供除錯。
- 保留 `report.txt`、`junit.xml` 與 `logs/`。報告列出實際蒐集數、測試結果、失敗名稱及耗時。原始輸出見 `logs/Regression.log`。

<a id="36-manual-acceptance"></a>
<a id="37-t6-checkpoint-a-驗收"></a>
<a id="37-t6-model-training-acceptance"></a>

### 3.4 Synthetic Data Pipeline

```powershell
.\ml\scripts\run-synthetic.ps1 -Budget both
.\ml\scripts\run-synthetic.ps1 -Budget both -Cleanup
```

- 依當前題庫與出題表生成資料，執行匯入、清理、特徵、五折、訓練及 `evaluate --mode both`。預設 `-Children 140 -Seed 42 -Budget full`。可指定 `-Budget smoke` 或 `-Budget both`，後者共用同一批特徵與五折。
- 標準資料為 140 人、140 場、1,400 筆，787 對、613 錯、0 場非預期拒絕。Full／Smoke 各驗證六模型、五折、30 份 fold model、8,400 筆 Sequential OOF、12,600 筆 Cold-start 預測（每模型、每 k 各 700 筆）、2,268 筆 Cold-start 指標及 574 筆 pooled／配對區間。固定種子 42，Full 重抽樣 1,000 次，Smoke 50 次。校準區間筆數依有效箱核對；本次標準六模型 Full／Smoke 各為 481 筆校準區間、7 CSV、21 SVG、1 HTML。
- 獨立核對資料、特徵缺值、幼兒分組、模型重載、Sequential 指標及配對，並核對固定 `k=0、3、5` 的共同 Q6–Q10 覆蓋、Cold-start 指標、產物雜湊，以及 Per-level Mean 與 Static XGBoost 的跨 k 一致性。預設另驗證非法模式、正式研究拒絕、輸出保護、錯誤綁定、非法模型與合法模型子集，並執行唯讀 Git 檢查。
- 每個 budget 從同一份 T4 特徵全量重訓六模型，靜態／最佳化 XGBoost 各用 2／3 輪作工程驗收。核對完整性、發布後重載、空與三筆歷史的 Prediction Parity，以及研究用途、配置、輪數、輸出目錄、信任、版本與竄改防護。
- 每個 budget 用其對應 Bundle 生成測試向量並重播 18 筆 CLI 請求（六模型 × 三種歷史），核對欄序、缺值、機率及 IRT 診斷。已持有可信本機 Bundle 與匯出紀錄時，可執行 `./ml/scripts/run-synthetic.ps1 -Budget both -ReuseBundleRun $accepted -Cleanup`，其中 `$accepted` 為既有驗收目錄。此模式複製對應 Bundle 到新 run，僅執行 T9。
- 預設輸出到 `data/report/synthetic/` 並保留完整產物。指定 `-Cleanup` 時，選定階段和檢查通過後才移除可重建資料、折模型、保護測試中間檔、重跑評估、重跑 Bundle 與重跑向量。報告、日誌、工程評估表、驗收證據、主 Engineering Bundle 及主 Test Vectors 保留。清理後各 budget 重新核對保留檔案的雜湊並執行一次 IRT 推論。清理或後續核對失敗會回傳非零退出碼。
- 可用 `-SkipProtection`、`-SkipReproducibility`、`-SkipGitChecks` 跳過對應檢查。預設逐檔比對重跑的評估產物與獨立重訓的 Engineering Bundle，並在同一 Bundle 上驗證兩次向量生成逐位元一致。合成結果供工程驗收，正式研究評估資格為 false。

### 3.5 Real Data Pipeline

```powershell
.\ml\scripts\run-real.ps1 -InputPath "path/to/firebase-export.json"
```

- 指定本機匯出。預設 `-Format auto`，可選 `root`、`sessions` 或 `single`。需要時提供 `-Manifest`，單場輸入可用 `-SessionId`。已知測試樣本須明確加 `-Fixture`，以 fixture 來源處理。
- 預設輸出到 `data/report/real/`，一律保留本機輸入及已產生的資料、模型、評估、報告與日誌。
- 驗證來源、題庫及場次資格後才建立特徵。預設 `-Budget full -SplitMode formal`，使用五折。可指定 `-Budget smoke`，另以 `-SplitMode smoke` 明確選擇 CLI 的小樣本切分政策。評估階段執行 `evaluate --mode both` 並依實際樣本獨立驗證兩種評估的產物。前置條件失敗時，報告列出阻擋點及已取得的統計。
- 預設用途為 `engineering`，`-Purpose research` 會因團隊尚未批准 T7 研究協定而回傳 BLOCKED。工程執行的報告只列總量、資格、異常分類、各階段狀態及模型指標。涉及逐筆資料的診斷留在本機 logs 與產物目錄。

### 3.6 Reports & Output Artifacts

```text
data/report/
├── automatic/
├── synthetic/
└── real/
```

- 每次執行建立新目錄。名稱以 `yyyyMMdd-HHmmss` 開頭，Synthetic 加上 budget、人數與 seed，Real 加上 budget。名稱碰撞時追加短識別碼。
- Git 忽略 `data/report/`。可用 `-OutputDir` 指定尚不存在的新路徑，父目錄須已存在。請選用有適當存取權限的本機位置保存真實資料。
- 終端及 UTF-8 `report.txt` 記錄各階段狀態、耗時、產物位置及清理結果。原始輸出保存在 `logs/`。退出碼 0 表示選定流程及要求的清理成功，1 表示失敗或受到阻擋。預期的 CLI 拒絕記為 `EXPECTED_REJECTION`。
- Unified Acceptance 的互動終端以 `Write-Progress` 更新進度，非互動終端以純文字顯示階段開始及約每 10 秒一次的進度。Synthetic／Real 顯示目前階段、已完成／總階段數、略過數及耗時。Training、Bootstrap 和 Refit 期間以耗時更新表示仍在執行，百分比只用於具實際計數的 pytest。進度訊息與原始 log、CLI JSON、報告和 JUnit XML 使用各自的輸出管道。
- Automatic 預設清除成功當次的 pytest 暫存。Synthetic 預設保留完整產物，清理後標記 `artifact_retention=evidence_and_engineering_bundles`。T6 折模型須重建；保留的 `engineering-bundle-<budget>/` 與對應題庫可直接推論。`inference-vectors-<budget>.json` 保留主向量，`evidence/inference.txt` 保存清理前雜湊，`logs/Refit-<budget>.log` 保存模型版本，重播與清理後核對結果保存在各階段日誌及 `report.txt`。
- 前置階段失敗會保留已產生的資料供除錯。Real 一律保留產物。兩個流程的 `evaluation-full/` 或 `evaluation-smoke/` 含 Sequential 與 Cold-start canonical 表、`bootstrap_intervals.jsonl`、`calibration_intervals.jsonl` 及 manifest。開啟 `report/index.html` 即可離線閱讀，`report/tables/` 與 `report/figures/` 可獨立使用。交付時保留整個 `report/` 的相對路徑，逐題及逐幼兒產物留在受控評估目錄。 [ML Data Schema](../docs/ml/DATA_SCHEMA.md#t7-評估產物)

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
| Last Updated | 2026-12-07 |
