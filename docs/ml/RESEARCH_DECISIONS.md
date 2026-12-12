# Phase 2 研究決策紀錄

2026-12-02（Asia/Taipei）。本頁記錄團隊提供的最新研究方向。本頁保留已核准的 ML 研究決策；與 SPEC 的歷史差異見下方分工表。新衝突須由團隊確認。欄位證據見 [DATA_SCHEMA.md](DATA_SCHEMA.md)，實作與驗收見 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)。

## 已確認的研究設計

|階段|資料、目的與可支持的結論|
|---|---|
|Round 1|使用重新設計的題庫全面重測，目標 140 位幼兒，每人一場十題。新版實收資料用來校準 IRT、訓練及比較模型。舊 prototype-0.3.3 的 35 場與 350 筆作答退出正式研究，資料刪除由團隊另行處理。以幼兒分組做交叉驗證，報告對新幼兒在此施測設計下的逐題預測表現。|
|Round 2|另一批幼兒參與固定選題 A 和適性選題 B。凍結模型後，A 可用於新 cohort 的外部**預測**驗證。B 的曝光由選題策略決定，需分開解讀。Round 2 資料不參與 Round 1 的調參或選模。|
|能力估計|不另做獨立參考測驗。θ 及 posterior SD 僅描述指定 IRT 模型下的估計與不確定性，不能宣稱有獨立測驗支持的能力外部效度。|
|現階段|交付可替換本機 JSON 的 pipeline。正式收案完成、品質確認與團隊選模後才進行全量重訓與正式匯出。|

## 模型與特徵

|已確認比較項|輸入及角色|
|---|---|
|Per-level Mean|僅由 train 的各關答對率建立參照。|
|Static XGBoost|固定 10 欄，含 knowledge、logic、hybrid one-hot。|
|Optimized XGBoost|相同 XGBoost 訓練器加入五個場內答前歷史欄，共 15 欄。共用 outer folds、訓練設定與評估列，檢驗歷史資訊增加多少預測價值。|
|Logistic Regression|線性機率分類器；用 static + 核心歷史特徵共 15 欄，以相同資訊與樹模型比較。|
|Random Forest|非線性比較；採用同 Logistic 的 15 欄輸入並限制樹深與葉節點樣本數。|
|Per-level IRT|L1–5 各一個 b，鑑別度 1，猜測下限 1/n_options，EAP 只用同場答前歷史。前端已有 mock 參數。部署模型仍待選定。|

前五種模型皆預測答對機率。IRT 另輸出任務特定的 θ 和 SE。T4 已固定 `m2-v1` 的 10 欄 `static` 與 15 欄 `optimized`，最近答對率視窗為最多三筆同場先前作答，空歷史保留缺值。Cold-start 的 k=0、3、5 共用 Q6–Q10，整段預測保持相同前綴。其他歷史特徵與需 fit 的前處理由後續研究階段處理。

## 資料來源與使用界線

Round 1 的正式比較固定使用以 `child_id` 分組的五折 GroupKFold。六個模型使用同一份 T5 outer assignments，static 和 optimized 特徵皆使用相同的幼兒及逐題測試集合。每位幼兒及其全部場次恰好在一折作為測試資料。各折的標籤、缺關和月齡分布用於解讀結果，切分只依幼兒分組及列數決定。小樣本 smoke 切分僅供工程驗證。若後續需要 inner 分割或前處理擬合，僅使用各 outer fold 的訓練幼兒。 [T5 資料契約](DATA_SCHEMA.md#t5-共用-outer-folds)

|來源|已知格式|允許用途|
|---|---|---|
|實際操作測試版的 fixture|`data/synthetic/round1_test_session.json`。單一 CompletedSession，10 筆，prototype-0.3.3，無外層 session_id 與 uploaded_at。|T1/T3/T4 regression；T2 格式依據。操作人員的測試作答不進研究樣本。|
|舊 fixture|同目錄 completed_session.json，prototype-0.1.0，包含 L6。|保留既有 Firebase integration test 與跨版本測例。|
|T2 synthetic|依題庫和 plans 產生多位虛構幼兒的本機 JSON，保存 seed 與生成設定。|跑相同 parsing、驗證、fold、訓練、評估及測試匯出流程。效能數字僅作工程檢查。|
|正式資料|研究團隊於蒐集與交付時確認受測資格，操作者確認 real 來源與使用範圍。正式模型只用當前題庫有效 R1 資料。禁止跨版本合併訓練、難度校準及沿用舊參數。|正式 R1 使用 eligible_formal_round1；fixture／synthetic 僅供工程測試。答對率、RT 或裝置資訊不作為任意排除依據。正式比較另評估錯答群組數及收案完整性。詳見 [驗收紀錄](DEVELOPMENT_PROGRESS.md#m11-最終驗收)。|

## T6 Checkpoint 核准範圍

Checkpoint A 核准共用訓練基礎設施。Checkpoint B 核准 Per-level Mean、Logistic Regression、Random Forest，預測幼兒首次回答候選題的答對機率。Checkpoint C 核准兩版 XGBoost。Checkpoint D 核准 Per-level IRT 校準、場次內 EAP 和六模型訓練驗收。

`9e417f2` 將平台 Baseline 改為免訓練的 Rule-based Predictor，原 XGBoost Baseline（`1f18222`）作為歷史參考。平台預測器獨立於六種正式比較模型。兩版研究用 XGBoost 以 m2-v1 與 T4 投影決定 10／15 欄順序。Checkpoint C 維持按幼兒分組的 inner validation、early stopping 與全 outer train 重訓規劃。

- `source_kind` 來自 T4，`split_mode` 來自 T5，`purpose` 由操作者明示，`budget` 來自設定檔。Engineering 接受通過既有驗證的三種來源與兩種 split、budget，也可執行已實作的模型子集。Research 要求當前且全部納入場次皆具資格的 real 資料、正式五折、full budget 和全六個模型已可用且全部獲選。
- Master seed 設為 42，各折 seed 為 `(master_seed + fold_id) % 2**32`。模型共用同一組外折及各折 seed，每折每模型建立新狀態。
- OOF 以 `(model_id, session_id, seq_num)` 唯一識別並核對固定的 fold、child、真值及機率。所有模型共享同一 input identity，題目 metadata 從 T4 join。
- 各折模型綁定 T4 dataset、T5 split、設定及 seed，產物原檔另存 SHA-256。整批產物通過覆蓋、對齊和重載檢查後才原子發布。任一必要折模型失敗中止整次執行。 [T6 產物契約](DATA_SCHEMA.md#t6-訓練產物)

### Checkpoint B 模型政策

- Per-level Mean 只用難度。各關訓練答對數為 s、作答數為 n。混合類別用 s/n，全對或全錯用 (s+0.5)/(n+1)。缺關以整折訓練答對數與總筆數套用相同公式，並記錄缺關。訓練只有單類時仍能使用平滑機率並記錄警示。
- LR 與 RF 使用同一組 optimized 15 欄。兩者各自在每折訓練集 fit `SimpleImputer(strategy="median", keep_empty_features=True, add_indicator=False)`。整欄訓練缺值時保留欄位並以 0 補該欄缺值，測試資料的合法值仍照常通過。LR 在補值後以同一折訓練集 fit `StandardScaler`。
- LR 使用 L2、`C=1.0`、`l1_ratio=0.0`、`lbfgs`、截距、`max_iter=1000`、`tol=1e-4` 及等權重。Full budget 遇到 `ConvergenceWarning` 中止，smoke 可保存預測並標記收斂警示。
- RF 平均各樹葉節點的正類機率。Full 為 300 棵，smoke 為 12 棵。兩者使用深度上限 4、葉節點最少 10 筆、`sqrt` 特徵抽樣、bootstrap、Gini、等權重、單工作程序及 fold seed。記錄只有根節點的情況。
- LR 與 RF 拒絕單類訓練集，測試集只有單類時照常預測。依 `classes_` 取標籤 1 的機率，保留合法端點。完整 pipeline 用 joblib 保存，只從可信本機訓練產物載入。發布前每折比較重載機率，容差為 `atol=1e-12, rtol=0`。

### Checkpoint C 模型政策

- Static 與 Optimized 分別使用 T4 的 10／15 欄，目標為 `target.is_correct`。NaN 直接交給 XGBoost，整欄缺值與常數欄保留其位置。
- 只取該折 outer train 的排序後唯一幼兒 ID，以 `GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=fold_seed)` 分組後再映射回作答列。至少需要 2 位內切訓練幼兒、1 位內切驗證幼兒，且兩側各有 0 和 1。人數不足或任一內切標籤單類時，用固定輪數直接 fit 完整 outer train。Outer train 單類、非法診斷、套件、fit 或重載失敗均中止。
- 探索模型在單一內切驗證集以 log loss 選 `best_iteration + 1`。即使跑滿預算，仍使用該最佳值。各版本可選出不同輪數。最終模型使用新 estimator、完整 outer train 及固定輪數，停用 early stopping。
- 共用 XGBoost 3.2.0 設定為 `binary:logistic`、`logloss`、`hist`、`cpu`、`n_jobs=1`、`max_depth=3`、`learning_rate=0.05`、`min_child_weight=5`、`subsample=0.8`、`colsample_bytree=0.8`、`reg_lambda=2.0`、`reg_alpha=0.0`、`gamma=0.0`，並傳入各折 seed。Full 的最大輪數／patience／固定輪數為 500／30／100，smoke 為 20／4／10。
- 其餘採 3.2.0 預設，包括 NaN 缺值標記、`gbtree`、`depthwise`、`max_bin=256`、`sampling_method=uniform`、`colsample_bylevel=1`、`colsample_bynode=1`、`num_parallel_tree=1`、`scale_pos_weight=1`、自動估計的 `base_score` 及無單調性或互動限制。 [XGBoost 3.2.0 參數參考](https://github.com/dmlc/xgboost/blob/v3.2.0/doc/parameter.rst)
- 最終模型使用原生 JSON，輸出未修改精度的正類機率。重載逐折比對 `atol=1e-7, rtol=0`，三個 B 模型仍使用 `atol=1e-12, rtol=0`。

### Checkpoint D 模型政策

- 每個外折獨立估 L1–L5 的共享難度。鑑別度 1，猜測下限為各題實際選項數的倒數。以 N(0,1) 定義能力尺度，在 `[-8, 8]` 上使用間距 0.1 的 161 點，離散權重總和為 1。同幼兒的條件 log likelihood 合併後再用 logsumexp 積分。使用 float64、`log_expit` 及 `logaddexp` 保留極端機率的 log likelihood。
- 難度採獨立 N(0,3²) 先驗。最佳化目標是各幼兒負邊際 log likelihood 的總和加 `Σ b²/18`。解析梯度按幼兒後驗權重加總各題導數，再加 `b/9`。答對項導數使用 log-space 的 `−(1−c)σ(z)σ(−z)/p`，答錯項為 `σ(z)`，其中 `z=θ−b`。
- Full 和 smoke 都以零向量為初始值，使用 SciPy 無有限 bounds 的 L-BFGS-B。固定 `maxiter=500`、`ftol=1e-13`（歷史 v4 為 1e-12）、`gtol=1e-6`，其餘採 SciPy 預設。接受條件包含成功狀態、有限值、目標無數值惡化，以及最終梯度無窮範數 ≤1e-4。缺整關或校準失敗時中止發布。非遞增順序、單類關卡照實記錄。整折只有一類時，工程訓練記弱識別警示，正式研究拒絕。 [SciPy L-BFGS-B](https://docs.scipy.org/doc/scipy-1.15.3/reference/optimize.minimize-lbfgsb.html)
- 在解附近以步長 1e-4 對解析梯度做中央差分並對稱化 Hessian。矩陣有限、正定且條件數 ≤1e10 時，以線性方程求逆矩陣對角線，再開根號為 `b_local_sd`。不可靠時保留診斷及警示，`b_local_sd` 為 null。這是懲罰目標的局部高斯近似。能力 SE 則是給定固定 b 的後驗 SD，預測評估的不確定性留待 T7。
- 場次第一題的 θ=0、SE=1。後續用同場嚴格答前歷史在相同網格更新後驗，將 EAP θ 代入候選題的反應公式。每題在新增作答前輸出預測與答前能力。測試資料只更新場次內能力。Python 與 TypeScript 共用相同的先驗和機率語意，Python 對後驗採 logsumexp 正規化。

## 分工及與 SPEC 的差異

|原文件或既有系統|本次採用的範圍|
|---|---|
|SPEC §5.3 描述 Admin SDK 匯出|後端負責交付本機 JSON；ML 從本機讀取開始。資料庫管理、Firebase 部署與匯出作業由其他人負責。|
|SPEC §5.5 與附錄仍列 Round 1 排法 TBD／試玩|本次依現行題庫及預先產生的 140 份 plans 規劃。舊版曝光結果屬歷史開發驗收。|
|SPEC §6 的六模型比較與固定猜測 IRT|正式 IRT 使用五個 per-level b。選模兼顧 Round 1 評估與部署需求。|
|SPEC FR-9 的前端選題|2026-12-12 使用者於 90%／92% 實玩後確認預設最接近 92%，取代原 mock IRT 選題；不記錄 mock θ／SE，測試版可比較 90%。目標值是試玩設計設定，不是已證實的幼兒最佳值。前端整合與驗收依 SPEC FR-9。|
|SPEC §7.2–7.3 包含獨立測驗與效度／效率比較|無獨立參考測驗。此次交付以 Round 1 預測評估為主；Round 2 正式分析待施測設計確認後另定。|

ML 負責 ingestion、validation、cleaning、synthetic generator、features、校準／訓練、驗證比較、實驗報告、模型匯出、推論、測試及文件。題庫設計、遊戲與前端開發、招募、收案及參考測驗設計均在其他分工。正式原始作答、個別識別碼、憑證與逐筆產物留在受控目錄。

## M3.1 工程基準與研究界線

外折 3 的 v4 相對目標改善為 3.12612e-13，先觸發函數容差，當時梯度範數 1.89745e-4 超過門檻。A1 僅收緊 ftol，沿用相同模型、初值、導數與梯度驗收門檻。候選診斷僅使用外折訓練作答。正式採用後另以 production factory、SciPy、參數 codec 與逐場重播完成工程驗收。

工程題庫及出題表同步至 `prototype-0.5.0`。歷史資料和題目參數繼續綁定各自的 metadata，分析時分開處理。`m2-v1` 保留 `n_options` 和 `type_hybrid`，新版正式資料中兩欄各固定為 9 和 0。工程比較集合沿用六模型，per-level IRT 維持固定 `c = 1/n_options`，因此此版正式題使用 `c = 1/9`。

LLTM、階層式 IRT 與無猜測 Rasch 為尚未實作的替代研究候選。正式 R1 cohort 題庫、跨遊戲能力預測、cold-start 評估目標、IRT 比較範圍及部署模型均待團隊決定。工程 cold-start 規劃仍以 `k = 0/3/5` 共用 Q6–Q10，模型選擇排在 T7 比較之後。

## T7 Sequential 工程評估

Full 與 Smoke 共用完整樣本與相同指標規則，並獨立標記 T6 訓練預算。Pooled 指標使用所有 held-out 作答直接計算，逐折彙總採有效 folds 的等權平均及樣本標準差（`ddof=1`）。分難度固定輸出 1–5。Pooled Brier 是工程驗收優先呈現的候選指標。正式研究主要指標、cold-start 目標及最終模型均待團隊確認。

ROC-AUC、Brier、Accuracy 與 ECE 使用原始 p，Accuracy 對 `p >= 0.5` 判為正類。Log Loss 與校準 logit 先截尾至 `[1e-6, 1-1e-6]`，Log Loss 取自然對數。ECE 用 `inverted_cdf` 分位點，合併重複 cut 並移除等於最大 p 的 cut。等於 cut 時歸左箱，保留小箱。直方圖固定十個等寬箱。

校準診斷採聯合無懲罰 logistic，`logit(E[y]) = alpha + beta * logit(q)`。Intercept 為聯合估計的 alpha，calibration-in-the-large 則另需固定 slope 為 1。以兩類 logit 的最小／最大值判別完全或準完全分離。常數或設計秩不足時回傳原因。有限解以標準化 logit 的 score equations 求得，使用 SciPy `root(method="hybr")`、解析 Jacobian、最多 1,000 次函數評估。只有 solver 成功、標準化平均梯度無窮範數不超過 `1e-10` 且轉回原 logit 尺度的係數有限時才回傳估計。此模型僅提供校準診斷。

十個配對以相同作答鍵計算左減右。Accuracy／AUC 以較高值為佳，Brier／Log Loss／ECE 以較低值為佳。校準係數保留理想值 0 和 1 及原尺度差異。Optimized XGBoost 和 Static 共用固定的外折、內切分組、seed、預算與早停政策，各自選輪。差值是既定訓練流程納入歷史特徵的預測對照。

Checkpoint D 的工程區間在完整 held-out 幼兒母集合上以 PCG64 seed 42 有放回抽樣。每次抽回與原樣本相同數量的幼兒，保留所有評估作答與重數。Full 1,000 次，Smoke 50 次。Pooled ECE 在每次抽樣重建等頻箱，Reliability 圖則用原箱邊界重算觀察答對率。配對區間只納入兩側同次皆有定義的差值。各區間用有效值的第 2.5 及 97.5 百分位（線性插值），只剩一個有效值時兩端相同。區間條件於固定 held-out 預測，未含重訓、選模、多重比較修正或因果識別。正式研究協定、主要指標與模型選擇留待團隊核准。

## T10 工程搜尋政策

T10 A 以既有 T6/T7 Baseline 為對照，新增工程用搜尋設定。Mean 與 IRT 維持既定政策。預設保留 Static XGBoost 的 10 欄、Optimized XGBoost／LR／RF 的 15 欄，並允許在明示的工程實驗中使用合法子集或消融。Static XGBoost 的候選僅取靜態欄；Optimized 分支在自訂實驗中可移除部分或全部歷史欄，報告應顯示實際投影。兩版 XGBoost 共用超參數候選清單、搜尋方法及每投影預算；欄位差異與各自 inner 選出的超參數須在結果中記錄。

工程預設為 5 outer／4 inner `GroupKFold`，以 `child_id` 分組，Sequential Brier 為主要搜尋指標。以合併的 inner validation 列計算候選分數，單類驗證折仍可評分。所有需 fit 的量均在該 inner train 擬合，Tuned XGBoost 將固定 boosting rounds 視為搜尋維度。既有 Baseline 的 grouped early stopping 政策繼續適用於 Baseline。B 以同一批候選重用各 outer folds 的搜尋預算，Mean／IRT 沿用 Baseline 的 fold seed。Grid、Random、合法範圍、seed、同分與失敗政策見 [資料契約](DATA_SCHEMA.md#t10-checkpoint-a-實驗設定契約)。

T7 呈現六模型與 Baseline／Tuned 對照，由團隊選定模型。全資料分組搜尋僅使用合格 Round 1 資料，結果與選模證據須人工核准，再交給 T8 全量 refit 及 freeze。T9 使用核准且凍結的版本及實際欄序。正式研究的搜尋空間、主要指標、選模與核准規則均為 Pending，既有資料資格與三階段證據檢查繼續適用；團隊決策記於本文，不另設程式核准層。

Checkpoint C 的配對區間共用同一組幼兒重抽樣，條件於兩組已生成的 held-out 預測。全資料 Group CV 的分數只用於所選模型的最終調參。人工核准契約已可用 Synthetic／Fixture 驗證全量重訓與交接。合格當前 Real R1 沿用相同三階段與 v2 Bundle。比較涵蓋全六模型，Delivery 只重訓人工確認的子集與固定輪數。確認檔綁定實際證據；程式內部保存指紋，可選填舊 pin。研究指標、範圍、輪數採用規則與部署選擇由團隊討論，以下待決事項仍待確認。

## 2026-12-12 最終 LR 調參決策

使用者確認團隊已選定 Logistic Regression，並明確選擇：**以新版 22 位真實幼兒決定超參數，再以 22 real + 48 synthetic 學習遊戲模型的最後係數**。不納入 prototype-0.4.2 的 17 real / 53 synthetic，不把 48 synthetic 算作實收受試者。

本次沿用 r1-01 已綁定的原搜尋政策：15 欄 optimized、4-fold GroupKFold、seed 42、Sequential Brier；C 為 0.01/0.1/1/10，class_weight 為 null/balanced。32 次 fit 完成，選出 C=0.1、class_weight=null；使用者已確認報告與設定，700 筆全量重訓及模型交接數值檢查完成。全資料搜尋分數僅供調參，模型泛化表現另看既有真實資料 OOF；增強後模型的效果由新 Round 2 真實幼兒驗證。

Mixed cohort 須標記 synthetic / engineering。原 synthetic 新版 48 場中有 15 個 child ID 含非法 0/1；僅在新副本一致重編 ID 並保存對照，70 場/700 筆通過 T1/T3。生成器程式、設定及 seed 未交付，不宣稱這批 synthetic 可重現或與驗證幼兒獨立。

現有 refit-approved 綁定調參與重訓使用同一 T4；不得將 22 real 的 approval-request 用於 70 mixed 資料，亦不得修改既有綁定來放行。本次以獨立的 v3 增強重訓流程保存 real-only 調參來源與 mixed 重訓來源，沿用 engineering 資格限制。兩批資料、核准紀錄、700 筆前處理及模型預測已核對；跨平台分組修復已通過完整 Python 回歸與 140 人 Full Nested CV；PowerShell／Windows 補跑列為部署前驗收事項。實測及交接見 [Final Tuning Report](FINAL_TUNING_REPORT.md) 與 [Final Model Handoff](FINAL_MODEL_HANDOFF.md)。

## 2026-12-12 跨平台分組修復

延續最後檢查，使用者同意繼續修復分組重現性。新建 outer／inner folds 採 `PortableGroupKFold-v1`：作答筆數降序、同筆數以 `child_id` 降序，再放入當前筆數最少的折，同量時優先較小 fold ID。這明確定義原 GroupKFold 在同筆數幼兒間的處理順序，並重現既有 140 人驗收的幼兒分派。新的分組指紋包含實作版本；既有研究分組與交付模型保留，重載沿用保存的分組。

## 待團隊確認

- [TBD] 正式報告如何陳述既有六模型選模理由及最終部署格式；LR 與本次調參資料政策已確認，見上節。
- [TBD] T8 正式 XGBoost 全量重訓的 boosting rounds 來源與決定規則。工程測試用呼叫端明示的固定輪數。

- [TBD] 正式比較時如何權衡校準、預測誤差與部署成本？誰核定最終版本及其設定？
- [TBD] 資料疑義如何覆核及決定正式納入？正式比較前記錄決議。
- [TBD] 後續交付若有重做或跨裝置重複個案，由研究團隊確認使用範圍。本批歷史版本僅做相容性核對。
- [TBD] Round 2 的實際分派、曝光偏差分析、模型交付環境與正式評估範圍，由相關組員確認。
