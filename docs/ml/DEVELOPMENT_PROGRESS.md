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
|[x]|T4 features|m2-v1、共用 prefix builder、產物對帳及 current-version guard 已驗收|T3|
|[x]|T5 folds|共用 GroupKFold、CLI 與工程驗收已完成|T4|
|[x]|T6 六模型（Completed）|Checkpoint A–D 已完成，T6 最終工程及本機驗收均通過。|T4、T5 共用 outer folds|
|[ ]|T7 evaluation|舊 metrics 及 calibration CSV 可參考，缺對齊 OOF、CI、圖與 cold-start|T6|
|[ ]|T8 export|舊 booster 可存檔，缺選模紀錄、全量 refit 及 bundle|T6、T7|
|[ ]|T9 inference|mock IRT 可預測，缺統一本機模型載入與機率介面|T4、T8|
|[ ]|T10 integration|舊單檔腳本及 web tests 不覆蓋新流程|T1–T9|

### T6 模型清單

- [x] T6.1 Per-level Mean。分關機率、邊界平滑與缺關回退已通過驗收。
- [x] T6.2 Static XGBoost。使用 m2-v1 的 10 欄 T4 投影及共用外折。
- [x] T6.3 Optimized XGBoost。使用 15 欄 T4 投影，與 Static 共用內切幼兒分派並獨立選輪與重訓。
- [x] T6.4 Logistic Regression。各折訓練集補值、標準化、模型重載與五折收斂已驗收。
- [x] T6.5 Random Forest。各折訓練集補值、固定樹數與 seed、模型重載已驗收。
- [x] T6.6 Per-level IRT。五關校準、Hessian 局部 SD、同場答前 EAP、重載與實際 TS parity。

### Milestone 清單

- [x] M1 · Data Infrastructure。T1/T2/T3 已用 fixture、synthetic、各種 export 結構及異常測例驗收。
- [ ] M2 · Training Preparation。依賴 M1；通過 prefix leakage tests 與共用 folds 檢核。
- [x] M3 · Model Implementation（Completed）。依賴 M2；六模型在同一 smoke run 上輸出完整 held-out 機率，含 IRT parity。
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

M1 已驗收，可開始 T4 答前特徵與 T5 以 `child_id` 分組的共用 folds。T4 以完整場次為輸入，驗證空歷史、混場與 prefix mutation；T5 驗證幼兒互斥及 fold map 重現性。首份正式交付的驗收結果見 [M1.1 最終驗收](#m11-最終驗收)。

## 跨 session 更新方式

以下更新方法適用於後續里程碑；本次 M1 的最終狀態見上方初驗及下方補驗紀錄。

先讀 AGENTS.md、SPEC.md、docs/ml/ 下的 AUDIT_REPORT、DATA_SCHEMA、RESEARCH_DECISIONS、IMPLEMENTATION_PLAN 與本頁。核對 branch、HEAD、working tree 及相關 source 差異。用實際測試結果勾選 task／milestone，保留舊紀錄；規劃或尚未執行的測試用「待驗」標示。

|每次完成時新增一筆|內容|
|---|---|
|日期／branch／HEAD、完成項目|Task、milestone 與通過的 acceptance criteria|
|變更檔案|相對路徑與職責|
|Tests executed／results|實際命令、通過／失敗／略過、必要環境|
|重要決策|設定、資料政策與原因，研究決議同步更新決策頁|
|Known issues／blockers／next|未驗事項、受影響任務、下一個可執行步驟|

## M1.1 最終驗收

2026-12-03，`feat/ml-data-infrastructure`，T1–T3 基準 `05d6b02b461c7a046a49668a69dd4c12e852d07d`。本次收尾使用前兩輪已逐筆核對的本機驗收結果；Regression 使用人工資料。現行 [m1-v1 政策](VALIDATION_POLICY.md) 與[部署快照規範](VERSION_MANAGEMENT.md) 分別記錄執行規則與版本相容性。

| 原始交付與 m1-v1 現版驗證 | 結果 |
|---|---|
| Root child nodes／合法節點 | 37／37，全部被引用 |
| Raw sessions／responses | 40／400 |
| Valid／rejected sessions | 35／5；pending、deduplicated 均 0 |
| Valid／隨場隔離 responses | 350／50；直接 rejected、missing、unreadable 均 0 |
| Valid correct／incorrect | 346／4，錯答分布於 3 個 child groups |
| R1 eligible／formal R1 eligible sessions | 35／35，均為團隊確認的 prototype-0.3.3 |
| Structural missing／warning records | 2,027／0 |

Quality report 的 children 欄來自 session 引用且格式合法的相異 ID sets。children.rejected 的 2 個六碼 ID 各有合法 root node，其場次因版號被隔離。另有 3 場舊版引用兩個 32 碼 ID 且缺對應節點，產生 3 個 session child_id 錯誤；它們沒有進入六碼 ID sets。5 個 unknown_bank_version 依場次計數。Structural missing 包含隔離場次，38 個 R1 order、39 個非 B model version，加上 390 筆非 B 作答各 5 欄，合計 2,027。

| 已執行的快照組合 | 技術驗證結果 |
|---|---|
| 僅載入現版 0.3.3 bank/plans | 35 valid、5 rejected。0.3.2 兩場與 0.2.0 三場皆缺同版 bank。 |
| 三版 bank 與可載入的兩份 plans | 37 valid、3 rejected。0.3.2 兩場可驗；0.2.0 三場仍有 legacy Child ID。歷史快照取自 05960f0、c81d173、8661ce2。 |
| 另載入 0.2.0 的六關 R1 plans | 140 份 plans 均含 Level 6；m1-v1 要求恰為 1–5，於設定階段拒絕整份檔案。 |

正式研究範圍為上述已確認的 35 場。歷史版本重驗只用於判斷相容性。

**最終測試。** 原有 58 項加上 [10 個 regression 案例](../../ml/tests/test_policy_compatibility.py)，共 68 passed（5.61 s）。一般 sandbox 預設 pytest 暫存目錄遇到 WinError 5；以一般使用者、全新 TEMP 子目錄執行 `python -m pytest -q ml --basetemp "$testDir" -p no:cacheprovider` 完成。先前已驗收的 fixture 10 筆、synthetic 10 人 100 筆與 140 人 1,400 筆沿用原紀錄。此次只有文件與測試異動。

**驗收結論。** M1 通過，可送人工 review 後合回 model-opt，M2 可開始。M2 的資料母體、fold 單類風險與 bundle 相容性依[實作計畫](IMPLEMENTATION_PLAN.md)。

**延後項目。** Root/session child 統計擴充、RT quantiles 與 short-RT 診斷、類別失衡與 plan 曝光報表、plans fingerprint 輸出、歷史六關 plans 與通用版本化政策，均待實際需求再評估。T4–T10 依原里程碑進行。研究來源由交付端確認，research manifest／allowlist 已結案。

## M1.2 當前題庫相容性驗收

2026-12-03，分支 model-opt，起始 HEAD `34366b8d3ba21ee3f98a5267a776c3d8c97409a0`。前一輪合併前 74 passed，合併後 9 passed、57 failed、8 errors。原因為 ML 題型集合缺 knowledge／logic，以及舊回歸 fixture 綁定可替換的正式題庫與題號。先固定第一父的 bank/plans 後，原 74 項全數通過。最終獨立 pytest 暫存目錄搭配停用快取，86 passed（10.09 s）。新版測試涵蓋預設及覆寫、manifest、配置錯誤、新舊題型與混版隔離，原有多版本 API 回歸仍執行。

正常合成 run 位於 `data/processed/synthetic/m1-2-f4ac2af53c70482daee9da2246e94fb8`，seed 42，metadata mode current、source kind synthetic、bank prototype-0.4.1、m1-v2。140 人、140 場、1,400 筆均有效，0 rejected／pending，正式資格 0。791 對、609 錯，0 warnings，7,280 structural missing。輸入與 manifest 的原檔雜湊分別為 `acd2b17f718b10ee139c7a78dec2c15f182fc668dce7b8f27a0544fa18ecce22`、`308280bee1ad9896ae0723a75aed83136a3b2e26fa2412687b2b44f3df0cb61c`，與 ingestion 和品質報告相符。

| Metadata | Canonical SHA-256（T3） | 原檔 SHA-256（T2 manifest） |
|---|---|---|
| Bank | `cd8b27e4b7bbbdd0cb695765a8a6f8d845a87801070d9671bbac19f5477ad911` | `74f30c78a8ddf06d36aaa40562617cf7f5f179dc045e490ae877579176cd46fe` |
| Plans | `4ef359aa1e404eff3dad54d83e05e23c3a20c2c59732b0d00ba1214c55cef1a0` | `294c82921a33972b19f36bed1a96a76b8764974fa532fe31a0a0d5f0ed17a8af` |

- 關卡 L1–L5 的曝光為 336、196、336、196、336。
- 題型曝光為 color 436、shape 190、size 172、hybrid 0、knowledge 70、logic 532。
- 60 道正式題全曝光。3 題各 140 次，27 題各 18 次，14 題各 17 次，16 題各 16 次。140 份 plans 各分配一次，皆為 cycle 0。逐題分布見 quality report。
- 獨立的 `-anomalies` run 完成十案。缺題、重鍵、錯版本、錯題號、錯標籤、選項越界、負 RT 整場隔離。長 RT 和全錯各警告一次並保留。合法重播保留且無警告。
- 前端 bank 與 audio validator 通過。前端 core tests 本次未執行。合成分布只證明工程路徑，無法用於實際關卡校準或模型評估。

舊研究 35 場的驗收仍為歷史紀錄。正式研究等待新版重新施測及人工驗收。T4/T5 規劃改為 10／15 欄與單版本 T3 artifact，保留同場答前歷史與共享 GroupKFold，本次未實作。正式版本綁定、過期產物防護與新版資料品質覆核仍待後續。

## M2 Checkpoint A · T4 特徵驗收

2026-12-03，分支 `feat/ml-training-preparation`，起始 HEAD `2a47bff4b63057e7924346e17bfb9521935142c9`。保留工作樹既有 README 測試指令調整。原測試 86 passed，加入 82 項後完整測試 **168 passed**。涵蓋 schema、prefix 計算、離線與逐題對照、洩漏回歸、canonical 場次對帳、正式版本和同版指紋防護、CLI 與序列化。正式入口以生成測資驗證，實際研究資料由團隊另行驗收。

- 固定 `prototype-0.3.3` fixture 用 metadata override 跑 T1→T3→T4。一場十列，2 對、8 錯。Q4 `history_count=3`、累積與最近答對率皆為 `2/3`、平均 RT `0.5184666666674117` 秒、平均重播 `0.0`。十題的 history_count 依序 0–9，符合完整歷史 oracle。
- 新版合成 run 使用 seed 42 走完整 CLI，保留於 `data/processed/synthetic/m2-t4-12f4f0b546e2411a9f7a30110ef5a999`。`prototype-0.4.1`、`m1-v2`、`m2-v1`、metadata mode `current`，140 人、140 場、1,400 列、791 對、609 錯、正式資格 0。逐列和 T3 對帳，真值、觀測與題目 metadata 一致。歷史計數 0–9 各 140 列，四個平均欄各 140 個 null，其餘缺值為 0。題型 color／shape／size／hybrid／knowledge／logic 為 436／190／172／0／70／532，Static／Optimized 為 10／15 欄。
- Bank canonical SHA-256 為 `cd8b27e4b7bbbdd0cb695765a8a6f8d845a87801070d9671bbac19f5477ad911`，Plans 為 `4ef359aa1e404eff3dad54d83e05e23c3a20c2c59732b0d00ba1214c55cef1a0`，Feature Dataset 為 `f0c0c5baa729c276ffca385370b40cd9be6f8d3dd5c744b3bf4ab0dbee76d430`。獨立核對 T3 原檔 SHA-256、schema 指紋及當前 metadata 指紋。

T4 工程驗收通過，等待人工驗收後啟動 T5。T5–T10 皆為 Pending。

## M2 Checkpoint B · T5 GroupKFold

2026-12-04。起始分支 `feat/ml-training-preparation`，HEAD `f93daa777f480da691def03f8c5ba1bc2dfde781` 為已提交的 T4，`model-opt` 為 `2a47bff4b63057e7924346e17bfb9521935142c9`，起始工作樹乾淨。使用者已確認 T4 本機人工驗收。Legacy baseline 使用 seeded child holdout 70/15/15，T5 的正式比較使用共用五折 outer GroupKFold。

- `features/artifacts.py` 核對 T4 與正式資料目前的 metadata 識別。`data/split.py` 建立及驗證 child／response assignments 和逐折診斷。六個模型的入口是 `load_splits`。 [T5 契約](DATA_SCHEMA.md#t5-共用-outer-folds)
- 套件新增 `scikit-learn==1.8.0`。Python 3.13.2 下，runtime 和 `[dev]` editable 安裝皆於暫存環境成功，沿用現有的 scikit-learn 與相依套件。原回歸 168 項通過，新增 63 項，完整測試 **231 passed in 27.29s**，0 failed、0 skipped。
- Sandbox 讀取 `data/processed/synthetic/manual_test_t4_140/features/` 時遭拒。獨立暫存資料使用 seed 42，經 T1–T5 明確驗收。資料為 synthetic／current、題庫 `prototype-0.4.1`、政策 `m1-v2`、schema `m2-v1`，正式資格為 0。140 人、140 場、1,400 列（791 對、609 錯），140 筆幼兒對照與 1,400 筆作答對照。五折各有 train 112 人／1,120 列，test 28 人／280 列。各折兩種 overlap 皆為 0，完整 held-out 覆蓋通過。每折 train/test 都有兩類標籤且涵蓋 1–5 關，hybrid 皆為 0，診斷 warnings 為空。
- 在同份 T4 輸入的兩個輸出目錄重跑，三個輸出檔逐位元一致。T4 三份原檔在驗收前後逐位元一致。Codex 驗收暫存輸出已清除。

| 語意指紋 | 驗收結果 |
|---|---|
| Feature dataset | `f0c0c5baa729c276ffca385370b40cd9be6f8d3dd5c744b3bf4ab0dbee76d430` |
| Child assignments | `7c20caceefb42f0e0631ca461ef7201c3f660f0510cfd165a6b7423f7049dbcf` |
| Response assignments | `7c92fa77983dd93f52524013a605764d849da1b6f2ee65785a9dd8288fa516ff` |
| Split | `eeda1ed78cc14e1024308cd6ba2d96e374e10144c0a4e3201d65b848a3fd778c` |

T5 工程驗收通過，等候使用者對原 T4 輸出執行本機人工驗收。T6–T10 仍為 Pending。 [本機操作](../../ml/README.md#36-manual-acceptance)

## Milestone 2.1

2026-12-04。Main 由 `2d6822e` 更新至 `1f18222`，題庫由 `prototype-0.4.1` 更新至 `prototype-0.4.2`。16 題調整選項外觀，共 35 個選項從 medium 改為 small 或 large，其中一個也更換顏色。`asksAboutSize()` 檢查直接 target features 與巢狀 target rules，涉及大小的題目只使用 small／large。題目 ID、難度、題型、正解選項 ID、選項數及出題順序均沿用前版。Mock IRT 僅同步題庫版本，Firebase 資料收集契約維持原規格。

### 相容性與自動驗收

T1–T5 全部相容。驗證政策沿用 `m1-v2`，特徵 schema 沿用 `m2-v1`。scikit-learn 1.8.0 以 `child_id` 執行五折 GroupKFold。此次無須修改 Python 程式或自動測試、遷移 schema 或新增研究決策。

| 驗收項目 | 結果 |
|---|---|
| 使用者本機合入 main 後的 ML 回歸測試 | 231 passed in 22.80s |
| Codex M2.1 ML 回歸測試 | 231 passed in 29.58s |
| Frontend Bank Validation | PASS |
| Frontend Audio Validation | PASS |
| Frontend Core Tests | 15 passed |
| Current-version Guard Tests | PASS |

原工作樹的 `node_modules` 缺少 Firebase。Frontend Core Tests 在依 lockfile 備齊相依套件的暫存副本完成驗收。

### 新版合成資料與分折診斷

Seed 42，source kind 為 `synthetic`，metadata mode 為 `current`。

| Item | Result |
|---|---:|
| Children | 140 |
| Sessions | 140 |
| Valid Responses | 1,400 |
| Correct | 791 |
| Incorrect | 609 |
| Rejected Sessions | 0 |
| Pending Sessions | 0 |
| Feature Rows | 1,400 |
| Static Features | 10 |
| Historical Features | 5 |
| Optimized Features | 15 |
| Child Assignments | 140 |
| Response Assignments | 1,400 |
| Folds | 5 |
| Test Children per Fold | 28 |
| Test Responses per Fold | 280 |
| Child Overlap | 0 |
| Response Overlap | 0 |
| Formal Eligible Sessions | 0 |

Fold 0、1、2、3、4 各有 train 112 人／1,120 列、test 28 人／280 列。各折幼兒及作答 overlap 均為 0，train 與 test 均有正、誤兩種標籤並涵蓋第 1–5 關，hybrid 題數為 0，診斷 warnings 為空。七項 integrity checks 均通過：每位幼兒及每筆作答各指派一次、作答與幼兒折別一致、train／test 幼兒及作答各自互斥、每折分割完整、全部作答皆有 held-out 歸屬。

| Fold ID | Train 答對／答錯 | Test 答對／答錯 |
|---|---:|---:|
| 0 | 608／512 | 183／97 |
| 1 | 631／489 | 160／120 |
| 2 | 630／490 | 161／119 |
| 3 | 656／464 | 135／145 |
| 4 | 639／481 | 152／128 |

兩版統計相同反映固定合成條件下的工程驗收結果。新版選項外觀是否影響真實幼兒的作答，仍須以實際施測資料判斷。

### 指紋與產物版本

| 產物 | M2.1 指紋 | 相對前版 |
|---|---|---|
| Bank | `187acfb44350d83c6223682233595328f54fb23d8cec9bdcf579db3fb22d114f` | 變更 |
| Plans | `6e890e4c819349b299118362b2ad3a97e8f259233cc38c5279e03a4bab0b4e69` | 變更 |
| Feature Schema | `fc72d54b51cd68ef080fc1656267d6c6ccc41d81a973c2e5591ebf2a24b5fea2` | 相同 |
| Feature Dataset | `67949c3f5917fe7a0f2bea25f3bbad23280c04b5ac97ec8b65d88b676a442616` | 變更 |
| Child Assignments | `7c20caceefb42f0e0631ca461ef7201c3f660f0510cfd165a6b7423f7049dbcf` | 相同 |
| Response Assignments | `7c92fa77983dd93f52524013a605764d849da1b6f2ee65785a9dd8288fa516ff` | 相同 |
| Split | `3a6942dece4d2e880e37ecacc294a1747781bf23bab9d8f193f324023349bb14` | 變更 |

即使分折指派相同，新版 Feature Dataset 仍須使用綁定新版 dataset identity 的 Split Artifacts。

### 驗收狀態與 T6 輸入契約

使用者已核對 `prototype-0.4.2` 的本機 Quality Report、Feature Report 與 Split Report。共 140 位幼兒、140 場、1,400 筆有效作答（791 對、609 錯），rejected 與 pending 場次及 warning records 皆為 0。特徵包含 10 欄 static 與 5 欄 historical。五折各有 28 位測試幼兒、280 筆測試作答，幼兒與作答 overlap 均為 0。七項 integrity checks 全為 true，上表七項語意指紋逐項與 Codex 驗收一致。

| 驗收項目 | 狀態 |
|---|---|
| M2.1 Codex Compatibility Acceptance | PASS |
| M2.1 Local Manual Acceptance | PASS |
| M2.1 Compatibility Verification | Completed |
| T6 Readiness | GO |

M2.1 驗收時，T1–T5 已完成，T6–T10 仍為 Pending。

Per-level Mean 使用 difficulty。Logistic Regression、Random Forest 與 Optimized XGBoost 共用相同的 15 欄 optimized 輸入契約。Static XGBoost 使用 10 欄 static，兩版 XGBoost 用於比較加入歷史特徵前後的表現。Per-level IRT 使用 difficulty、n_options 與作答歷史。

## M3 · T6 Checkpoint A

共用訓練基礎設施已實作，等待使用者確認。T6 進行中，B–D 和 T7–T10 為 Pending。正式 registry 記錄六個模型及輸入契約，正式模型實作數為 0。工程驗收涵蓋設定、資格防護、相同 outer folds、train/predict 隔離、OOF、語意指紋、模型重載及失敗與並行發布。 [操作與驗收](../../ml/README.md#37-t6-checkpoint-a-驗收)

原本 140 人合成資料的 `features/features.jsonl` 讀取回傳 `PermissionError: [Errno 13] Permission denied`。驗收以獨立暫存目錄、題庫 `prototype-0.4.2` 與 seed 42 重建。140 人、140 場、1,400 筆（791 對、609 錯），正式合格場數為 0。資料集與 split 指紋和 M2.1 表中的值一致。兩個替身使用五折，每折 112／28 人及 1,120／280 筆 train/test，兩模型各產出 1,400 筆 OOF，完整覆蓋同一組 T5 鍵並通過重載。這次驗收屬於 engineering run。

2026-12-04 於 Windows x64、Python 3.13.2、NumPy 2.1.3、scikit-learn 1.8.0、pytest 8.2.2 執行完整 ML suite。既有 231 項、新增 98 項，合計 329 passed、0 failed、0 skipped，耗時 49.29 秒。公開 CLI 另驗證 help、正式模型尚未實作及輸入／輸出目錄防護。

## M3 · T6 Checkpoint B

2026-12-04 完成三種基準，T6 為 In Progress，正式比較模型已實作 3 / 6。Checkpoint A 的使用者本機回歸歷史紀錄為 329 passed（42.95 秒），其本機 CLI 人工驗收與既有原始碼差異審查仍待確認。Checkpoint B 的 full-budget 合成工程驗收、Local Model Training Acceptance 與 Local Manual Acceptance 均為 PASS。C、D 及 T7–T10 待後續核准。 [本機操作](../../ml/README.md#37-t6-model-training-acceptance)

### 使用者本機 Full-budget Training Report 驗收

**Checkpoint B Local Model Training Acceptance：PASS。** 依據使用者提供的 Training Report，題庫為 `prototype-0.4.2`，訓練設定為 `t6-config-v2`，產物版本為 `t6-artifacts-v1`。Training Configuration Fingerprint 為 `21c1a9cf25419c74fbf4753d4350b236e7f198357329336ba3152940deda1ad8`。

- 訓練狀態為 `completed`，purpose 為 `engineering`，budget 為 `full`，source kind 為 `synthetic`，split mode 為 `formal`。三個已實作模型各完成五折，共 15 個 fold models。每模型有 1,400 筆 OOF 預測，共 4,200 筆。
- 九項 integrity checks 全為 `true`，七組 input semantic fingerprints 與 M2.1 驗收基準逐項一致。`test_only=false`、`comparison_complete=false`、`formal_research_eligible=false`。
- Per-level Mean 五折共 25 個難度層級機率參數與 Codex 驗收結果一致。各層計數與機率計算正確，層級齊全，未使用 smoothing。
- Logistic Regression 使用 15 個特徵，五折均收斂，依序迭代 17、21、19、18、11 次。Random Forest 使用相同的 15 個特徵，每折 300 棵樹，五折 seed 依序為 42–46，每棵樹深度皆為 4。兩模型均無訓練警告，同折的 imputer statistics 完全一致。

**Checkpoint B Local Manual Acceptance：PASS。** 使用者已確認本機完整 pytest、CLI Protection Tests 與 Git Diff Review 通過。

### Codex 自動測試與工程驗收輸入

- 分支 `feat/ml-model-training`，開始時 HEAD 為 Checkpoint A commit `0a48deaa711b1bdabf61f7128afc32eebcacff27`，工作樹乾淨。基準分支 `model-opt` 的共同祖先為 `868ee85f33f03c1d9d95f319bb527060e8ab7d02`。
- 完整 ML suite 為 **379 passed、0 failed、0 skipped，46.71 秒**，較 329 項基準新增 50 項。固定折分別更動 held-out 特徵與標籤後，Mean 參數、LR 補值與 scaler 統計及係數、RF 補值與樹節點的 fitted 欄位均一致。另覆蓋單類、收斂警示、整欄缺值、補值時保留合法測試值、重載及失敗清理。
- 本次仍無法讀取既有 `manual_test_v042_140/features/features.jsonl`（Windows `PermissionError 13`）。以相同題庫 `prototype-0.4.2`、seed 42 與公開 CLI 於系統暫存目錄重建，得到 140 人、140 場、1,400 筆，791 對、609 錯，正式合格場數 0。
- 每折 112／28 人、1,120／280 筆，幼兒與作答的 train/test 交集均為 0。特徵指紋 `67949c3f5917fe7a0f2bea25f3bbad23280c04b5ac97ec8b65d88b676a442616`、split 指紋 `3a6942dece4d2e880e37ecacc294a1747781bf23bab9d8f193f324023349bb14` 均與 M2.1 一致。

### Per-level Mean

每格依序為訓練筆數 n、答對數 s、保存機率 p（四捨五入至 6 位）。本資料各折每關均有兩類，平滑關卡及缺關清單皆為空。各折仍保存平滑全域機率。

| Fold | 難度 1 | 難度 2 | 難度 3 | 難度 4 | 難度 5 | 全域後備 |
|---:|---|---|---|---|---|---:|
| 0 | 271／206／0.760148 | 159／110／0.691824 | 269／134／0.498141 | 154／66／0.428571 | 267／92／0.344569 | 0.542819 |
| 1 | 267／210／0.786517 | 151／109／0.721854 | 268／139／0.518657 | 162／72／0.444444 | 272／101／0.371324 | 0.563336 |
| 2 | 271／215／0.793358 | 156／112／0.717949 | 270／137／0.507407 | 154／64／0.415584 | 269／102／0.379182 | 0.562444 |
| 3 | 270／215／0.796296 | 160／114／0.712500 | 265／145／0.547170 | 155／75／0.483871 | 270／107／0.396296 | 0.585638 |
| 4 | 265／210／0.792453 | 158／115／0.727848 | 272／145／0.533088 | 159／67／0.421384 | 266／102／0.383459 | 0.570473 |

### Logistic Regression 與 Random Forest

兩種模型在各折均為 15 欄、類別 `[0, 1]`、整欄缺失數 0、warnings 0。LR 五折皆收斂。RF 五折每棵樹深度均為 4，只有根節點的樹共 0 棵。

| Fold | 訓練答對／答錯 | LR 迭代 | RF 棵數 | RF seed | RF 深度 min／mean／max |
|---:|---:|---:|---:|---:|---|
| 0 | 608／512 | 17 | 300 | 42 | 4／4／4 |
| 1 | 631／489 | 21 | 300 | 43 | 4／4／4 |
| 2 | 630／490 | 19 | 300 | 44 | 4／4／4 |
| 3 | 656／464 | 18 | 300 | 45 | 4／4／4 |
| 4 | 639／481 | 11 | 300 | 46 | 4／4／4 |

下列統計按 `m2-v1` optimized 欄序顯示，四捨五入至 6 位。LR 與 RF 共用表中的訓練中位數，各自在該折擬合補值。Mean 與 scale 是 LR 補值後的訓練統計，獨立重算後落在 `atol=1e-12, rtol=0` 內。

```text
fold 0
median  52.5,3,9,5.5,0,0,0,0,0,0,4.5,.666667,.666667,2.893250,.125000
mean    52.812500,2.988393,7.122321,5.5,.307143,.138393,.129464,0,.049107,.375893,4.5,.675146,.614881,2.937370,.173944
scale   10.485135,1.483495,2.542187,2.872281,.461309,.345312,.335713,1,.216092,.484353,2.872281,.273127,.337617,.872823,.209275
fold 1
median  54.5,3,9,5.5,0,0,0,0,0,0,4.5,.750000,.666667,2.757607,.125000
mean    53.276786,3.018750,7.165179,5.5,.308036,.138393,.119643,0,.046429,.387500,4.5,.704223,.633631,2.828831,.168629
scale   10.540915,1.484625,2.535541,2.872281,.461681,.345312,.324543,1,.210411,.487179,2.872281,.269872,.333779,.846510,.213855
fold 2
median  52,3,9,5.5,0,0,0,0,0,0,4.5,.750000,.666667,2.691875,.133929
mean    52.508929,2.994643,7.130357,5.5,.316964,.133036,.122321,0,.050000,.377679,4.5,.705985,.631399,2.760889,.172978
scale   10.331121,1.485035,2.543368,2.872281,.465293,.339613,.327657,1,.217945,.484807,2.872281,.269349,.335885,.815129,.200704
fold 3
median  55,3,9,5.5,0,0,0,0,0,0,4.5,.750000,.666667,2.859929,.133929
mean    53.642857,2.995536,7.125000,5.5,.311607,.137500,.119643,0,.051786,.379464,4.5,.717368,.650744,2.921299,.179240
scale   10.533838,1.486540,2.539421,2.872281,.463150,.344374,.324543,1,.221594,.485254,2.872281,.261164,.324312,.852995,.215337
fold 4
median  53.5,3,9,5.5,0,0,0,0,0,0,4.5,.750000,.666667,2.731333,.125000
mean    52.794643,3.002679,7.157143,5.5,.313393,.131250,.123214,0,.052679,.379464,4.5,.708699,.638393,2.831412,.171666
scale   10.123468,1.476298,2.528117,2.872281,.463873,.337674,.328683,1,.223391,.485254,2.872281,.261602,.329659,.862358,.213945
```

### 產物與重現性

- 每模型 5 組 manifest 和模型、1,400 筆 OOF，共 15 組、4,200 筆。逐筆核對兩次訓練的 T4/T5 鍵、標籤、幼兒及折 ID。遺漏、重複、未知鍵與非法機率均為 0。兩次執行各獨立驗證 35 個檔案原始 SHA-256，首次執行的 15 個模型均重新載入並逐筆預測。
- 重載與反轉 CLI 模型順序重跑，三模型最大絕對機率差均為 0。語意 run 指紋均為 `f6258c046a3317edcaf7286d3384ef6c6192af858db8fa1eef4ad71802a6a2d6`。本機兩次執行的 10 個 joblib SHA-256 亦相同。
- 報告九項 integrity 皆為 true，狀態為 `engineering / full / synthetic / formal`，`test_only=false`、`comparison_complete=false`、`formal_research_eligible=false`。未實作模型、預設全選、既有輸出、兩個輸入子目錄及合成資料 research 均以代碼 2 拒絕。

## Pre-Checkpoint C · 上游整合回歸

- `feat/ml-model-training` 的整合點 `ca51273` 包含上游 Baseline 更新 `9e417f2`、Checkpoint A `0a48dea` 與 B `82a663e`。
- 使用者在整合後回報 378 passed、1 failed。舊測試用 AST 讀取歷史 XGBoost Baseline（`1f18222`）的 `NUM_FEATURES` 與 `SKILLS`。上游改用免訓練規則式預測器後移除 `NUM_FEATURES`，測試組裝預期欄序時出現 `KeyError`。這是測試依賴相容性問題，T4 自身使用 m2-v1。
- `test_schema_and_feature_order` 改以固定的 m2-v1 預期值驗證 static 10 欄及 optimized 15 欄，保留投影值、欄位分組、缺值欄位、指紋穩定性及無效投影檢查。
- 修正後 feature tests 48 passed，完整 ML suite 379 passed、0 failed、0 skipped。Checkpoint C 工程就緒（GO），實作須等使用者核准。

## M3 · T6 Checkpoint C

2026-12-05 在 `feat/ml-model-training` 的起始版本 `0d40038` 完成兩種 XGBoost，正式比較模型已實作 5 / 6。工程驗收與本機人工驗收均為 PASS，Checkpoint D、T7–T10 仍為 Pending。 [本機操作](../../ml/README.md#37-t6-model-training-acceptance)

- 沿用 `m1-v2`、`m2-v1`、既有 T5 外折及 `t6-artifacts-v1`。設定升為 `t6-config-v3`，加入完整 XGBoost profiles 與模型重載容差。兩版透過原先的 factory 和 codec 共用實作。每個模型確定性地重算相同的內切，runner 核對同折指紋及 fallback 原因。回歸測試指出共用 runner 原有固定模型執行順序，因此只有兩種 XGBoost 採相對請求順序，語意文件仍採固定排序。
- 在 Windows 11（10.0.26200，AMD64）及 Python 3.13.2 驗證，NumPy 2.1.3、SciPy 1.15.3、scikit-learn 1.8.0、joblib 1.5.3、XGBoost 3.2.0。sandbox 內首次下載遇到 `WinError 10013`，以獲准的網路執行於暫存虛擬環境安裝固定版本，editable install 與 `pip check` 隨後通過。確認原生 JSON 保留欄名和推論結果，從既有 manifest 驗證 fold/model ID 與輪數。
- 既有資料與 B 產物目錄回報拒絕存取。經公開 CLI 以 seed 42 重建 `prototype-0.4.2` 合成資料，140 位幼兒、140 場、1,400 筆、791 對／609 錯，題庫、出題表、feature schema、feature dataset、child assignments、response assignments 和 split 七個語意指紋全部相符。未與歷史 B OOF 做逐筆比對。Five-model run 核對了 B 三模型的有效設定及原重載容差，並通過現有回歸測試。
- Full-budget 兩模型共 10 次探索、10 次完整重訓、10 個最終模型與 2,800 筆 OOF，各折 89／23 位內切幼兒、890／230 筆內切作答、1,120 筆完整重訓作答。全部提早停止，fallback 為 0。五模型共 25 個可重載的最終模型及 7,000 筆對齊 OOF。兩種 XGBoost 也通過公開 CLI smoke budget。
- 反轉實際模型執行順序後，內切分派、所選輪數、fallback、OOF、模型及 run 語意指紋一致。三次 full-budget 共 45 個模型獨立重載，最大絕對機率差 0.0，逐筆 OOF 索引、標籤及機率驗證通過。兩模型與反轉 run 的語意指紋均為 `57eb7e0d943f7eb1d79577a0d6d1ba8d026f1434e7fe685395aabefb89df6fbe`。五模型為 `1327e06326b4d0bc735c32a45357a3cc3147f176859308d3e4af9a6fbf3c8ac8`。三次 run 的九項 integrity 檢查全數通過。
- 完整 ML suite **421 passed、0 failed、0 skipped，62.55 秒**，包含既有 379 項與新增 42 項。另以公開 CLI 核對六項保護，涵蓋未實作的 IRT、預設全模型、既有輸出、兩個輸入子目錄及合成資料的研究資格。
- 原生套件回報損壞 JSON 時提供底層 parser 訊息，重載器加上穩定的模型錯誤訊息並保留原例外。 [訓練規格與固定參數](RESEARCH_DECISIONS.md#checkpoint-c-模型政策)

### Checkpoint C Local Manual Acceptance — PASS

使用者回報的本機驗收結果如下。

- 自動化測試為 421 passed、0 failed、0 skipped。XGBoost 3.2.0 安裝、套件版本核對及 `pip check` 均通過。
- 五模型 full-budget 工程訓練通過，共產生 25 個最終折模型與 7,000 筆 OOF 預測。輸入語意指紋 7 / 7 一致，完整性檢查 9 / 9 通過。
- Static 與 Optimized XGBoost 的內切指紋逐折一致。按 fold 0–4 排列，Static 選定輪數為 51、87、26、73、115，Optimized 為 58、43、38、72、50。Early stopping、選定輪數及 final refit 均與 Codex 工程驗收一致。
- XGBoost fallback 次數為 0，模型重載後的最大絕對機率差為 0.0。CLI 保護測試及 Git diff review 均通過。

**Checkpoint D Readiness — GO**。Checkpoint D 須經使用者授權後才可開始實作。

## M3 · T6 Checkpoint D

2026-12-05 在 `feat/ml-model-training` 的起始 HEAD `b3ada69024a0caee8b6a173fcbdc398e2027e5dc` 完成 Per-level IRT。Checkpoint D、T6 Model Training 與 M3 均為 **Completed**。T6 Final Engineering Acceptance 與 T6 Final Local Acceptance 均為 **PASS**。Checkpoint A 個別人工項目的證據狀態沿用原紀錄。

### Checkpoint D Codex Engineering Acceptance — PASS

- 沿用 T4、T5 和 `t6-artifacts-v1`。在 `models/irt.py` 共用訓練及 EAP 數值網格，registry 新增資料列投影和序列重播。沿用 OOF 的 `diagnostics` 物件。設定為 `t6-config-v4`，參數格式為 `t6-per-level-irt-v1`，SciPy 新增為直接依賴。 [研究規格](RESEARCH_DECISIONS.md#checkpoint-d-模型政策) · [T6 產物契約](DATA_SCHEMA.md#t6-訓練產物)
- Windows、Python 3.13.2、NumPy 2.1.3、SciPy 1.15.3、scikit-learn 1.8.0、joblib 1.5.3、XGBoost 3.2.0。Editable install、`pip check`、import 及 SciPy 數值 optimizer 驗證通過。ML 完整 suite **465 passed、0 failed、0 skipped，73.25 秒**，比 421 項基準多 44 項。中央差分梯度最大絕對差 9.00e-11，容差 1e-8。
- 既有資料與歷史 `models-five` 拒絕存取。以公開 CLI 在暫存目錄重建 seed 42 資料，重現 140 人、140 場、1,400 筆及 791 對／609 錯，七組語意指紋完全一致。各關筆數 336、196、336、196、336。歷史 OOF 未能直接讀取，另以 Checkpoint C 的 Git 原始碼在同一環境重跑五模型，7,000 筆 OOF 的鍵、fold、child 與真值相同，機率最大差 0。五模型的有效設定、欄序、訓練診斷及重載容差亦一致。
- IRT-only 有五個可重載模型和 1,400 筆 OOF。每折用 112 位幼兒及 1,120 答校準，預測 280 答。五折全部收斂、難度嚴格遞增、Hessian 正定且沒有警示。最大梯度無窮範數 1.55e-5。140 場各重置一次，140 筆首題的 θ=0、SE=1。Held-out 第三題標籤變更只影響同場後續預測，折 manifest 的校準與參數完全一致。
- 六模型 full-budget 和 smoke 均產出 30 個折模型、8,400 筆 OOF。九項共用檢查、IRT 序列完整性及 XGBoost 內切對齊均通過。預設與明列六模型的 run 語意指紋相同。工程報告為 `completed` 且 `test_only`、`formal_research_eligible`、`comparison_complete` 均為 false。公開 CLI 的八項保護驗收均回傳 2，並保護既有輸出。
- IRT-only 重跑的 b、`b_local_sd`、校準診斷、θ、SE、p、模型及 run 指紋一致。和六模型執行的 IRT 數值及 OOF 指紋亦一致，模型與 run 指紋依設計反映不同的模型集合。IRT-only run 指紋為 `d2024bdc4dc046f67b9300b5c7e21d2be384b43e0e5a5e7f2a2329b4332a838b`，六模型 run 為 `2a9f79e148cb9a1051c3bc71cbd0ca51dabc40e640e0e7fa62a9969ef22a2c04`。
- Node 22.22.2 直接呼叫 `web/src/adaptive/irt.ts`，使用 mock 與五組 full-budget fitted b。空歷史、1／3／10 題及混合、全對、全錯情境共 540 組，θ、SE、p 最大絕對差依序為 2.00e-15、5.55e-16、3.89e-16。工作樹的既有 Node 環境未解析到 Firebase。以暫存前端副本、lockfile 離線安裝及 Python launcher 執行後，前端回歸 **15 passed、0 failed、0 skipped**。
- 本次驗收的暫存資料、模型、虛擬環境與前端副本均已清除。原有資料與產物保留。

### Checkpoint D Local Manual Acceptance — PASS

使用者在本機完成以下驗收。

- ML 回歸測試 465 passed。SciPy 安裝、套件版本核對與 `pip check` 均通過。
- 六模型 full-budget 工程訓練通過。6 / 6 種模型各完成 5 個 outer folds，共 30 個最終折模型。每模型 1,400 筆 OOF 預測，合計 8,400 筆。
- 輸入語意指紋 7 / 7 一致，完整性檢查 10 / 10 通過，包含 `irt_sequential_integrity`。本機六模型 configuration fingerprint 為 `0e955f890ab6c5f668bbee8fb16ba24d3b2b2dd4f6ac8ce0b597aedd19efb94e`。
- IRT 難度估計五折皆收斂，各折難度均嚴格遞增，梯度無窮範數均符合 1e-4 門檻。五折 Hessian 均正定且條件數符合門檻，25 個 `b_local_sd` 全數產生。難度參數、optimizer 與 Hessian 診斷均與 Codex 工程驗收在已報告精度下一致。
- IRT 序列預測通過。140 / 140 場冷啟動均為 θ=0、SE=1。模型重載後預測機率的最大差異為 0.0，IRT 的 θ 與 SE 最大差異也各為 0.0。
- 歷史五模型 OOF 回歸比對、CLI 保護測試與 Git diff review 均通過。
- 本次使用合成資料進行工程驗收，報告為 `purpose=engineering`、`status=completed`、`comparison_complete=false`、`formal_research_eligible=false`、`test_only=false`。

**T7 Readiness — GO**。T7 維持 Pending，須完成 Checkpoint D 的 Git commit 與 branch integration，並取得使用者另行授權後才可開始實作。
