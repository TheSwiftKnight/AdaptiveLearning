# Phase 2 開發進度與交接

## 2026-12-02 初始快照

Branch `model-opt`，HEAD `8661ce295e36437765b28b3040d1a2065eeed6a6`，與 [AUDIT_REPORT.md](AUDIT_REPORT.md) 及 [DATA_SCHEMA.md](DATA_SCHEMA.md) 相同。規劃快照的 tracked files 無差異。Milestone 1 開始時的未追蹤檔案是 `docs/ml/` 與 `data/synthetic/round1_test_session.json`。

Phase 2 計畫已確認。Round 1 正在收案，目標 140 人 × 10 題。正式 export、實收品質、最終選用模型 UNKNOWN。Audit 已盤點前端 mock IRT、舊 static XGB 與舊 fixture。

Git、兩份 fixture、題庫和 plans 已對照 TS types、結果畫面與上傳路徑。新版十個 ID 與 round1[0] 相同，逐題 metadata、選項及標籤一致。舊檔含 L6。Audit 曾記錄 web core 因缺 Firebase 套件未跑完 parity，留待 T6.6 驗收。

## 任務清單

方框表示新版任務是否通過驗收。部分原型或舊產物不能勾選整個任務。設計與各項測例見 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)。

|完成|任務|目前可沿用／缺口|必需前置|
|---|---|---|---|
|[x]|T1 本機 JSON ingestion|各輸入格式、原鍵追溯、穩定 fixture ID 與解析診斷已驗收|schema、新 fixture|
|[x]|T2 synthetic JSON|現行題庫與出題表生成 10／30／140 人，重現性及異常測例已驗收|bank、plans、schema、新 fixture|
|[x]|T3 validation／cleaning|版本化回接、整場隔離、原值保留與品質報告已驗收|T1，T2 用於多場驗收|
|[ ]|T4 features|static builder 已存在，缺共同 prefix 與 inference contract|T3|
|[ ]|T5 folds|舊 child holdout，缺共用 GroupKFold map|T3|
|[ ]|T6 六模型|僅部分舊模型及前端推論可參考|T4、T5；Mean/IRT 只需 T3、T5|
|[ ]|T7 evaluation|舊 metrics 及 calibration CSV 可參考，缺對齊 OOF、CI、圖與 cold-start|T6|
|[ ]|T8 export|舊 booster 可存檔，缺選模紀錄、全量 refit 及 bundle|T6、T7|
|[ ]|T9 inference|mock IRT 可預測，缺統一本機模型載入與機率介面|T4、T8|
|[ ]|T10 integration|舊單檔腳本及 web tests 不覆蓋新流程|T1–T9|

### T6 模型清單

- [ ] T6.1 Per-level Mean。既有全局平均不足以完成分關 baseline。
- [ ] T6.2 Static XGBoost。有舊訓練器與儲存產物；須移入共同 fold 與嚴格前處理。
- [ ] T6.3 Optimized XGBoost。尚缺加入歷史後的配對重訓。
- [ ] T6.4 Logistic Regression。尚缺 fold 內補值、編碼、標準化與訓練。
- [ ] T6.5 Random Forest。尚缺 fold 內前處理與限制過擬合的設定。
- [ ] T6.6 Per-level IRT。有 TS EAP 與 Python 測試參考；尚缺五關校準、估計不確定性與訓練版 parity。

### Milestone 清單

- [x] M1 · Data Infrastructure。T1/T2/T3 已用 fixture、synthetic、各種 export 結構及異常測例驗收。
- [ ] M2 · Training Preparation。依賴 M1；通過 prefix leakage tests 與共用 folds 檢核。
- [ ] M3 · Model Implementation。依賴 M2；六模型在同一 smoke run 上輸出完整 held-out 機率，含 IRT parity。
- [ ] M4 · Evaluation & Delivery。依賴 M3；完成比較、校準、cold-start、匯出重載與機率介面。
- [ ] M5 · Pipeline Integration。依賴 M1–4；四種模式、分段 CLI、reproducibility、文件與 E2E tests 通過。

## 2026-12-02 · Milestone 1 驗收紀錄

### Completed Tasks

完成 Task 0 的檔案及文件核對，以及 T1、T2、T3 共 13 項驗收。分支依 repo 規則建立為 `feat/ml-data-infrastructure`，HEAD 仍為 `8661ce295e36437765b28b3040d1a2065eeed6a6`。開始時 fixture 已採單副檔名，雙副檔名路徑無檔案。兩份 fixture 的前後 SHA-256 相同。

### Modified Files

- `ml/pyproject.toml`、`ml/src/adaptive_ml/{__init__,cli}.py` 和 `ml/src/adaptive_ml/data/{__init__,ingest,synthetic,validate}.py` 提供 package、CLI 和 T1–T3。
- `ml/tests/{conftest,test_cli,test_ingest,test_synthetic,test_validate}.py` 涵蓋契約、異常與 CLI 整合；`ml/README.md` 記錄安裝、指令及輸出。
- `.gitignore` 忽略合成批次、pytest cache、ML package build。正式與處理後資料沿用 `data/raw/`、`data/processed/`。
- `docs/ml/{IMPLEMENTATION_PLAN,DATA_SCHEMA,RESEARCH_DECISIONS,DEVELOPMENT_PROGRESS}.md` 更新 fixture 路徑、離線產物格式與交接。

### Tests Executed

Python 3.13.2、pytest 8.2.2。CLI 執行由本機已安裝 wheel 的 `adaptive-ml` 入口啟動。以下以 `N` 表示 10、30、140。

```sh
python -m pytest -q ml
python -m pip wheel --no-deps --no-build-isolation --no-index --wheel-dir data/processed/m1-package-final ./ml
python -m pip install --no-deps --no-index --target data/processed/m1-package-final/install data/processed/m1-package-final/adaptive_ml-0.1.0-py3-none-any.whl
adaptive-ml ingest --source-kind fixture --input data/synthetic/round1_test_session.json --out data/processed/m1-final/fixture/raw
adaptive-ml validate --input data/processed/m1-final/fixture/raw --bank content/question_bank.json --plans web/src/setup/question-plans.json --out data/processed/m1-final/fixture/clean
adaptive-ml generate --children N --seed 42 --bank content/question_bank.json --plans web/src/setup/question-plans.json --out data/synthetic/generated/m1-final/N --all-anomalies
adaptive-ml ingest --source-kind synthetic --input data/synthetic/generated/m1-final/N/round1.json --out data/processed/m1-final/synthetic-N/raw
adaptive-ml validate --input data/processed/m1-final/synthetic-N/raw --bank content/question_bank.json --plans web/src/setup/question-plans.json --out data/processed/m1-final/synthetic-N/clean
```

三個批次的十種異常檔也各自執行 `ingest → validate`。30 人使用同參數另外產生 `30-repeat`，以獨立 Python 讀取實際輸出重算 SHA-256、題庫標籤、場次／孩子／逐題計數、plan assignments 和品質報告對帳。

### Test Results

58 個測試全部通過，含 2 個 CLI 整合測試。格式測例涵蓋 single、root、sessions，以及 object、0-based array、1-based Firebase array，核心欄位一致。測例也核對缺正式鍵、序號、重複與衝突場次、題庫快照和原始輸入不變。

|輸入|有效場次|有效題數|答對|警告|
|---|---:|---:|---:|---|
|Round 1 fixture|1|10|2|1，無 children 節點可驗外鍵|
|Synthetic seed 42，10 人|10|100|64|0|
|Synthetic seed 42，30 人|30|300|178|0|
|Synthetic seed 42，140 人|140|1400|786|1，一場全錯並保留|

Fixture 有 53 個結構性缺值紀錄（2 個場次欄位、1 個未上傳時間、50 個 B 專用作答欄位）。三批合成資料每人各十筆，讀取與有效場次／題數相同，正式分析資格均為 0。30 人重跑的 22 個 JSON 與 manifest 雜湊全部吻合。

34 份品質報告均通過場次、逐題分類、正誤和分組計數對帳。缺題測例讀到 9 筆，缺 1 筆，9 筆整場連帶隔離。重複鍵、錯題號、錯標籤、索引越界、負 RT 各保留 1 筆直接錯誤和 9 筆連帶隔離。錯題庫版本整場隔離 10 筆。長 RT 和全錯各警告並保留十題；合法重播保留十題。

### Important Decisions

- 原計畫的 CSV 加 JSON dtype 描述改為 JSONL 加 JSON，保留布林、null、原值、presence 與定位；影響離線 CLI 和下一階段的 T4/T5 讀取介面。詳見 [實作計畫](IMPLEMENTATION_PLAN.md)。
- `m1-v1` 以 60 秒為可配置的 RT 警告門檻。完整場次中健康的長尾、低正確率或可替換題序保留；身份或裝置時鐘疑義待覆核。使用不同版本快照或多份輸入時仍依版本及可信場次鍵查核。

### Known Issues and Remaining Blockers

- Windows PowerShell 重跑 pytest 時，`pytest-of-user` 與 `.pytest_cache` 曾出現 `WinError 5`（`PermissionError`）。錯誤出在暫存或快取目錄存取時，歸類為環境權限問題。功能性驗收以重跑後各案例的結果為準。已在 Windows PowerShell 依 [Windows Troubleshooting](../../ml/README.md#windows-troubleshooting) 使用獨立的 `--basetemp` 並停用 cache provider，58 項測試全部通過。

正式匯出的形狀、交付來源、資料量、題庫版號、歷史快照與重開場次的實際發生率仍待後端提供授權本機 export 後首驗。舊 fixture 提供解析與版本隔離測例，prototype-0.1.0 的逐題語意驗證需要相符快照。模型訓練、IRT parity 和 Round 2 實收資料驗收留待後續階段。M2 可用現有 fixture 與 synthetic 開發。

### Milestone 2 進入條件

M1 已驗收，可開始 T4 答前特徵與 T5 以 `child_id` 分組的共用 folds。T4 以完整場次為輸入，驗證空歷史、混場與 prefix mutation；T5 驗證幼兒互斥及 fold map 重現性。正式資料首次驗收需要授權的本機匯出及相符題庫快照。

## 跨 session 更新方式

先讀 AGENTS.md、SPEC.md、docs/ml/ 下的 AUDIT_REPORT、DATA_SCHEMA、RESEARCH_DECISIONS、IMPLEMENTATION_PLAN 與本頁。核對 branch、HEAD、working tree 及相關 source 差異。用實際測試結果勾選 task／milestone，保留舊紀錄；規劃或尚未執行的測試用「待驗」標示。

|每次完成時新增一筆|內容|
|---|---|
|日期／branch／HEAD、完成項目|Task、milestone 與通過的 acceptance criteria|
|變更檔案|相對路徑與職責|
|Tests executed／results|實際命令、通過／失敗／略過、必要環境|
|重要決策|設定、資料政策與原因，研究決議同步更新決策頁|
|Known issues／blockers／next|未驗事項、受影響任務、下一個可執行步驟|
