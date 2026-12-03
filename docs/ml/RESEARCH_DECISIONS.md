# Phase 2 研究決策紀錄

2026-12-02（Asia/Taipei）。本頁記錄團隊提供的最新研究方向。研究決策與 SPEC Draft v0.4 不一致時，本次 ML 規劃依下表執行。欄位證據見 [DATA_SCHEMA.md](DATA_SCHEMA.md)，實作與驗收見 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)。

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

## 分工及與 SPEC 的差異

|原文件或既有系統|本次採用的範圍|
|---|---|
|SPEC §5.3 描述 Admin SDK 匯出|後端負責交付本機 JSON；ML 從本機讀取開始。資料庫管理、Firebase 部署與匯出作業由其他人負責。|
|SPEC §5.5 與附錄仍列 Round 1 排法 TBD／試玩|本次依現行題庫及預先產生的 140 份 plans 規劃。舊版曝光結果屬歷史開發驗收。|
|SPEC §6 預設 IRT 為主要方法，列三種難度模型及無猜測對照|比較表中六種模型；IRT 僅做五個 per-level b，排除 per-item、LLTM、hierarchical 及額外 Rasch 對照。選模兼顧 Round 1 評估與部署需求。|
|SPEC FR-9 描述 IRT 驅動的前端選題|現況使用 mock IRT。ML 負責序列化與候選題機率介面；適性選題策略與前端整合由其他組員負責。|
|SPEC §7.2–7.3 包含獨立測驗與效度／效率比較|無獨立參考測驗。此次交付以 Round 1 預測評估為主；Round 2 正式分析待施測設計確認後另定。|

ML 負責 ingestion、validation、cleaning、synthetic generator、features、校準／訓練、驗證比較、實驗報告、模型匯出、推論、測試及文件。題庫設計、遊戲與前端開發、招募、收案及參考測驗設計均在其他分工。正式原始作答、個別識別碼、憑證與逐筆產物留在受控目錄。

## 待團隊確認

- [TBD] 正式比較時如何權衡校準、預測誤差與部署成本？誰核定最終版本及其設定？
- [TBD] 資料疑義如何覆核及決定正式納入？正式比較前記錄決議。
- [TBD] 後續交付若有重做或跨裝置重複個案，由研究團隊確認使用範圍。本批歷史版本僅做相容性核對。
- [TBD] Round 2 的實際分派、曝光偏差分析、模型交付環境與正式評估範圍，由相關組員確認。
