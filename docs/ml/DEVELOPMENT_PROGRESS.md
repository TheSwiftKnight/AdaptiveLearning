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
|[ ]|T7 evaluation（In Progress）|A／B Sequential OOF 工程及本機人工驗收通過。C／D 的 cold-start、CI 與報告仍待實作。|T6|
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

## M3.1 — Question Bank v0.5.0 Compatibility

2026-12-05。工程驗收 **PARTIAL**。M3 與 T6 實作維持 **Completed**。M3.1 本機人工驗收、merge commit 與回整合到 `model-opt` 均為 **Pending**。T7 工程 readiness 為 **NO-GO**，待新版六模型驗收完整通過。正式研究評估待團隊確認。

### 合併與實作

工作分支 `feat/ml-bank-v050-compat` 起始及最終 HEAD 為 `1c8f0e80459aa47b5f5e1c5ff7f74033c396d871`，MERGE_HEAD 為 `ee6cd1ee954aa8e6399b88bc39b4aaa3e06b1b5a`，共同祖先為 `9e417f24f54a02b3748b7ef82e838dc922a8fecb`。使用者已執行 `git merge --no-ff --no-commit main`。預檢只有 SPEC.md 衝突，Checkpoint A／B／C／D 的 `0a48dea`、`82a663e`、`b3ada69`、`ad17516` 均存在。SPEC.md 合併九格遊戲規格、六模型與 per-level IRT 實作契約，修復 §5.3 毀損文字，列明待確認的研究候選與決策。

已 stage 的上游變更包含 `content/question_bank.json`、`content/tts-scripts.tsv`、`models/baseline/baseline.py`、`models/item_params_mock_v1.json`、`web/scripts/validate-bank.ts`、`web/src/setup/question-plans.json`、`web/tests/core.test.ts` 和 `web/tests/firebase.integration.ts`。已 stage 的衝突解法為 `SPEC.md`。未 stage 的驗收變更包括 `ml/tests/conftest.py`、`ml/tests/test_training.py`、`ml/tests/test_irt.py`、`web/tests/firebase.integration.ts`、`ml/README.md` 及 `docs/ml/` 下六份文件。新增 `ml/tests/test_bank_compatibility.py` 和 `ml/tests/fixtures/metadata/prototype-0.4.2/` 下的來源說明及兩份 JSON。起始工作樹沒有其他使用者 untracked 檔案。合併仍由使用者提交，兩個既有分支指標及遠端維持原狀。

原定驗收為歷史回歸及新版全六模型、540 案例 parity、前端與 Emulator。實作依舊 metadata 的查找路徑保留歷史指紋。新版外折 3 被現行 IRT 收斂門檻拒絕後，另跑五模型與逐折 IRT，記錄可重現的完成範圍。生產訓練契約、數學及設定沿用原版。

### T1–T5 與跨版本隔離

v0.5.0 的 61 題含 60 題九格正式題（L1–L5 每關 12 題、全為 `v5_level` ID）及單格 `practice_01`。正式題型 color／shape／size／hybrid／knowledge／logic 分別為 7／7／6／0／4／36。140 份 R1 出題表各 10 題、涵蓋五關、保留三題 anchor 及固定順序。1,400 筆作答的 L1–L5 exposure 為 336／196／336／196／336，題型依前述順序為 244／120／104／0／64／868。前端 regression 驗證 R2 A、B 排題隔離及施測順序。

以下命令在兩個不同的任務專屬暫存目錄獨立執行，`$run` 為各次的新目錄。

```powershell
adaptive-ml generate --children 140 --seed 42 --out "$run/generated"
adaptive-ml ingest --source-kind synthetic --input "$run/generated/round1.json" --manifest "$run/generated/round1.manifest.json" --out "$run/raw"
adaptive-ml validate --input "$run/raw" --out "$run/clean"
adaptive-ml features --source-kind synthetic --input "$run/clean" --out "$run/features"
adaptive-ml split --input "$run/features" --out "$run/folds"
```

T1 保留原始 bank、題號、session／child identity，成功綁定原始檔與 manifest。新版兩次原始 JSON SHA-256 為 `0824c67e86989ee6dbb9a79a491637a97e6656ae5ac528b8eecee583f00e4359`，manifest SHA-256 為 `5db48891c925891f4144ac29b7e4f62022729057c951333ef7cca8d5cfbb40a6`。Manifest 的 bank／plans bytes SHA-256 及 T5 內三份 T4 輸入 raw SHA-256 皆與原檔核對。不同路徑的 feature report bytes 含來源路徑，raw SHA-256 分別按當次來源驗證。

T3（`m1-v2`）有 140 位幼兒、140 場、1,400 筆合格作答，787 對、613 錯；拒絕、待確認、正式研究合格與 warnings 均為 0。7,280 項 structural missing 是 R1 不適用的欄位記錄。T4（`m2-v1`）為 1,400 列、10／15 欄，`n_options = 9`，`type_hybrid = 0`。`history_count` 的 0–9 各 140 列，四個歷史彙總欄位各有 140 筆首題 null。同場答前特徵測試涵蓋當題與未來資料隔離。兩次輸出比對逐筆標籤、觀測、特徵及 child／response assignment 一致。T5 五折各為 112／28 人、1,120／280 筆 train／test，幼兒及作答重疊為 0，七項完整性檢查皆通過。

| 語意指紋 | v0.5.0 |
|---|---|
| Bank | `dc01f733d78c579b30e4cc523b9d736b1e9ff3943cf81b3f57a970deb63213dc` |
| Plans | `b6e4420c4c02f07d60a7b6546a485e7ecce24c84ed2472cb62d6ed44a91d8091` |
| Feature schema | `fc72d54b51cd68ef080fc1656267d6c6ccc41d81a973c2e5591ebf2a24b5fea2` |
| Feature dataset | `f04b8e3562fb5bb457f239c47d97dd06af5fb5921e609a5251a81cf284528bbc` |
| Child assignment | `7c20caceefb42f0e0631ca461ef7201c3f660f0510cfd165a6b7423f7049dbcf` |
| Response assignment | `7c92fa77983dd93f52524013a605764d849da1b6f2ee65785a9dd8288fa516ff` |
| Split | `499bc82c052460cd578286c3c3b0c6bc3e4f897b5dfd62c5a63a3c52e33be567` |

兩版資料各用配對 metadata 得到 140 場 valid，以另一版驗證則各 140 場 rejected、0 列清理資料，理由皆為 `unknown_bank_version`。錯誤標籤、選項索引／ID 不一致及選項數與 metadata 不符均遭拒。合成來源的正式研究資格仍為零。

### 歷史 v0.4.2 回歸

Git 快照來自共同祖先的原始 bank／plans。語意指紋依序為 `187acfb44350d83c6223682233595328f54fb23d8cec9bdcf579db3fb22d114f`、`6e890e4c819349b299118362b2ad3a97e8f259233cc38c5279e03a4bab0b4e69`。既有 `test_acceptance_140_children` 以測試限定的 metadata 根路徑重建原始 `current` 模式，保留原先兩個替身的覆蓋、五折計數及完整性斷言。140 人、140 場、1,400 筆，791 對、609 錯，dataset／split 是 `67949c3f5917fe7a0f2bea25f3bbad23280c04b5ac97ec8b65d88b676a442616`／`3a6942dece4d2e880e37ecacc294a1747781bf23bab9d8f193f324023349bb14`，與先前基準相符。另從這次重建資料走公開 CLI 訓練歷史六模型 full budget，得到 30 個 fold models、每模型 1,400 筆 OOF、合計 8,400 筆。十項 integrity checks 全為 true，run 指紋為 `2a9f79e148cb9a1051c3bc71cbd0ca51dabc40e640e0e7fa62a9969ef22a2c04`。原始本機歷史產物未參與此次驗收。

### 新版 T6

```powershell
adaptive-ml train --input "$run/features" --folds "$run/folds" --config ml/configs/training_full.json --purpose engineering --out "$run/models-six"
adaptive-ml train --input "$run/features" --folds "$run/folds" --config ml/configs/training_smoke.json --purpose engineering --out "$run/models-six-smoke"
```

預設六模型的 full／smoke 皆由 `per_level_irt` 在外折 3（零起算）回傳 exit 2，兩次重建結果相同，沒有發布六模型產物、8,400 筆 OOF 或完整 run manifest。該折 optimizer status 為 0，停止原因為 `RELATIVE REDUCTION OF F <= FACTR*EPSMCH`。Objective 從 763.172916609 降至 714.970754757，梯度無窮範數仍為 `1.897450352e-4`，高於 `1e-4`；改用單執行緒 BLAS 重跑仍相同。四次重跑的 full 為 10.6／12.4 秒、smoke 為 12.6／8.2 秒。

另用 `--models per_level_mean logistic_regression random_forest xgboost_static xgboost_optimized` 對同一兩份新版資料執行。各預算皆 completed、engineering、comparison_complete=false、formal_research_eligible=false、test_only=false。每次 5 模型 × 5 折、25 個 fold models、每模型 1,400 筆 OOF、共 7,000 筆，所有 fold models 成功重載。九項通用檢查皆通過（child_ids_match、cross_model_alignment、fold_ids_match、labels_match、model_reload_verification、oof_complete_coverage、train_test_isolation、unique_keys、valid_probabilities）。第十項 irt_sequential_integrity 於五模型 run 不適用。兩次 full 訓練耗時 19.9／16.4 秒，兩次 smoke 為 11.1／5.6 秒。兩次同預算的 OOF bytes、逐折訓練診斷、模型 identity 及 run 指紋完全一致，重現比較排除時間與路徑。

| Budget | Configuration fingerprint | Run semantic fingerprint |
|---|---|---|
| Full 五模型 | `505f1891e80640a3296b5cfc769c305561d53eac50647ffefe5dbe249ff5de19` | `cf8ef76f38fc526a50b1174ee2b1fb3e0fe420a1071100dedf6db8d4575c7e4b` |
| Smoke 五模型 | `9bf643179f628464e8f6b1f257e43c0edc86c5af8be4a6ed1c2e297cec8d2541` | `3d262b27934efa474eb3a65ff5ebd522e5d59c22352b10b0cb84d891f65739ea` |

| 模型 | Full fold identity 清單指紋 | Smoke fold identity 清單指紋 |
|---|---|---|
| logistic_regression | `2afc81e3819c5640a8231a15c054390dab2c2dd00cfcac634dc7d0b5da884202` | `f30d5b19a5891bd88c85f07501d4a0b704d3069fcca63a59ae8e2ccfa824acaa` |
| per_level_mean | `247c11143dc90c36dfb26b2000e479d4fca114ecf8d369cc9ee3c3b7d69fa59a` | `58e8be8c4468955155ab0068f8091dda166875250a6ba911090f9a2739bdcd5f` |
| random_forest | `8cbbbcbc9917f32495260e2dd3d9db3f99491422d0e3eab200aefe4483bc7ea4` | `fda2eeb1f0de1341aab2b932845f81190f55d682844a668027901259f906b6a1` |
| xgboost_optimized | `b77c93d000e217dd1d070242d59462442e017477c0d7a2a4c4de49e5a168dc2f` | `999f44291edc2df0cb4fe3c6bb4c17ee99ece7a80fca66fb43b02439d3189d78` |
| xgboost_static | `73c8b8028c77930652b199137b4974f15524d308e2a51f12848b4918845d9263` | `653423bee9639931c70adf8230c4d3649774c8f4edc2b8a1577fdb85edf9707d` |

### XGBoost 逐折診斷

每折皆為 112／28 名 outer train／test、89／23 名 inner train／validation（890／230 筆），seed 為 42 加 fold ID。兩種模型和預算在同一折使用相同內切。每折 final refit 使用完整 1,120 筆 outer training，沒有 eval_set 或 early stopping。全表 fallback 皆無，重載最大絕對差皆為 0。


| Fold | Inner split fingerprint |
|---:|---|
| 0 | `35676e72a019db2c36f2595bf902a9b25194e320542fcb56d255a75bbc81915b` |
| 1 | `dce08624fbbd3e891217b5d2e113cd900ca57d5b4586ba82b0ef0e2ace32149d` |
| 2 | `9537474d02c189fa48bf09d192771d198eeb1f316a72eb7c4e6d301d18d5b4b1` |
| 3 | `0de57c4e077e3bc2f293fc8642ae2e3c996c21c8933d3f5fc65cabf758e1a57f` |
| 4 | `a312c015b0ed1f0a496cc9c725bae6269ed226d5a0c13156584a65ebf48339a6` |

| Budget | Fold | Feature set | Best iteration | Selected | Exploration | Final | Best validation log loss |
|---|---:|---|---:|---:|---:|---:|---:|
| full | 0 | static | 32 | 33 | 63 | 33 | 0.647467532 |
| full | 0 | optimized | 48 | 49 | 79 | 49 | 0.640371843 |
| full | 1 | static | 43 | 44 | 74 | 44 | 0.635188642 |
| full | 1 | optimized | 36 | 37 | 67 | 37 | 0.636009918 |
| full | 2 | static | 16 | 17 | 47 | 17 | 0.649522563 |
| full | 2 | optimized | 23 | 24 | 54 | 24 | 0.641917735 |
| full | 3 | static | 167 | 168 | 198 | 168 | 0.620428959 |
| full | 3 | optimized | 59 | 60 | 90 | 60 | 0.621194114 |
| full | 4 | static | 49 | 50 | 80 | 50 | 0.649462634 |
| full | 4 | optimized | 41 | 42 | 72 | 42 | 0.655300899 |
| smoke | 0 | static | 18 | 19 | 20 | 19 | 0.649980614 |
| smoke | 0 | optimized | 19 | 20 | 20 | 20 | 0.648287647 |
| smoke | 1 | static | 19 | 20 | 20 | 20 | 0.641917450 |
| smoke | 1 | optimized | 19 | 20 | 20 | 20 | 0.640715102 |
| smoke | 2 | static | 16 | 17 | 20 | 17 | 0.649522563 |
| smoke | 2 | optimized | 17 | 18 | 20 | 18 | 0.643287902 |
| smoke | 3 | static | 19 | 20 | 20 | 20 | 0.643823053 |
| smoke | 3 | optimized | 19 | 20 | 20 | 20 | 0.636810995 |
| smoke | 4 | static | 19 | 20 | 20 | 20 | 0.654335286 |
| smoke | 4 | optimized | 19 | 20 | 20 | 20 | 0.657678907 |

### Per-level IRT 逐折診斷

對兩次新版獨立資料逐折用同一 production model 實作及設定診斷。每折用 1,120 筆九格的 outer training 觀測與固定 `c=1/9`。外折 3 在驗收前終止，因此沒有可接受的 b、Hessian、重載或 OOF。其餘四折的參數、局部不確定性與預測在兩次診斷中逐值相同。

| Fold | b1–b5 | b_local_sd | Objective 初始 → 最終 | Marginal NLL／penalty | Iterations／grad ∞ | Hessian 條件數／最小特徵值 |
|---:|---|---|---|---|---|---|
| 0 | −0.919092, −0.709302, 0.159479, 0.566865, 0.970281 | 0.183718, 0.221786, 0.181291, 0.232872, 0.200942 | 758.326041 → 712.812070 | 712.665622／0.146447 | 10／1.55514e−6 | 3.215742／12.699059 |
| 1 | −1.005165, −0.916176, 0.159744, 0.376166, 1.009327 | 0.186230, 0.229901, 0.181378, 0.223230, 0.201367 | 758.162413 → 706.578469 | 706.409830／0.168639 | 9／1.45849e−6 | 3.161651／12.729059 |
| 2 | −1.174848, −0.853558, 0.028121, 0.373153, 0.870203 | 0.188503, 0.225650, 0.179162, 0.229591, 0.195973 | 755.138815 → 703.327211 | 703.160204／0.167006 | 10／3.24694e−7 | 3.215598／12.744725 |
| 3 | 拒絕 | — | 763.172917 → 714.970755 | — | —／1.89745e−4 | — |
| 4 | −1.101851, −0.781678, 0.124741, 0.513806, 1.061667 | 0.188344, 0.222618, 0.179879, 0.229777, 0.206027 | 764.215110 → 708.523104 | 708.343560／0.179544 | 10／6.02399e−7 | 3.186889／12.689848 |

成功四折 optimizer 均通過，估得原始 b 皆按關卡遞增，無警告，舊版門檻與重載容差均沿用。每折測試的 280 筆循序預測與 28 筆 cold start 通過，共 1,120 筆與 112 筆，各首題 θ=0、SE=1。重載的 p／θ／SE 最大差各為 0。修改 held-out 作答時，該題和其他場次的預測維持一致。全版 140 筆首題的 fitted IRT 驗收待外折 3 通過。

### Python／TypeScript、回歸與環境

Node 直接呼叫 `web/src/adaptive/irt.ts` 的 `estimateAbility` 及 `probability`，使用 6 種既有歷史情形 × 5 關 × 3 種選項數。先用 `mock-v4-nine-grid-bridge`（b = −1.8, −1.1, −0.4, 0.3, 1.0）和新題庫四組通過的 fitted b，450 案例最大 θ／SE／p 絕對差為 1.33e−15／4.44e−16／4.44e−16。剩餘 90 個新版案例待第 3 折擬合通過。另用當前 mock 與本次重建的五組 v0.4.2 fitted b 跑完 540 案例，最大差為 2.00e−15／5.55e−16／3.89e−16。用新版實際題庫與出題表 replay 同一幼兒的兩個十題九格 session，測試 20 次答前預測、20 次更新及場次 reset，最大差為 3.11e−15／5.55e−16／5.55e−16。各已執行比較均低於 `atol=1e-6, rtol=0`。

ML 全套 **473 passed、0 failed、0 skipped，65.15 秒**。保留歷史 465 個案例，更新既有 140 人驗收的綁定，新增七個題庫測試案例和一個九格 replay。CLI 保護測試涵蓋未知／非法模型選擇與設定、輸入目錄及現有輸出保護、合成資料的研究資格、研究設定要求和 dataset/split 指紋不符。驗證保留 exit code、既有 manifest 和原子輸出的契約。

題庫、39 份語音文字、音檔與兩輪出題表驗證通過。Frontend **16 passed、0 failed、0 skipped**，在暫存副本依 lockfile 離線安裝，使用現有 Python 3.13.2 的 `python3` launcher。Node 22.22.2 可跑完測試，安裝時 Firebase 套件回報建議 Node ≥24.12.0 的 engine 警告。本機 Firebase RTDB Emulator **PASS**，Java 25.0.2、RTDB Emulator 4.11.2，`demo-shape-hunt` at `127.0.0.1:9000`。首次執行重現 readback 的 index 0 為 null，修正後 10 筆九格作答、test-mode no-op、時間戳與禁止覆寫／不完整場次／讀取／刪除皆通過。驗收後已辨識並停止殘留且屬於本任務的 Java 程序，9000 埠停止監聽。

ML 環境為 Python 3.13.2、pytest 8.2.2、NumPy 2.1.3、SciPy 1.15.3、scikit-learn 1.8.0、joblib 1.5.3、XGBoost 3.2.0。Schema、模型集合、正式研究保護及依賴契約沿用上一版。README 只替換當前 checkpoint、測試數、驗收批次及指紋，保留四個主章節和 §3.1–3.7。其他更新在 SPEC、Audit、Implementation Plan、Research Decisions、Data Schema 與 Version Management。

## M3.1 · Numerical Convergence Resolution / Final Engineering Acceptance

2026-12-05，Candidate A1。以先前驗證的 T4／T5 輸入、相同 seed 和正式 registry 執行 full、smoke 及獨立 full 重跑。既有 M3.1 重建的 v0.4.2／v4 full 產物另以新版 loader 重載 30 個模型，核對 8,400 筆 OOF 及十項 integrity。其七個輸入指紋與歷史基準一致。v0.5.0 的 140 場、1,400 題含 787 筆答對及 613 筆答錯，正式題全為九格，靜態／完整特徵為 10／15。兩版的輸入指紋見本文件先前驗收紀錄。

### 設定與校準

v4 與 v5 都從零開始單次 L-BFGS-B。v4 在外折 3 的第 9 次迭代以相對函數改善停止，梯度 1.89745035e-4 觸發拒絕。v5 的 ftol 1e-13 使同折走到第 11 次迭代及第 12 次函數／梯度評估，以 projected gradient 停止。最終 objective 714.9707547557068，梯度 5.45015e-7。梯度驗收仍為 1e-4。

既有診斷在零向量、v4 終點及擾動點以中央差分核對 analytical gradient。初值使用步長 1e-5 時的最大絕對差為 8.52e-9 以內。v4 終點 Hessian 正定，條件數 3.17538。A1／A2／A3 分別使用 ftol 1e-13／1e-14／1e-15，在該環境均於第 11 次迭代得到相同目標及梯度。採用已批准的最小調整 A1。正式 factory 從已驗證設定取得 profile，模型保存同一份 profile；重載核對設定檔與 fold、參數、訓練診斷、run identity 及 SHA-256。

以下 20 折皆使用 production v5 校準。表中所有 SciPy status 為 0、Hessian 均正定。G 表示 projected gradient tolerance，F 表示 relative reduction of F。SD 為各關的局部難度標準差。末欄列出未遞增的相鄰關卡，其餘折無警示。

| 題庫／seed／fold | b₁ 至 b₅ | 初始 → 最終 objective | 停止／迭代 | 梯度 ∞ 範數 | Hessian 條件數／最小特徵值 | SD₁ 至 SD₅ | 順序警示 |
|---|---|---|---|---:|---|---|---|
| 0.4.2／42／0 | -0.6938287, -0.6289088, 0.2749652, 0.6761654, 1.2595158 | 726.234471992 → 684.530987418 | G／10 | 1.677477e-07 | 3.097543／11.967964 | 0.2142148, 0.2329647, 0.1831823, 0.2378872, 0.2119569 | 無 |
| 0.4.2／42／1 | -0.9063550, -0.8315788, 0.1666968, 0.5987480, 1.0789992 | 717.284736612 → 674.625485969 | G／10 | 3.367166e-07 | 3.153998／12.019196 | 0.2175633, 0.2401900, 0.1819861, 0.2311330, 0.2028888 | 無 |
| 0.4.2／42／2 | -0.9706994, -0.8016610, 0.2350386, 0.7820997, 1.0220567 | 720.594413079 → 675.765722062 | G／10 | 6.004284e-07 | 3.214714／11.925402 | 0.2166663, 0.2367554, 0.1812900, 0.2421278, 0.2006957 | 無 |
| 0.4.2／42／3 | -0.9867135, -0.7861223, 0.0275140, 0.4103246, 0.9142891 | 716.654187699 → 679.747769340 | G／9 | 3.632487e-07 | 3.160009／12.242741 | 0.2171039, 0.2335805, 0.1813578, 0.2295914, 0.1973064 | 無 |
| 0.4.2／42／4 | -0.9279501, -0.8641476, 0.0886325, 0.7318965, 1.0157816 | 723.391848960 → 680.010055415 | F／10 | 1.308054e-06 | 3.241934／12.028494 | 0.2183333, 0.2353684, 0.1795429, 0.2372771, 0.2022652 | 無 |
| 0.5.0／42／0 | -0.9190919, -0.7093015, 0.1594795, 0.5668650, 0.9702812 | 758.326040668 → 712.812069875 | F／10 | 1.555144e-06 | 3.215742／12.699059 | 0.1837178, 0.2217856, 0.1812907, 0.2328716, 0.2009419 | 無 |
| 0.5.0／42／1 | -1.0051652, -0.9161759, 0.1597437, 0.3761660, 1.0093268 | 758.162412700 → 706.578468589 | F／9 | 1.458494e-06 | 3.161651／12.729059 | 0.1862296, 0.2299013, 0.1813778, 0.2232299, 0.2013666 | 無 |
| 0.5.0／42／2 | -1.1748480, -0.8535576, 0.0281209, 0.3731535, 0.8702027 | 755.138815494 → 703.327210504 | G／10 | 3.246943e-07 | 3.215598／12.744725 | 0.1885032, 0.2256498, 0.1791622, 0.2295907, 0.1959731 | 無 |
| 0.5.0／42／3 | -0.9334071, -0.8255814, 0.2160801, 0.6016454, 0.9341335 | 763.172916609 → 714.970754756 | G／11 | 5.450149e-07 | 3.175379／12.670995 | 0.1838259, 0.2226527, 0.1828137, 0.2340287, 0.1983175 | 無 |
| 0.5.0／42／4 | -1.1018507, -0.7816783, 0.1247410, 0.5138063, 1.0616667 | 764.215109956 → 708.523103566 | G／10 | 6.023986e-07 | 3.186889／12.689848 | 0.1883439, 0.2226183, 0.1798795, 0.2297775, 0.2060271 | 無 |
| 0.5.0／41／0 | -1.0520211, -0.4517929, 0.2510958, 0.2106769, 1.1232451 | 741.056256789 → 691.121707109 | G／11 | 3.605372e-07 | 3.077170／12.703513 | 0.1871106, 0.2244122, 0.1840549, 0.2267756, 0.2022827 | [[3, 4]] |
| 0.5.0／41／1 | -0.8664132, -0.2793630, 0.2800328, 0.6371832, 1.1046821 | 747.366111924 → 703.656637960 | G／10 | 9.241039e-07 | 3.190400／12.502981 | 0.1848845, 0.2194667, 0.1829938, 0.2389338, 0.2023065 | 無 |
| 0.5.0／41／2 | -1.0935320, -0.4809845, 0.0379566, 0.3814766, 0.9923436 | 734.246440643 → 687.684501700 | F／10 | 1.755431e-06 | 3.166358／12.709277 | 0.1892471, 0.2211847, 0.1805871, 0.2312291, 0.1985884 | 無 |
| 0.5.0／41／3 | -0.8408620, -0.4858934, 0.1635887, 0.2312104, 1.0435470 | 740.727646467 → 701.704103576 | G／10 | 2.424858e-07 | 3.177152／12.762469 | 0.1840871, 0.2222950, 0.1820095, 0.2284773, 0.2005001 | 無 |
| 0.5.0／41／4 | -1.0761547, -0.4049374, 0.0863850, 0.4966201, 1.1795801 | 741.381351956 → 688.916427590 | G／10 | 3.371709e-07 | 3.157413／12.631521 | 0.1883135, 0.2205110, 0.1815305, 0.2306955, 0.2083147 | 無 |
| 0.5.0／43／0 | -0.8456002, -0.7243860, 0.1385671, 0.2764422, 0.9505363 | 737.079135883 → 697.248799195 | F／9 | 2.087213e-06 | 3.125890／12.804888 | 0.1852824, 0.2248544, 0.1827177, 0.2260002, 0.1948756 | 無 |
| 0.5.0／43／1 | -0.9027000, -0.7666928, 0.1273179, 0.3966685, 0.8915748 | 738.912222920 → 697.511631468 | F／10 | 1.518127e-06 | 3.153973／12.707530 | 0.1845300, 0.2256044, 0.1829739, 0.2302494, 0.1941691 | 無 |
| 0.5.0／43／2 | -1.0063023, -0.8330974, -0.0480244, 0.3697727, 0.7621904 | 732.336018484 → 691.969161504 | F／9 | 1.905512e-06 | 3.208247／12.740365 | 0.1875842, 0.2283060, 0.1800620, 0.2268781, 0.1918460 | 無 |
| 0.5.0／43／3 | -0.8121153, -0.7244281, -0.0380509, 0.3402175, 0.9147704 | 743.380134743 → 705.389151785 | F／9 | 2.441788e-06 | 3.207902／12.796817 | 0.1824551, 0.2217412, 0.1819362, 0.2300686, 0.1947820 | 無 |
| 0.5.0／43／4 | -0.6751061, -0.7463474, -0.0913542, 0.2633401, 0.8890254 | 732.219884183 → 699.968984564 | G／10 | 5.705401e-08 | 3.234083／12.793434 | 0.1835077, 0.2243595, 0.1804658, 0.2272104, 0.1956243 | [[1, 2]] |

seed 42 的 v5 − v4 差異如下。v4 失敗折的終點取自先前保留的 SciPy 診斷，並再次用 production v4 重現拒絕。

| 題庫／fold | Δ objective | max abs Δb | Δ 梯度範數 | Δ 迭代 |
|---|---:|---:|---:|---:|
| 0.4.2／0 | -8.412826e-12 | 5.503523e-07 | -1.529629e-05 | 1 |
| 0.4.2／1 | 0.000000e+00 | 0.000000e+00 | 0.000000e+00 | 0 |
| 0.4.2／2 | 0.000000e+00 | 0.000000e+00 | 0.000000e+00 | 0 |
| 0.4.2／3 | 0.000000e+00 | 0.000000e+00 | 0.000000e+00 | 0 |
| 0.4.2／4 | 0.000000e+00 | 0.000000e+00 | 0.000000e+00 | 0 |
| 0.5.0／0 | 0.000000e+00 | 0.000000e+00 | 0.000000e+00 | 0 |
| 0.5.0／1 | 0.000000e+00 | 0.000000e+00 | 0.000000e+00 | 0 |
| 0.5.0／2 | 0.000000e+00 | 0.000000e+00 | 0.000000e+00 | 0 |
| 0.5.0／3 | -9.597443e-10 | 5.659457e-06 | -1.892000e-04 | 2 |
| 0.5.0／4 | 0.000000e+00 | 0.000000e+00 | 0.000000e+00 | 0 |

Seed 41 與 43 各完成 5／5 折，最大梯度分別為 1.755431e-6、2.441788e-6。每折 objective 均下降。兩次順序反轉依既有規則報告。

### 六模型、重載及獨立重跑

Full、smoke 各 30 個 fold models，每模型 1,400 筆 OOF，共 8,400 筆。兩者均 completed、engineering、test_only=false、comparison_complete=false、formal_research_eligible=false，十項 integrity 全數為 true。每個 budget 逐一比對先前五模型的 7,000 列 OOF，檔案位元組相同，最大機率差 0。欄序、超參數、各折訓練診斷、XGBoost 內切與輪數相同。兩個 budget 的 IRT OOF、五組 b 與診斷相同。每個 budget 的 IRT 先預測再更新，1,400 筆預測、140 次場次重置，140 筆首題皆 θ=0、SE=1。

| Budget | Configuration fingerprint | Run semantic fingerprint |
|---|---|---|
| full | `1a32394c0c612f3547d2fef776da9f0628dd390e512c9aa38d6e4a80e58eae70` | `fe301a2aeb78bd1b4ff0ba890736babd77e8544881e4f50a45a5dd1eede06f5e` |
| smoke | `c5dd7abfed68283300c6d2c10f0f90eb40c75b078778fee670781ac5aeade5b3` | `480cec43115ec90615bf1991c5e429d34bb0ff4d38c21c389467b48779ddaf8e` |
| repeat | `1a32394c0c612f3547d2fef776da9f0628dd390e512c9aa38d6e4a80e58eae70` | `fe301a2aeb78bd1b4ff0ba890736babd77e8544881e4f50a45a5dd1eede06f5e` |

獨立 full 重跑逐一核對六個模型的 30 項 fold identities、六份 OOF 指紋與內容，以及所有逐折訓練診斷和重載結果。完整 fold identities、七項輸入指紋及 OOF 指紋分別保存在各 run 的 manifest.json 與 training_report.json。

| Budget | Static XGBoost 輪數（折 0–4） | Optimized XGBoost 輪數 | 最大重載機率差（全部模型） |
|---|---|---|---:|
| full | 33, 44, 17, 168, 50 | 49, 37, 24, 60, 42 | 0 |
| smoke | 19, 20, 17, 20, 20 | 20, 20, 18, 20, 20 | 0 |

XGBoost 每折共用 89／23 人的內切並各自選輪，fallback 次數為 0。IRT 重載的 θ／SE 最大差均為 0。

### 跨語言與工程邊界

Production TypeScript estimateAbility、probability 與 Python 比對 mock 和目前五折 b、六種歷史、五個關卡及 3／6／9 選項，共 540 案例。θ／SE／機率最大差為 1.332268e-15／4.440892e-16／4.440892e-16。另以外折 3 的擬合參數與兩場實際生成作答重播 20 次九格答前預測，最大差為 5.551115e-16／5.551115e-16／2.220446e-16。既有兩場 mock 重播亦通過。

前端以目前工作樹的來源副本搭配先前 lockfile 安裝的依賴重跑，16 passed。題庫、audio、plans 與 Firebase Emulator 沿用先前 PASS。研究資料與最終部署模型待團隊決議。人工驗收、merge commit 及 model-opt 整合 Pending，T7 為 conditional go。

完整 ML 回歸 480 passed、0 failed、0 skipped，103.69 秒。保留原有 473 案例，另增 7 案例，涵蓋兩版 SciPy options／codec、兩項非法數值設定、run／fold 綁定、實際外折 3 與六模型 parity，以及梯度拒絕時的原子發布。歷史 140 人驗收顯式指定 v4。正式 CLI 實測未知版本、雙向 ftol 錯配、非法 optimizer、v4 外折 3 梯度拒絕都回傳 2，輸出目錄均未建立。

歷史重建另外比較了兩種 metadata provenance。明示 override 的 v0.4.2 資料得到相同 OOF，但 feature dataset 與 split 指紋不同，故排除於歷史 identity 驗收。以 fixture 重建歷史預設查找環境，使用其 T4／T5 資料與 v4 full 重訓六模型，30 個 fold identities、6 份 OOF 指紋及 run 指紋 `2a9f79e148cb9a1051c3bc71cbd0ca51dabc40e640e0e7fa62a9969ef22a2c04` 均與先前重建產物相符。

## M3.1 · User Local Manual Acceptance — PASS

2026-12-05，使用者在本機執行 `manual-acceptance.ps1` 至 Git Diff Review，全程無錯誤。驗收目錄為 `C:\Users\user\AppData\Local\Temp\m31-manual-ba912364f374448a9c6b964032ed3609`。

| ML 回歸驗收 | 結果 | 耗時 |
| --- | --- | --- |
| Codex Engineering Acceptance | 480 passed，0 failed，0 skipped | 103.69 秒 |
| User Local Manual Acceptance | 480 passed，0 failed，0 skipped | 76.84 秒 |

540-case parity、20-fold stress calibration 與 Firebase Emulator 的 PASS 均來自先前的 Codex 工程驗收。本機歷史／現行相容性定向測試為 3 passed、48 deselected，耗時 4.29 秒。48 項由 pytest `-k` 篩選排除，未計入 skipped 或 failed。

本機環境為 Python 3.13.2、NumPy 2.1.3、SciPy 1.15.3、scikit-learn 1.8.0、XGBoost 3.2.0、joblib 1.5.3。

題庫 `prototype-0.5.0`，seed 42。140 名兒童共 140 場、1,400 筆作答，其中 787 筆答對、613 筆答錯。有效場次 140、拒收 0、待處理 0，structural missing 7,280，outer folds 5。

| 本機驗收項目 | 指紋 |
| --- | --- |
| Feature Dataset | `f04b8e3562fb5bb457f239c47d97dd06af5fb5921e609a5251a81cf284528bbc` |
| Split | `499bc82c052460cd578286c3c3b0c6bc3e4f897b5dfd62c5a63a3c52e33be567` |
| Full Configuration | `1a32394c0c612f3547d2fef776da9f0628dd390e512c9aa38d6e4a80e58eae70` |
| Smoke Configuration | `c5dd7abfed68283300c6d2c10f0f90eb40c75b078778fee670781ac5aeade5b3` |

Full 與 smoke 均使用 `t6-config-v5`、`optimizer_ftol=1e-13`。每種 budget 各完成六種模型、30 個 fold models 與 8,400 筆 OOF predictions，並通過全部十項 integrity checks 及所有 fold model reload checks。

IRT 外折 3 的 full 與 smoke 結果相同。Objective 從 763.1729166094627 降至 714.9707547557068，梯度無窮範數為 5.45014902930685e-7。Optimizer 回報 `CONVERGENCE: NORM OF PROJECTED GRADIENT <= PGTOL`。估計的 b 為 `[-0.933407086342436, -0.8255814144783845, 0.21608014585633994, 0.6016453645711475, 0.9341335080175225]`。

Git Diff Review 確認無未解衝突，`git diff --check` 與 `git diff --cached --check` 均通過。分支為 `feat/ml-bank-v050-compat`，HEAD 為 `1c8f0e8`，MERGE_HEAD 為 `ee6cd1e`。

M3 與 T6 維持 Completed，M3.1 工程驗收與本機人工驗收均為 PASS。M3.1 merge commit 與整合至 `model-opt` 均為 Pending。T7 Engineering Readiness 為 **CONDITIONAL GO**，待 Git 整合及使用者批准。Formal Research Readiness 為 **Pending Team Decisions**。T7–T10 維持 Pending。

## M3.1 · Final Integration — Completed

2026-12-05，M3.1 相容性分支合併 M3 整合提交 `1c8f0e8` 與 upstream `ee6cd1e`，產生 Compatibility Commit `d6807f3`。Integration Commit `eee60dc` 將相容性分支併入本機 `model-opt`。結案時最新的 `model-opt` 尚未推送。

| 回歸驗收 | 結果 | 耗時 |
| --- | --- | --- |
| Codex Engineering Regression | 480 passed | 103.69 秒 |
| Local Manual Regression | 480 passed | 76.84 秒 |
| Post-merge Regression | 480 passed | 65.09 秒 |

首次執行 Post-merge Regression 時，`pytest --basetemp` 的父目錄尚未建立，結果為 148 passed、332 項出現 `FileNotFoundError`。建立專屬暫存父目錄後重跑，480 項全數通過。原因為測試指令的環境初始化，處理過程未修改 ML 原始碼或測試。

Git 祖先驗證確認 `feat/ml-bank-v050-compat` 與 `ee6cd1e` 均為 `model-opt` 的祖先，兩次 `git merge-base --is-ancestor` 的結束碼均為 0。`git diff --check` 通過。

責任範圍核對使用 `git diff --name-status ee6cd1e model-opt -- content/ web/ models/`，唯一差異為 `M web/tests/firebase.integration.ts`，即先前已驗收的 Firebase 整合測試修正。`content/`、前端 production source 與 `models/` 均與 upstream 一致。

M1、M2、M2.1、M3、M3.1 及 T1–T6 均為 Completed。T7–T10 維持 Pending。T7 Engineering Readiness 為 **GO**，實作待使用者批准。Formal Research Readiness 為 **Pending Team Decisions**。

## T7 Checkpoint A · Engineering Acceptance — PASS

2026-12-05，分支 `feat/ml-model-evaluation` 起始 HEAD 為 `acbc7a9d5cbd3304e3b1f5d245c710b75053716d`。開始前工作樹乾淨、無未完成 merge，授權書所列 T6 與 M3.1 提交均在歷史中。

- 更新 `SPEC.md` 並新增兩份 `t7-config-v1` profile、`evaluation/{config,inputs,metrics}.py` 及兩個測試檔。沿用 T4／T5 載入器及 T6 registry、OOF 驗證與身分函式。將 fold metadata／byte 驗證自 `models/artifacts.py` 提取供兩條既有路徑共用。T6 codec 與錯誤回報順序維持原契約。
- 新增的 58 個案例全部通過。與 XGBoost 回歸合跑為 96 passed（8.69 秒）。完整回歸為 538 passed、0 failed、0 skipped（52.50 秒），其中 480 個為既有 ML 案例。第一次全跑找到一項 XGBoost 診斷順序回歸，已修正並重跑。
- 唯讀使用原存的 M3.1 Full run。六模型、五折、30 份 fold model、每模型 1,400 筆 OOF（共 8,400 筆），140 人、140 場、787 對、613 錯。T4、T5 和 T6 run 指紋均與授權基準一致。實際混用歷史 T5 分折被輸入驗證拒絕。損壞模型、OOF、manifest、report、設定和不合法對齊由定向案例驗證。
- T6 報告的 reload 結果是訓練時的檢查紀錄。T7 重算可驗證的 metadata、身分、OOF 及 raw hash，模型 codec 只在 T6 訓練／重載時使用。原始檔案與同批 manifest 都遭替換時，這些檢查缺少外部信任錨點。Research gate 仍關閉，正式研究待團隊決議。

## T7 Checkpoint B · Engineering Acceptance — PASS

- 實作 `adaptive-ml evaluate`、`run_evaluation`、逐題 pooled、逐折、分難度及幼兒／場次彙總。配對點估計使用共同 target keys、固定十組及左減右規則。原子發布採同父目錄 staging 與 T6 的 no-replace rename。定向測試覆蓋雙方競爭發布、故障清理、無模型 fitting／反序列化及既有輸入與輸出保護。
- Checkpoint B 新增 24 案例，24 passed（6.27 秒）。完整回歸 562 passed、0 failed、0 skipped（50.43 秒）。含原 480 例及本次 A／B 共 82 例。工程側實跑交付腳本亦通過全部檢查，回歸 562 passed（53.74 秒）。第一次腳本試跑遇到 pytest 快取權限警告，改用驗收目錄內的獨立快取後重跑無警告。Python 3.13.2、NumPy 2.1.3、SciPy 1.15.3、scikit-learn 1.8.0、joblib 1.5.3、XGBoost 3.2.0、pytest 8.2.2。pip check 通過。前端 16 tests、540/540 parity、20/20 數值校準沿用 M3.1 紀錄。
- 原存 M3.1 Full 與 Smoke 各驗證 140 人、140 場、1,400 筆（787 對、613 錯）、六模型、五折、30 個 model artifacts、每模型 1,400 筆，共 8,400 筆 OOF。每套皆產生 546 列指標（462 個 point estimates、84 個折摘要）、770 列配對差值、481 個等頻箱、660 個固定直方圖箱、1,680 列幼兒／場次統計及三個 JSON 文件。
- Full／Smoke 各有 66 組 scope 與模型，兩類分箱皆驗證守恆。六模型各自的 pooled 等頻箱均為 10。Per-fold 及 per-level 的有效箱數見 `calibration_bins.jsonl`。兩套實際產物的指標皆有定義，校準迴歸均有有限解。小型測試另外涵蓋空難度、單類折、常數 logit、分離和不足兩折時的 null 與原因。
- 驗收 verifier 僅用 Python 標準函式庫，由保存的 OOF 獨立重算所有模型的 pooled Brier／Log Loss，由保存的 calibration bins 重建各 scope 的 ECE，並重算所有配對與 fold 摘要，容差 `1e-12`。Full Logistic Regression 的 Brier 為 0.21977431166222552、Log Loss 為 0.6294511004925922，bin table 重建 ECE 為 0.04037322294675556。Optimized 減 Static 的 pooled Brier 由 0.22048431894817672 減 0.2233118671249825，差值為 −0.00282754817680578。
- XGBoost 共用內切比例 0.2、master seed 42 加外折 ID、Full 的 500 rounds cap 及 patience 30，Smoke 的 20 rounds cap 及 patience 4。兩種 budget 五折都各自核對 split 指紋、計數、fallback 和所選輪數。Full／Smoke 的 LR、Mean 和 IRT 指標在下表相同，RF、Static 及 Optimized 因 T6 預算而有差異。合成驗收用途限於工程確認。
- Research、cold-start、both、既有輸出各以 CLI 實測返回 2。模型子集只評 1,400 筆，底層完整驗證仍為 8,400 筆。Full 獨立重跑的 resolved config、五張表、report 與 manifest bytes 一致。Profile 單獨改變時測試確認表不變、run identity 改變。正式評估資格仍為 false。

### 輸出與身分

原存 M3.1 T4／T5 指紋為 `f04b8e3562fb5bb457f239c47d97dd06af5fb5921e609a5251a81cf284528bbc`／`499bc82c052460cd578286c3c3b0c6bc3e4f897b5dfd62c5a63a3c52e33be567`。驗收腳本在執行前後比對原存 Full／Smoke 輸入檔全部 SHA-256 與檔案清單，結果相同。

| 評估 | T6 run 指紋 | T7 run 指紋 |
| --- | --- | --- |
| Full 與獨立 Full 重跑 | `fe301a2aeb78bd1b4ff0ba890736babd77e8544881e4f50a45a5dd1eede06f5e` | `a40668f7183b6d8b6ced5574a6ebda0a5bf36096c6c0675ee4fc0480af029e26` |
| Smoke | `480cec43115ec90615bf1991c5e429d34bb0ff4d38c21c389467b48779ddaf8e` | `2a37a96e11dc6abb37b97c9cb7b44cc729b8edc9b531124ab6b29757f1d67229` |
| 歷史 v0.4.2 Full | `2a9f79e148cb9a1051c3bc71cbd0ca51dabc40e640e0e7fa62a9969ef22a2c04` | `f5ff7d0d7c94b4eea1601cfa3d46ee36cde453db671a5a84c7a24cd3c2b360ba` |
| Full 的 Mean-only 評估 | 同 Full | `f772248d031fb652246936859f26eb40b563b4a7dcc79f8ee62c54ed0708d575` |

實測產物在 `%TEMP%/t7-ab-b300367b297343418f19981773b71da6` 的 `evaluation-full`、`evaluation-repeat`、`evaluation-smoke` 及 `evaluation-historical`。歷史模型重建保存於 `%TEMP%/t7-ab-133cea7d15bd44b590a7342c7201c3a3/models-historical`。重建使用 M3.1 `test/test_acceptance_140_children0` 的 T4／T5，並逐 byte 核對該測試的 bank／plans 與 v0.4.2 fixture 相符。歷史 T4／T5 分別為 `67949c3f5917fe7a0f2bea25f3bbad23280c04b5ac97ec8b65d88b676a442616`／`3a6942dece4d2e880e37ecacc294a1747781bf23bab9d8f193f324023349bb14`。歷史六模型比照 v4 full 設定，實測 791 對、609 錯、合計 8,400 筆 OOF。跨版本混搭在發布前遭拒。原存 Full／Smoke 的 Sequential 評估均直接使用保存的 T6 OOF。

### 檔案與後續驗收

- `SPEC.md` 記錄已批准工程契約。`ml/configs/evaluation_*.json` 保存兩個固定 profile。`ml/src/adaptive_ml/evaluation/` 實作輸入驗證、評分、彙總與原子發布。`ml/src/adaptive_ml/cli.py` 提供入口。`ml/src/adaptive_ml/models/artifacts.py` 共用 metadata 和 bytes 檢查。
- `ml/tests/test_evaluation_{inputs,metrics,runner}.py` 保存 A／B 獨立回歸。`ml/scripts/{accept-t7.ps1,verify-t7.py}` 提供本機腳本與獨立核對。`ml/README.md` 新增 3.8。研究政策、資料 schema、版本、相容性和實作計畫同步更新至對應 ML 文件。
- T1–T6 與 M3.1 為 Completed，T7 為 In Progress，A／B 工程驗收 PASS。使用者本機人工驗收、Git Commit、C／D、T8–T10 均 Pending。Formal Research Readiness 為 Pending Team Decisions。Git scope 檢查確認 `AGENTS.md`、`content/`、`web/`、`models/` 無變更。
- 當時的本機驗收指令為 `.\ml\scripts\accept-t7.ps1`，由 repo root 執行，輸出路徑印在首行。工程側腳本輸出保存在 `%TEMP%/t7-ab-8528cc771dbe450ba03cc744694cbe30`。逐模型 pooled 指標、逐折與逐難度結果也可直接查閱以下表格。

### Full pooled

| Model | ROC-AUC | Log Loss | Brier | Accuracy | ECE | Intercept | Slope |
| --- | --- | --- | --- | --- | --- | --- | --- |
| logistic_regression | 0.691102 | 0.629451 | 0.219774 | 0.642143 | 0.040373 | 0.023560 | 0.896685 |
| per_level_irt | 0.680950 | 0.638079 | 0.223105 | 0.642143 | 0.043459 | 0.039416 | 0.798267 |
| per_level_mean | 0.642552 | 0.649838 | 0.228906 | 0.623571 | 0.042308 | 0.012232 | 0.945199 |
| random_forest | 0.690689 | 0.630319 | 0.219974 | 0.644286 | 0.029094 | -0.023728 | 1.113365 |
| xgboost_optimized | 0.690323 | 0.630901 | 0.220484 | 0.639286 | 0.029363 | -0.044348 | 1.191376 |
| xgboost_static | 0.678394 | 0.637128 | 0.223312 | 0.630000 | 0.034150 | -0.009561 | 1.098481 |

### Full fold metrics

| ID | Model | N | ROC-AUC | Log Loss | Brier | Accuracy | ECE | Intercept | Slope |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | logistic_regression | 280 | 0.709529 | 0.607485 | 0.211038 | 0.660714 | 0.060708 | -0.004767 | 1.020911 |
| 0 | per_level_irt | 280 | 0.690875 | 0.621940 | 0.216570 | 0.646429 | 0.071316 | 0.132126 | 0.913930 |
| 0 | per_level_mean | 280 | 0.688882 | 0.624337 | 0.217083 | 0.646429 | 0.053766 | 0.187272 | 1.359767 |
| 0 | random_forest | 280 | 0.710672 | 0.611536 | 0.211738 | 0.653571 | 0.057629 | 0.021262 | 1.277346 |
| 0 | xgboost_optimized | 280 | 0.709875 | 0.611661 | 0.212103 | 0.660714 | 0.074489 | -0.001244 | 1.147936 |
| 0 | xgboost_static | 280 | 0.726244 | 0.608964 | 0.210109 | 0.682143 | 0.074381 | -0.110756 | 1.626937 |
| 1 | logistic_regression | 280 | 0.692415 | 0.628702 | 0.219525 | 0.635714 | 0.056608 | 0.067424 | 0.914689 |
| 1 | per_level_irt | 280 | 0.669874 | 0.648482 | 0.228197 | 0.628571 | 0.056300 | 0.052472 | 0.710987 |
| 1 | per_level_mean | 280 | 0.651147 | 0.651220 | 0.229679 | 0.628571 | 0.039870 | -0.006424 | 0.908507 |
| 1 | random_forest | 280 | 0.688187 | 0.633428 | 0.221567 | 0.639286 | 0.073888 | 0.005189 | 1.051889 |
| 1 | xgboost_optimized | 280 | 0.680458 | 0.636659 | 0.223022 | 0.639286 | 0.093857 | 0.035798 | 1.137623 |
| 1 | xgboost_static | 280 | 0.684556 | 0.634887 | 0.222306 | 0.621429 | 0.070205 | 0.051537 | 1.093058 |
| 2 | logistic_regression | 280 | 0.666403 | 0.659201 | 0.232738 | 0.610714 | 0.076044 | -0.195868 | 0.746770 |
| 2 | per_level_irt | 280 | 0.666964 | 0.663302 | 0.233302 | 0.628571 | 0.098747 | -0.184632 | 0.690129 |
| 2 | per_level_mean | 280 | 0.647261 | 0.673764 | 0.239654 | 0.607143 | 0.088874 | -0.368532 | 0.940770 |
| 2 | random_forest | 280 | 0.672452 | 0.655762 | 0.231572 | 0.610714 | 0.076230 | -0.280345 | 0.961363 |
| 2 | xgboost_optimized | 280 | 0.668649 | 0.661870 | 0.234792 | 0.582143 | 0.081050 | -0.379581 | 1.310847 |
| 2 | xgboost_static | 280 | 0.661248 | 0.671773 | 0.239652 | 0.564286 | 0.107397 | -0.538301 | 1.599500 |
| 3 | logistic_regression | 280 | 0.724873 | 0.606623 | 0.208767 | 0.678571 | 0.071708 | 0.165560 | 1.123929 |
| 3 | per_level_irt | 280 | 0.702230 | 0.614725 | 0.212708 | 0.667857 | 0.062031 | 0.100359 | 0.950809 |
| 3 | per_level_mean | 280 | 0.675518 | 0.634547 | 0.221942 | 0.639286 | 0.051740 | 0.162023 | 1.154764 |
| 3 | random_forest | 280 | 0.708545 | 0.616203 | 0.213218 | 0.671429 | 0.058193 | 0.098908 | 1.276473 |
| 3 | xgboost_optimized | 280 | 0.713670 | 0.613273 | 0.212189 | 0.671429 | 0.080031 | 0.109708 | 1.252971 |
| 3 | xgboost_static | 280 | 0.702547 | 0.622462 | 0.216706 | 0.653571 | 0.081642 | 0.254202 | 1.004119 |
| 4 | logistic_regression | 280 | 0.663130 | 0.645245 | 0.226804 | 0.625000 | 0.072131 | 0.067596 | 0.750744 |
| 4 | per_level_irt | 280 | 0.674984 | 0.641946 | 0.224747 | 0.639286 | 0.053758 | 0.081048 | 0.755539 |
| 4 | per_level_mean | 280 | 0.617011 | 0.665326 | 0.236172 | 0.596429 | 0.041716 | 0.072980 | 0.704126 |
| 4 | random_forest | 280 | 0.687695 | 0.634667 | 0.221778 | 0.646429 | 0.090251 | 0.027178 | 1.048310 |
| 4 | xgboost_optimized | 280 | 0.697007 | 0.631042 | 0.220316 | 0.642857 | 0.082059 | 0.014348 | 1.195884 |
| 4 | xgboost_static | 280 | 0.662923 | 0.647555 | 0.227786 | 0.628571 | 0.063727 | 0.067605 | 0.881567 |

### Full level metrics

| ID | Model | N | ROC-AUC | Log Loss | Brier | Accuracy | ECE | Intercept | Slope |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | logistic_regression | 336 | 0.582329 | 0.569601 | 0.191715 | 0.732143 | 0.054103 | 0.424415 | 0.548902 |
| 1 | per_level_irt | 336 | 0.485713 | 0.582791 | 0.195877 | 0.741071 | 0.059870 | 1.190809 | -0.117134 |
| 1 | per_level_mean | 336 | 0.406615 | 0.577904 | 0.194160 | 0.741071 | 0.072625 | 5.343586 | -4.045971 |
| 1 | random_forest | 336 | 0.564973 | 0.568934 | 0.191008 | 0.741071 | 0.030933 | 0.279074 | 0.787621 |
| 1 | xgboost_optimized | 336 | 0.603056 | 0.564883 | 0.189670 | 0.738095 | 0.055202 | 0.211797 | 0.985181 |
| 1 | xgboost_static | 336 | 0.605295 | 0.566377 | 0.190389 | 0.738095 | 0.039876 | 0.293041 | 0.885195 |
| 2 | logistic_regression | 196 | 0.650254 | 0.580783 | 0.197615 | 0.719388 | 0.037676 | 0.101166 | 0.984772 |
| 2 | per_level_irt | 196 | 0.644006 | 0.585373 | 0.199156 | 0.709184 | 0.053955 | -0.116239 | 1.036965 |
| 2 | per_level_mean | 196 | 0.440121 | 0.614702 | 0.211664 | 0.698980 | 0.045933 | 4.260574 | -4.021263 |
| 2 | random_forest | 196 | 0.655326 | 0.584262 | 0.198870 | 0.698980 | 0.064361 | -0.526632 | 1.685428 |
| 2 | xgboost_optimized | 196 | 0.657367 | 0.583493 | 0.198790 | 0.693878 | 0.033832 | -0.103700 | 1.420910 |
| 2 | xgboost_static | 196 | 0.627242 | 0.595073 | 0.203135 | 0.698980 | 0.048722 | 0.079306 | 1.032338 |
| 3 | logistic_regression | 336 | 0.638458 | 0.661225 | 0.234458 | 0.595238 | 0.037697 | 0.024470 | 1.012660 |
| 3 | per_level_irt | 336 | 0.632520 | 0.668452 | 0.237701 | 0.601190 | 0.026547 | 0.031030 | 0.855061 |
| 3 | per_level_mean | 336 | 0.454701 | 0.693389 | 0.250116 | 0.529762 | 0.043734 | 0.589675 | -3.982200 |
| 3 | random_forest | 336 | 0.639525 | 0.660883 | 0.234297 | 0.610119 | 0.069112 | -0.017947 | 1.318022 |
| 3 | xgboost_optimized | 336 | 0.629800 | 0.663126 | 0.235610 | 0.604167 | 0.041388 | -0.043933 | 1.038559 |
| 3 | xgboost_static | 336 | 0.602635 | 0.673479 | 0.240494 | 0.568452 | 0.043783 | 0.009065 | 0.921064 |
| 4 | logistic_regression | 196 | 0.637153 | 0.660621 | 0.234058 | 0.612245 | 0.054116 | 0.030338 | 0.984530 |
| 4 | per_level_irt | 196 | 0.633386 | 0.663960 | 0.235457 | 0.612245 | 0.029987 | 0.004609 | 0.842943 |
| 4 | per_level_mean | 196 | 0.427263 | 0.695894 | 0.251361 | 0.535714 | 0.080447 | -0.720705 | -3.942786 |
| 4 | random_forest | 196 | 0.615489 | 0.668293 | 0.237643 | 0.602041 | 0.081124 | 0.053961 | 1.191316 |
| 4 | xgboost_optimized | 196 | 0.623129 | 0.667491 | 0.237219 | 0.602041 | 0.053325 | -0.037283 | 1.070640 |
| 4 | xgboost_static | 196 | 0.601413 | 0.673903 | 0.240319 | 0.586735 | 0.038229 | -0.011740 | 0.992937 |
| 5 | logistic_regression | 336 | 0.578023 | 0.667735 | 0.237744 | 0.571429 | 0.063553 | -0.214826 | 0.534020 |
| 5 | per_level_irt | 336 | 0.565842 | 0.678642 | 0.242500 | 0.562500 | 0.090208 | -0.233723 | 0.385310 |
| 5 | per_level_mean | 336 | 0.454230 | 0.671853 | 0.239401 | 0.607143 | 0.039088 | -2.183784 | -4.004669 |
| 5 | random_forest | 336 | 0.574606 | 0.665856 | 0.236622 | 0.574405 | 0.061488 | -0.172106 | 0.761873 |
| 5 | xgboost_optimized | 336 | 0.567588 | 0.671004 | 0.239066 | 0.565476 | 0.062312 | -0.280676 | 0.626798 |
| 5 | xgboost_static | 336 | 0.539698 | 0.674609 | 0.240902 | 0.568452 | 0.054528 | -0.313062 | 0.440812 |

### Full fold mean and sample SD

| Model | ROC-AUC | Log Loss | Brier | Accuracy | ECE | Intercept | Slope |
| --- | --- | --- | --- | --- | --- | --- | --- |
| logistic_regression | 0.691270 ± 0.026805 | 0.629451 ± 0.023123 | 0.219774 ± 0.010186 | 0.642143 ± 0.027363 | 0.067440 ± 0.008320 | 0.019989 ± 0.135013 | 0.911409 ± 0.165896 |
| per_level_irt | 0.680986 ± 0.015043 | 0.638079 ± 0.019782 | 0.223105 ± 0.008417 | 0.642143 ± 0.016249 | 0.068430 ± 0.018240 | 0.036275 ± 0.126848 | 0.804279 ± 0.120004 |
| per_level_mean | 0.655964 ± 0.027759 | 0.649838 ± 0.020606 | 0.228906 ± 0.009450 | 0.623571 ± 0.021219 | 0.055193 ± 0.019779 | 0.009464 ± 0.224754 | 1.013587 ± 0.250939 |
| random_forest | 0.693510 ± 0.016017 | 0.630319 ± 0.017521 | 0.219974 ± 0.007965 | 0.644286 ± 0.022246 | 0.071238 ± 0.013682 | -0.025561 ± 0.146907 | 1.123076 ± 0.145034 |
| xgboost_optimized | 0.693932 ± 0.019197 | 0.630901 ± 0.020452 | 0.220484 ± 0.009357 | 0.639286 ± 0.034534 | 0.082297 ± 0.007095 | -0.044194 ± 0.192250 | 1.209052 ± 0.072975 |
| xgboost_static | 0.687503 ± 0.027520 | 0.637128 ± 0.024095 | 0.223312 ± 0.011247 | 0.630000 ± 0.043785 | 0.079470 ± 0.016913 | -0.055143 ± 0.299448 | 1.241036 ± 0.348088 |

### Full pooled XGBoost deltas (Optimized minus Static)

| ROC-AUC | Log Loss | Brier | Accuracy | ECE | Intercept | Slope |
| --- | --- | --- | --- | --- | --- | --- |
| 0.011928 | -0.006227 | -0.002828 | 0.009286 | -0.004787 | -0.034786 | 0.092895 |

### Full XGBoost diagnostics

| Fold | Seed | Inner Split SHA-256 | Static Best | Static Rounds | Optimized Best | Optimized Rounds | Fallback |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 42 | 35676e72a019db2c36f2595bf902a9b25194e320542fcb56d255a75bbc81915b | 32 | 33 | 48 | 49 | False |
| 1 | 43 | dce08624fbbd3e891217b5d2e113cd900ca57d5b4586ba82b0ef0e2ace32149d | 43 | 44 | 36 | 37 | False |
| 2 | 44 | 9537474d02c189fa48bf09d192771d198eeb1f316a72eb7c4e6d301d18d5b4b1 | 16 | 17 | 23 | 24 | False |
| 3 | 45 | 0de57c4e077e3bc2f293fc8642ae2e3c996c21c8933d3f5fc65cabf758e1a57f | 167 | 168 | 59 | 60 | False |
| 4 | 46 | a312c015b0ed1f0a496cc9c725bae6269ed226d5a0c13156584a65ebf48339a6 | 49 | 50 | 41 | 42 | False |

### Smoke pooled

| Model | ROC-AUC | Log Loss | Brier | Accuracy | ECE | Intercept | Slope |
| --- | --- | --- | --- | --- | --- | --- | --- |
| logistic_regression | 0.691102 | 0.629451 | 0.219774 | 0.642143 | 0.040373 | 0.023560 | 0.896685 |
| per_level_irt | 0.680950 | 0.638079 | 0.223105 | 0.642143 | 0.043459 | 0.039416 | 0.798267 |
| per_level_mean | 0.642552 | 0.649838 | 0.228906 | 0.623571 | 0.042308 | 0.012232 | 0.945199 |
| random_forest | 0.684964 | 0.632864 | 0.221149 | 0.651429 | 0.022577 | -0.000433 | 1.069224 |
| xgboost_optimized | 0.686891 | 0.639970 | 0.224309 | 0.641429 | 0.055916 | -0.151049 | 1.705190 |
| xgboost_static | 0.681445 | 0.642791 | 0.225605 | 0.632857 | 0.060333 | -0.147577 | 1.697278 |

### Smoke XGBoost diagnostics

| Fold | Seed | Inner Split SHA-256 | Static Best | Static Rounds | Optimized Best | Optimized Rounds | Fallback |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 42 | 35676e72a019db2c36f2595bf902a9b25194e320542fcb56d255a75bbc81915b | 18 | 19 | 19 | 20 | False |
| 1 | 43 | dce08624fbbd3e891217b5d2e113cd900ca57d5b4586ba82b0ef0e2ace32149d | 19 | 20 | 19 | 20 | False |
| 2 | 44 | 9537474d02c189fa48bf09d192771d198eeb1f316a72eb7c4e6d301d18d5b4b1 | 16 | 17 | 17 | 18 | False |
| 3 | 45 | 0de57c4e077e3bc2f293fc8642ae2e3c996c21c8933d3f5fc65cabf758e1a57f | 19 | 20 | 19 | 20 | False |
| 4 | 46 | a312c015b0ed1f0a496cc9c725bae6269ed226d5a0c13156584a65ebf48339a6 | 19 | 20 | 19 | 20 | False |

## T7 Checkpoint A+B · Local Manual Acceptance — PASS

2026-12-05，使用者從 repo root 執行 `.\ml\scripts\accept-t7.ps1`。`python -m pip check` 回報 `No broken requirements found`。本機環境為 Python 3.13.2、NumPy 2.1.3、SciPy 1.15.3、scikit-learn 1.8.0、joblib 1.5.3、XGBoost 3.2.0、pytest 8.2.2。ML 回歸 **562 passed、0 failed、0 skipped（105.71 秒）**。

- Full／Smoke 各有 140 位幼兒、140 場、1,400 筆作答（787 對、613 錯）、六模型、五折、30 份 fold model、8,400 筆 OOF。`requested_scope_complete=true`、`six_model_coverage=true`、`formal_evaluation_eligible=false`、`xgboost_shared_policy_verified=true`。
- 已核對 Full 重跑、獨立指標、Full／Smoke、合法模型子集及其身分，以及 research、cold-start、both 和既有輸出的拒絕行為。本機 Full pooled 指標與前節工程驗收一致。
- Full／Smoke／Mean-only 的評估指紋分別為 `a40668f7183b6d8b6ced5574a6ebda0a5bf36096c6c0675ee4fc0480af029e26`、`2a37a96e11dc6abb37b97c9cb7b44cc729b8edc9b531124ab6b29757f1d67229`、`f772248d031fb652246936859f26eb40b563b4a7dcc79f8ee62c54ed0708d575`。原本機產物位於 `%TEMP%/t7-ab-c5e68098dbfa432b950e63195f38e9c1`。
- 原終端輸出以 Ctrl+C 結束，原腳本的最終 Git 檢查及完整退出碼未獲確認。結案前另行執行 `git diff --check`、`git diff --cached --check`，並核對 `AGENTS.md`、`content/`、`web/`、`models/` 的 tracked 差異與 untracked 清單，全部通過。分支為 `feat/ml-model-evaluation`，HEAD 為 `acbc7a9d5cbd3304e3b1f5d245c710b75053716d`，沒有未完成 merge。

## Unified Acceptance Script Refactoring

三個 PowerShell 操作入口共用 `_common.ps1` 的輸出目錄、指令執行與報告。Artifact verifier `_verify-pipeline.py` 使用 Python 標準函式庫核對實際資料和產物。各階段仍由既有 CLI 執行。 [現行操作手冊](../../ml/README.md#3-usage--acceptance)

| 原驗收功能 | 現行入口 |
| --- | --- |
| `accept-t7.ps1` 的環境資訊、依賴檢查與回歸 | `test-automatic.ps1`，保留 pytest 原始 log、獨立 cache 與 JUnit XML |
| `accept-t7.ps1` 的 Full／Smoke、Full 重跑、模型子集、保護檢查及唯讀 Git 核對 | `run-synthetic.ps1`，從生成資料執行到評估，保留對輸入與既有輸出的 SHA-256 核對 |
| `verify-t7.py` 的獨立指標、manifest、配對差值及 requested-model identity | `_verify-pipeline.py`，由 `run-synthetic.ps1` 呼叫，依當前產物執行驗證 |
| README 的逐步真實資料工程流程 | `run-real.ps1`，使用本機指定輸入，先確認資格與研究閘門 |

### Unified Script Engineering Acceptance

2026-12-05 於 Windows PowerShell 5.1 執行。下表路徑相對於 repo root。各 run 保留報告、原始 log 及 canonical 產物。

| 驗收項目 | 結果 | 報告 |
| --- | --- | --- |
| `test-automatic.ps1 -SkipInstall` | Exit 0。依賴檢查通過。JUnit XML 記錄 562 collected、562 passed、0 failed、0 errors、0 skipped（92.967 秒）。 | `data/processed/t7 unified automatic verified/report.txt` |
| `run-synthetic.ps1 -Budget both` | Exit 0。由新目錄開始，140 人、seed 42、1,400 筆（787 對、613 錯）。Full／Smoke 各六模型、五折、30 份 fold model、8,400 筆 OOF。資料與切分 golden fingerprints、模型重載、OOF、獨立指標、八項拒絕、合法子集及 Git 檢查均通過。Full Sequential 評估獨立重跑，八份評估產物逐檔相同。 | `data/processed/t7 unified synthetic verified/report.txt` |
| `run-synthetic.ps1` 預設入口 | Exit 0（76.57 秒）。使用系統暫存目錄的全新 GUID 路徑，Full、子集、拒絕、評估重跑及 Git 檢查均通過。 | `%TEMP%/run-synthetic-00ef0c2bd2324c229179e8d1962fcc37/report.txt` |
| 非標準 Synthetic Smoke | Exit 0。30 人、seed 43，300 筆作答及 1,800 筆 OOF，以本次產物核對。依參數標示跳過保護、重跑及 Git 檢查。 | `data/processed/t7 unified nonstandard/report.txt` |
| `run-real.ps1` 現行格式 fixture | 沿用 `test_feature_dataset.py` 既有測例的 `mock-real.json`，明確指定 `-Fixture`。三人、30 筆，正式五折在 Split 拒絕，Train／Evaluate 為 BLOCKED。明確選擇 `-Budget smoke -SplitMode smoke` 時，六模型、三折、18 份 fold model 和 180 筆 OOF 通過。兩次原始 fixture SHA-256 均相同。 | `data/processed/t7 unified current fixture/report.txt`；`data/processed/t7 unified fixture smoke/report.txt` |
| Failure reporting 與既有輸出 | 缺少 `-InputPath`、路徑不存在、格式錯誤、研究閘門及既有輸出皆回傳非零碼。既有輸出測試前後報告和輸入 SHA-256 相同。另以 `-Children 0` 觸發 Generate CLI exit 2，Ingest／Evaluate 為 BLOCKED，部分報告與原始 log 都保留。格式錯誤的真實入口報告保留階段及退出碼，測試字串和原始檔名留在本機產物範圍。 | `data/processed/t7 unified native failure/report.txt`；`data/processed/t7 unified private parse failure/report.txt` |

首次新合成腳本試跑的比對程式安靜結束，空輸出未建立 log，導致報告階段停止。共用執行器現於啟動指令前建立 log，已整批重新驗收。Full、Smoke、Mean-only 三個新評估的指紋與前節使用者本機紀錄一致。重現性驗收範圍為沿用已保存 T4／T5／T6 的 Full 評估。

Unified Script Engineering Acceptance 為 **PASS**。Unified Script User Acceptance 為 **Pending**。Real Data Acceptance 為 **Pending Real Data**。真實資料流程須有正式來源匯出才可驗收，T7 research purpose 仍待團隊決議。T7 維持 In Progress，C／D 與 T8–T10 維持 Pending。變更待使用者檢查，尚未 stage 或 commit。

## T7 A+B 本機驗收與報告目錄

2026-12-05，使用者以 `.\ml\scripts\run-synthetic.ps1 -Budget both` 完成原版 Unified Synthetic 本機驗收，**PASS，89.22 秒**。歷史產物仍在 `%TEMP%/run-synthetic-df930584edc846129006c12ac70d2caf`。原 A+B 本機回歸為 562 項通過（105.71 秒）。原 Unified Automatic 工程回歸為 562 項通過（92.967 秒，`-SkipInstall`），原 Unified Automatic 的使用者驗收尚待提供。

標準驗收使用 `prototype-0.5.0`、140 人、seed 42，共 140 場、1,400 筆，787 對、613 錯，拒絕、待確認與去重各為 0 場。結構性缺值共 7,280 筆，特徵為 `m2-v1` 的 10／15 欄，使用正式五折。Full 與 Smoke 各完成六模型、30 份 verified fold model、8,400 筆 OOF，十項訓練完整性皆通過。選定範圍完整、涵蓋六模型、XGBoost 共用政策皆已驗證，正式研究資格為 false。

| 產物 | SHA-256 指紋 |
|---|---|
| Feature dataset | `f04b8e3562fb5bb457f239c47d97dd06af5fb5921e609a5251a81cf284528bbc` |
| Split | `499bc82c052460cd578286c3c3b0c6bc3e4f897b5dfd62c5a63a3c52e33be567` |
| Training Full | `fe301a2aeb78bd1b4ff0ba890736babd77e8544881e4f50a45a5dd1eede06f5e` |
| Training Smoke | `480cec43115ec90615bf1991c5e429d34bb0ff4d38c21c389467b48779ddaf8e` |
| Evaluation Full | `a40668f7183b6d8b6ced5574a6ebda0a5bf36096c6c0675ee4fc0480af029e26` |
| Evaluation Smoke | `2a37a96e11dc6abb37b97c9cb7b44cc729b8edc9b531124ab6b29757f1d67229` |

八次預期拒絕皆回傳 CLI exit 2（Research-Training、Research-Evaluation、Output-Protection、Invalid-Model、Cold-Start、Both-Modes、Wrong-Training-Binding、Wrong-Dataset-Split）。合法模型子集、獨立指標驗證、保護測試前後的產物完整性及 Git 檢查皆通過。以同一批 T4／T5／T6 產物重跑 Full Sequential 評估，所有評估檔逐 byte 一致。這項驗證的範圍是評估重跑。

三支腳本改用 `data/report/` 下的 automatic、synthetic、real 分類，預設建立含時間戳記的新 run。Git 忽略此根目錄。Automatic 使用 `-p no:cacheprovider`，保留報告、日誌和 JUnit XML，成功後預設清除該次 pytest 暫存。Synthetic 須指定 `-Cleanup` 才在驗證與證據保存後清理。Real 保留完整產物。README §3.1 說明 PowerShell process 層級執行政策。

| 最新工程驗收 | 結果 | 報告（相對於 `data/report/`） |
|---|---|---|
| Automatic，`-SkipInstall` | PASS，562 項通過，JUnit 記錄 79.117 秒。預設清理從 170.2265 MiB 降至 0.0666 MiB，回收 170.1599 MiB。 | `automatic/20261205-222821/report.txt` |
| Automatic，`-SkipInstall -Cleanup` 和含空白的 `-OutputDir` | PASS，562 項通過，JUnit 記錄 79.116 秒。清理從 172.2348 MiB 降至 0.0666 MiB，回收 172.1682 MiB。 | `automatic/explicit cleanup regression/report.txt` |
| Automatic，`-SkipInstall -KeepTemp` | PASS，562 項通過，JUnit 記錄 109.419 秒。保留暫存且新 run 無 pytest cache。兩個清理選項同時使用會遭拒。 | `automatic/20261205-222522/report.txt` |
| Synthetic，`-Budget both -Cleanup` | PASS，104.30 秒。140 人、seed 42，原版六個指紋皆吻合。清理前 29.1851 MiB、清理後 3.6693 MiB，回收 25.5157 MiB。 | `synthetic/20261205-222452-both-n140-seed42/report.txt` |
| Synthetic，20 人 Smoke，略過拒絕案例及評估重跑 | PASS，24.41 秒。清理狀態為 `SKIPPED`，訓練與資料產物仍在。 | `synthetic/20261205-222524-smoke-n20-seed42/report.txt` |
| Real 工程 fixture | Smoke PASS（3 人、30 筆、6 模型、3 折、180 筆 OOF）。Research gate 為 BLOCKED，同一 fixture 在正式五折因人數不足遭拒，原始檔 SHA-256 一致。 | `real/20261205-222452-smoke/report.txt`、`real/20261205-222513-full/report.txt`、`real/20261205-222514-full/report.txt` |

Automatic 初次的預設與明確清理都在 562 項通過後，因 pytest 在暫存根目錄建立的 `*current` 符號連結而拒絕刪除。兩次留下全部產物。修正版先驗證連結及同層目的目錄，只對符合 pytest 命名的內部連結執行非遞迴移除，再清該次暫存。以隔離 run 驗證路徑穿越、allowlist、run 根目錄、舊輸出、input 重疊、時間戳記碰撞及 junction 越界的防護。注入 stage 及刪除失敗，確認回傳非零、保留適用產物並記錄部分清理。見 `automatic/20261205-222629-safety/safety-results.txt` 與 `automatic/20261205-223044-cleanup-safety/safety-results.txt`。

合成標準 run 清理後，`generated/`、`raw/`、`clean/`、`features/`、`folds/`、`models-full/`、`models-smoke/`、`protection/` 與 `evaluation-repeat-full/` 均已移除。保留 `report.txt`、`logs/`、`evidence/` 與 Full／Smoke／子集評估目錄。以清理前發布的評估 manifest 核對保留的指標及其他評估檔案雜湊，並驗證複製的證據雜湊。訓練報告、設定、診斷與 manifest 供驗收查閱，重載模型須重建訓練產物。

Centralized Directory Engineering Acceptance 及 Cleanup Engineering Acceptance 皆為 **PASS**。Automatic 工程驗收使用既有環境，安裝路徑與最新腳本的使用者驗收待執行。Real Data Acceptance 維持 **Pending Real Data**。T7 仍為 In Progress，C／D 和 T8–T10 維持 Pending。分支維持 `feat/ml-model-evaluation`，HEAD 維持 `acbc7a9d5cbd3304e3b1f5d245c710b75053716d`。266 個受保護檔案的路徑和 SHA-256 與起始時一致，Git diff 和 index whitespace 檢查均通過，報告未被追蹤。變更待使用者檢查。
