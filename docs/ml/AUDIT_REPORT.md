# ML 專案稽核報告

**2026-12-03 補驗。** 下表與內文保留 12 月 2 日稽核當時的證據狀態。後續已完成本機 root export 對帳與版本相容性驗收，研究團隊確認現版 35 場 R1 的研究來源。完整計數及歷史快照實驗見 [M1.1 最終驗收](DEVELOPMENT_PROGRESS.md#m11-最終驗收)。部署中的 Rules、最終收案量與模型評估仍待後續核實。

| 稽核項目 | 快照 |
|---|---|
| Audit Date | 2026-12-02（Asia/Taipei） |
| Git Branch / Commit | `model-opt` / `8661ce295e36437765b28b3040d1a2065eeed6a6` |
| Working Tree Status | 開始稽核時 clean，文件描述產出前的 HEAD。後續 session 先比對 HEAD、工作樹及引用檔案。 |
| SPEC Version | Draft v0.4（2026-11-23） |
| Question Bank Version | `prototype-0.3.3`，出題表與 mock 參數的 bank_version 相同 |
| Model Version | 前端 `mock-v2-five-stages`；離線 baseline 未定義研究版本號，booster 檔內 XGBoost 格式版本為 3.2.0 |
| Actual Data Availability | 使用者回報 Round 1 已開始收案。本機資料目錄僅有 synthetic fixture，未發現授權的真實 JSON export。 |
| Unverified Components | 實際部署版本與 Rules、真實樣本數與資料品質、Round 2 正式資料、實機與 Emulator 整合、完整 baseline 重訓均為 UNVERIFIED。 |

**證據標記**　SOURCE 代表此 commit 的程式路徑，SPEC 代表研究要求，VERIFIED 代表本次實際檢查，INFERENCE 代表推論，UNKNOWN 代表缺乏證據。功能表中的 UNVERIFIED 表示尚無法驗證。行號以此 commit 為準。

**Inspected Files**　AGENTS.md、CLAUDE.md、README.md、SPEC.md、docs/ 的中文版研究提案 PDF 與 google-sheets/{README.md,Code.gs}；根目錄與 web/ 的 Firebase 設定、Rules、web/vercel.json、web/{package.json,vite.config.ts}、.github/workflows/frontend.yml；content/ 題庫、音檔清單、web/scripts/、web/src/{main.ts,types,setup,tutorial,game,session,firebase,adaptive} 的施測路徑、web/tests/；data/synthetic/completed_session.json、models/item_params_mock_v1.json、models/baseline/baseline.py 及 outputs/ 五個產物。欄位層證據見同目錄 [DATA_SCHEMA.md](DATA_SCHEMA.md)。

## 1. Executive Summary

- **SOURCE** 正式入口只開放 Round 1。每場 10 筆首擊結果足以定義逐題預測目標；能否估出穩定模型取決於實收幼兒數、條件覆蓋與資料一致性，均待匯出確認。見 `web/src/main.ts:129,315,369,436`。
- **VERIFIED** 目前 XGBoost 產物的測試標籤、孩子順序與 split 可由預設模擬器重現。測試 AUC 約 0.761 僅描述此模擬分布。模擬 session 長度、題號、題型與選項數都偏離現行施測。
- **SOURCE** 前端 Condition B 唯一的線上預測器為固定猜測率 IRT，直接載入 mock 難度。XGBoost 走獨立離線 CSV 路徑。從真實 RTDB export 一路到研究評估及凍結交付，repo 中仍有缺口。

## 2. Project Background

圖形尋寶是機器學習課程的幼兒施測 pilot。語音指定一個特徵，幼兒點選對應圖案。任務 A 預測作答前的答對機率；任務 B 估計辨識特徵的相對能力 θ 與不確定性。資工端負責資料與模型，幼教端負責適齡性、招募及獨立參考測驗。能力效度與效率須有額外證據；SPEC §7.2 在缺少參考測驗時只規劃探索性解讀。

## 3. Repository Structure

| 位置 | 職責與技術 |
|---|---|
| content/ | 唯一題庫、固定選項順序、音檔及衍生文字稿。Vite 的 publicDir 隨 build 提供靜態檔。 |
| web/src/、web/scripts/ | Vite 8 + TypeScript 5.9、原生 DOM、SVG、Firebase JS SDK 13。main 編排施測，setup 分派，game 計時，session 管本機狀態，adaptive 做數值運算。腳本驗題庫、產生 plans 和語音稿。 |
| firebase.json、web/firebase.json、database.rules.json | Firebase Hosting／RTDB Emulator；兩個 database 部署入口均指向根規則。兩份 Rules 本次比對相同。根別名 dev/prod，web 別名 default/staging 指向 dev。另有 Vercel Hosting 設定。部署目標 UNKNOWN。 |
| docs/google-sheets/ | Apps Script 接收額外的施測者登記，用 session_id 去重；分析資料主體在 RTDB。 |
| models/、data/ | JSON mock 與 Python 單檔比較模型（NumPy、pandas、scikit-learn、XGBoost）。data/synthetic 只有舊 session fixture。 |
| web/tests/、.github/workflows/frontend.yml | Node test runner、Python 標準庫 EAP 參照、獨立 Emulator 整合測試；CI 使用 Node 24 跑兩種 build 與單元測試。 |
| ml/、reports/ | AGENTS 建議的 Python package、匯出／評估 scripts 與報表目錄未出現在此快照。根 src/ 只有佔位檔。 |

## 4. System Architecture

```mermaid
flowchart LR
  Bank[content 題庫與音檔] --> UI[Vite 平板遊戲]
  Plans[固定出題表] --> UI
  Mock[每關 mock 難度] --> IRT[TS IRT 與選題]
  UI <--> IRT
  UI --> Store[本機草稿及完成佇列]
  Store --> RTDB[Firebase RTDB]
  Store --> Sheet[上傳成功後另送 Sheets 登記]
  CSV[外部準備的平表] --> Python[baseline.py]
  Sim[內建模擬器] --> Python
  Python --> Out[booster 與評估檔]
  RTDB -. 尚缺匯出與攤平程式 .-> CSV
```

SOURCE：`web/vite.config.ts:4`、`web/src/main.ts:1,105,296,466`、`web/src/session/local.ts:18`、`models/baseline/baseline.py:212 main`。測試入口略過兩種網路寫入；開發模式一律連本機 Emulator（`web/src/firebase/index.ts:33 getDb`）。研究架構僅用 Spark 所需服務，無 Auth、Firestore、Storage、Functions。

## 5. Research Design

| 設計問題（SPEC §4、§6–7） | 可觀測證據及限制 |
|---|---|
| R1 蒐集多難度資料以校準 b、訓練正確率模型 | 目標 140 位新孩子各 10 題。每份 plan 含兩個共同校準題（anchor），不同孩子可藉共同題比較。實收量 UNKNOWN。 |
| R2 以另一批 140 人做受試者內比較 | A 固定、B 適性，各 10 題；目標各半先做 A 或 B。現有 UI 手選順序，跨機隨機分派與兩輪人員互斥靠研究程序。 |
| 外部驗證、效度、效率 | 凍結 R1 模型後以 R2 A 評估泛化；B 題目受前序表現影響，分布不同。效度需獨立參考測驗；效率規劃比較第 3/5/7/10 題的 SE、效度或精度門檻。尚無對應分析產物。 |

難度有兩種尺度。題庫 level 是盤面設計，正式 L1–L5 的「選項數／變化維度」依次為 3/1、6/1、3/2、9/2、9/3；IRT 的 b 是另一個連續參數。SPEC FR-5 描述每關 10 題及 2 個位置變體。VERIFIED 題庫含 1 練習及每關 12 題，正式題 color/size/shape 各 22/20/18。變體教育等值性仍待審查。見 `web/scripts/validate-bank.ts:14–52`。

## 6. Round 1 / Round 2 Workflows

1. **R1**　從首頁開始新孩子、選月齡及施測者 → 教學與練習 → 從 140 份預先排序的 plan 中按本機 assignment 選一份 → 首擊決定結果 → 滿 10 題上傳。到本機分派上限即擋下。VERIFIED 140 份計畫合計 1,400 個位置；L1–5 曝光 364/224/224/364/224，兩個 anchor 各 140，其餘各 18–21。這是表定曝光，作廢、替換與裝置分派會改變實際計數。
2. **A**　測試入口選 R2 及順序，使用固定 10 題，每關兩題。有 seen 的固定題會嘗試用同關未見且非保留題替換，找不到回原題。A 不記線上 θ；若要 A/B 比較須由 A 歷史及凍結參數離線重算。
3. **B**　同孩子兩場各自清空 history。候選池排除練習、固定 A 題與本機 seen，呈題時即記 seen；依當前 θ 選題，答完記前後估計值。測試入口兩場均不寫 RTDB。正式版程式強制 round=1。

SOURCE：`web/scripts/generate-plans.ts:7–22`、`web/src/setup/plans.ts:5 round2Order,10 fixedPlan,28 adaptivePool`、`web/src/main.ts:118 showSetup,300 showNextQuestion,311 showQuestion`、`web/src/session/local.ts:54`。已看過的題及分派存在瀏覽器，沒有全場域分派資料表。

## 7. End-to-end Data Flow

```mermaid
flowchart TD
  Setup[匿名代號與月齡] --> Practice[教學與練習]
  Practice --> Item[正式呈題與播放]
  Item --> Click[第一次播畢後的首次點擊]
  Click --> R[response 與本機 draft]
  R -->|未滿十題| Item
  R -->|作廢或離開| Drop[清除活動草稿]
  R -->|完成| Pending[pending 以 session_id 為鍵]
  Pending --> Child[嘗試新增 children]
  Child --> Session[一次 set sessions 與 server timestamp]
  Session --> Receipt[本機 receipt]
  Receipt --> Log[獨立 Sheets 佇列]
  Session -. 授權匯出後 .-> Flat[依版本 join 題庫 每列一筆作答]
```

`web/src/game/audio.ts:1 questionAudio` 從首次 ended 計秒，重播時間計入。作廢不產生 response export。完成資料與 Sheets 分開補送；同頁重用 in-flight promise，逾時 15 秒仍可能稍後成功。若伺服器已收而 receipt 未落盤，重載後重送同鍵可能被拒；若另開新場又會產生新鍵。詳見資料契約 §10–13。

## 8. Existing IRT Implementation

`web/src/adaptive/irt.ts:15 probability,20 information,29 estimateAbility,45 selectMostInformative` 接受 difficulty=b、optionCount=n，觀察另有 correct。鑑別度固定 1，c=1/n，P=c+(1−c)σ(θ−b)。資訊量為 (dP/dθ)²/[P(1−P)]。空歷史回 θ=0、SE=1，以 N(0,1) prior 在 −8 到 8、步長 0.1 的 161 點累積 log likelihood，正規化後回 posterior mean 與 SD。傳入目前歷史評分，資訊量差小於 1e−12 的候選用 Math.random 打破平手（未存 seed）。

`web/src/main.ts:296 parameters,383 showQuestion,507 init` 依 level 查 `difficulty_by_level`；五關 b 為 −1.8/−1.1/−0.4/0.3/1.0。上傳當題 p 使用 before，after 加入本題。前端靜態 import 指名的 mock JSON，啟動時檢查題庫版本；更換參數需符合鍵名、所有 level、版本並重建前端。無通用 predictor API、XGB loader 或訓練版參數註冊。Python 對照在 `web/tests/irt-reference.py:8 eap`，沒有估 b 的程序。

## 9. Historical XGBoost Baseline Analysis

以下為歷史 XGBoost Baseline 的稽核快照。函式及行號對應上方稽核所列的 `model-opt` commit。同一舊版訓練器在上游更新前的 main 版本為 `1f18222`，當時已擴充為十個欄位。

| 階段 | SOURCE 與限制 |
|---|---|
| 入口、來源 | `main:212` 接受 --data 的 flat CSV 或 --synthetic；兩者都給時取 synthetic。未讀 RTDB、題庫或舊 fixture。預測答前的二元 is_correct。 |
| 清理 | `load_data:73` 支援 snake_case／camelCase aliases。要求 child_id、age_month、question_type、question_difficulty、label、seq_num。可選 round 只留 1，可選 is_test_data 轉 bool 後排除；缺欄時略過篩選。標籤先 astype(int)，題型轉小寫後檢查，再 dropna。缺標籤可在 dropna 前報錯；字串旗標的 truthiness、非二元數值截斷、未驗整數／唯一鍵等須重新驗證。缺 n_options 整欄時以 ≤3→3 否則 9 推算，L2 錯。 |
| 模擬 | `make_synthetic:101` 預設 seed 42、30 人×30 題，36–71 月，θ=(月齡−54)/12+常態噪音，隨機 0–6 級與四種技能，b 隨級別及技能，固定猜測下限再 Bernoulli 抽樣。假題號、四碼孩子 ID、無 anchor、無 round；序號由 1 開始卻用 seq%10+1 和 seq//10 分場。VERIFIED 每人依序產生 9、10、10、1 筆四場，練習級混入 label。 |
| Features | `build_features:145` 將月齡、關卡、選項數、場內位置轉 float，加固定四個 type_* one-hot，共 8 欄，無 scaling、補值或學習型 encoder。hybrid 留相容欄。未用 ID 或本題 RT／所選答案。 |
| 分割 | `split_by_child:126; main:231` 唯一 ID 排序、seed shuffle、切 70/15/15（val/test 四捨五入至少 1），assert 三組互斥。預設實際 22/4/4 人，660/120/120 列。很小樣本時可能沒有 train 或 val。沒有 GroupKFold，存 split 供後續相同分割比較。 |
| 訓練 | `make_model:155` XGBClassifier，binary:logistic、hist、500 trees、η=.05、深度 3、min_child_weight=5、row/column subsample=.8、λ=2、logloss、val early stopping 30、單執行緒、random_state=42。CLI seed 控制生成與切分，模型 seed 仍為常數。缺 XGBoost 自動換 sklearn HistGradientBoosting（深度3、.05、500 iter、L2=2、early stopping 30、內切 .15）；內切非 child-grouped，所得結果須分開標示。 |
| 評估 | `evaluate:184, expected_calibration_error:173, calibration_table:197` 機率 clip 至 [1e−6,1−1e−6] 用於指標；Brier、log loss、ROC-AUC（單類回 null）、10 等寬 ECE、平均 p/y；校準表略過空 bin。額外 reference 是整個 train 平均。無 per-level、calibration slope/intercept、等頻圖、CI 或 fold SD。 |
| 交付 | `main:260–280` 存 child_split.json、baseline_metrics.json、baseline_calibration_test.csv、baseline_test_predictions.csv、baseline_xgb.json（fallback 才寫 joblib）。逐筆輸出僅 child_id/y_true/p_baseline，欠 session_id/seq_num，跨模型比對靠列序容易錯；真實 split／預測產物含 ID，現有 outputs 是受版控路徑。 |

**VERIFIED 產物檢查。** 預設 generator 重建的 split、測試 ID 序與全部 120 個測試標籤吻合既有檔案；由預測 CSV 重算 log loss 0.584891、Brier 0.199941、AUC 0.760628、ECE 0.045112，與 metrics 檔四捨五入相符。train prior 的 test Brier 0.250000、AUC 0.5。booster 記載 best_iteration=106。沒有重訓或確認原始執行環境；檔案沒有 training manifest、bank_version 或研究 model_version。Optimized 僅存在於註解與可共用 split，沒有第二個 estimator。

## 10. ML Implementation Status

狀態按可追蹤的程式路徑判定；測試結果另列。表內 B 指 `models/baseline/baseline.py`。

| 能力 | 狀態 | 檔案／入口、邊界與測試 |
|---|---|---|
| Firebase Data Export | MISSING | SPEC §5.3 指定 ml/scripts/export_rtdb.py，檔案不存在；Firebase adapter 只有寫入。 |
| Data Validation | PARTIAL | web/scripts/validate-bank.ts:19 起與 Rules:8,14,17。題庫驗證已跑；無 export validator。 |
| Data Cleaning | PARTIAL | B:73 load_data 只清 flat CSV，無完整性、版本或重複檢查，無 ML 單測。 |
| Synthetic Data Generator | OUTDATED | B:101 make_synthetic，可重現，與現行五關／十題不合。 |
| Static Feature Engineering | IMPLEMENTED | B:145 build_features 被 main 呼叫，固定八欄，booster feature_names 已核對。 |
| Historical Feature Engineering | MISSING | web/src/main.ts:383 僅 B 即時計算 θ，無離線 prefix 特徵建表。 |
| Per-level Mean Baseline | MISSING | B:251 附近計算全 train prior，沒有分關統計。 |
| Logistic Regression / Random Forest | MISSING（兩者） | SPEC §6 列出，repo 無訓練入口或測試。 |
| Static XGBoost | IMPLEMENTED | B:155,212；已有可核對產物，未驗證重訓。 |
| Optimized XGBoost | MISSING | B:231 儲存 split，無歷史特徵、調參或第二模型路徑。 |
| Per-level IRT Calibration | MISSING | mock JSON 與 irt.ts:29 為固定 b 下的 θ 推論；無 fit、難度 SE 或 fold 內校準。 |
| GroupKFold | MISSING | B:126 為單次 group holdout；已核對預設 split 互斥。 |
| Evaluation Metrics | PARTIAL | B:173–195，有四種指標；缺 SPEC §7 的 slope/intercept 與不確定性。 |
| Calibration Plot | PARTIAL | B:197 產生等寬表，未產圖或區間。 |
| Cold-start Analysis | MISSING | 空 history prior 有單測設計，無 k=0/3/5 後綴評估。 |
| Model Export | PARTIAL | B:273 附近 save_model；無與題庫綁定的凍結研究交付程序。 |
| Inference Interface | PARTIAL | irt.ts:15 及 main.ts:296 僅支援 IRT；baseline 只在離線 main 呼叫 predict_proba。 |
| End-to-end Pipeline | PARTIAL | B:212 可走 CSV／合成至產物；真實 export→清理→fold→模型交付路徑中斷。 |
| Unit Tests / Integration Tests | PARTIAL | web/tests/core.test.ts:22–154、tester-log.test.ts:22–143、firebase.integration.ts:17 起；涵蓋出題、parity、佇列、規則，無 ML pipeline suite。 |

**本次測試紀錄。** Node 22.22.2 執行 `node web/scripts/validate-bank.ts --require-audio` 成功（61 題、16 種音檔存在且非空）。以 Node test runner 執行兩個 *.test.ts，tester-log 五項通過；core 在載入時找不到 firebase 套件，該檔案例未執行，包含 `core.test.ts:41` 的 θ/SE <1e−6 parity。Emulator integration、production build、平板、訓練與部署未執行。整合測試會先把舊 fixture 的題目改為現行第一份 plan，因此它不驗證舊原始資料的語意一致性。

## 11. Existing Code Reuse Opportunities

可沿用題庫驗證與版本對照、audio 計時語意、固定欄序的 build_features、機率指標及 EAP 數值參照。可讓 static 與 historical 模型共用經驗證的 response 主鍵、同一 child split 與同一評估函式。歷史特徵需另建依 session/seq 的答前 prefix；目前 build_features 沒有這個步驟。舊 generator、n_options fallback、對未清理 CSV 直接轉型與以列序交接預測都需要重新對齊，才適合真實資料。

## 12. Data Quality Risks

| ML 問題 | 現有欄位的支持度（INFERENCE） | 實收資料要驗什麼 |
|---|---|---|
| Static features | 高，可由月齡、seq、題 ID/version 回接盤面 | 缺欄、重複鍵、題號及版本命中率、選項與標籤一致性 |
| Historical features | 場內足夠；作廢／練習無軌跡 | 完整 1–10、單調呈題時間、單位、重播、缺失與極端 RT |
| Per-level IRT | 有 outcome、level、n 與 child link | 各關作答數、兩類 outcome、anchor 曝光、難度與位置共變，估計精度未知 |
| Child-level GroupKFold | 有匿名 ID，能以 ID 分組 | 有效孩子數、重開首頁後同人異碼、每 fold 類別覆蓋 |
| Cold-start | 有時序可重建 k=0/3/5 前綴／後綴 | 小樣本、題序與難度綁定，k 增加會改變預測題組 |
| R2 external validation | A 欄位可支援，B 有選題偏差 | 尚無正式 R2 路徑開放證據或樣本；須核對新 cohort、固定 A、凍結版本與完整配對 |

**VERIFIED** 舊 fixture 有十筆與舊版標記，9 個題號可在現版找到，另含 L6。即使題號相同，跨版本仍可能指向不同盤面。實際缺值率、重複率、不完整率、RT 異常率及曝光分布皆 UNKNOWN。完整檢核規則見資料契約。

## 13. Technical Risks

SOURCE／INFERENCE：create-only 與固定 session_id 能防同鍵覆寫；children 與 session 分開寫，ensureChild 吞下所有寫入例外。child_id 的存在、跨裝置唯一性及同人同碼均無端到端保證。Rules 僅驗部分欄位；成功寫入不等於可訓練。完成者才進資料庫，可能有退出選擇偏差。本機 assignment、seen、receipt 隨瀏覽器儲存狀態改變；前端 userAgent 與時間戳含裝置訊息。IRT 的 SE 是能力後驗 SD，未納入 mock b 的估計誤差。見 `web/src/firebase/index.ts:73,101`、`web/src/session/local.ts:23`。

## 14. Implementation Gaps

資料交接缺少授權 export、按版本回接的 flatten、品質隔離與逐列追溯。評估交接缺少以孩子為單位的 fold、共同 held-out 預測鍵、fold 內 fit、cold-start 與外部驗證。模型交接缺少真實資料校準、feature contract、artifact provenance 與線上載入約定。哪些項目屬下一階段須依團隊最新決策，這份清單記錄現況。

## 15. SPEC、提案與程式差異

| 議題 | 文件設計 | 此 commit 的實際行為 |
|---|---|---|
| 世代與樣本 | PDF §5/7 約 30×30、兩輪同批；SPEC FR-7/8 改為兩批各 140、每場 10 題 | 正式 R1 每場 10 題；baseline 模擬仍 30×30。招募狀態無法由程式驗證。 |
| 題型與行為 | PDF 提 3×3、錯誤點擊；AGENTS 摘要仍 0–6、3/9 格 | 現版五關與 3/6/9 格，首次點擊即結束，無 wrongClicks 欄。 |
| 研究模型與比較 | PDF Rasch；SPEC §6 固定猜測率、三種 b 參數化、無猜測對照與每關平均 | 僅前端固定猜測率 mock b、離線 static XGB + 全域平均。 |
| 評估與交付 | SPEC §7 GroupKFold、等頻 bin、CI、外部 A；AGENTS 建議 Python CAT package | 單次 child holdout、等寬表；Python EAP 在 tests，沒有可訓練 CAT package。 |
| 分派與版本 | SPEC 要 counterbalance、凍結、共用 A；AGENTS 描述 dev DB | 本機人工選順序、重做可換 A 題，正式 R2 鎖定；DEV 一律 Emulator。app_version 是 package 版號，不能單獨判定部署 commit。 |

## 16. Questions Requiring Clarification

- 能否提供已授權、去識別、保留穩定鍵與版本欄位的本機 RTDB export，以及取樣期間、正式部署 commit 與歷史題庫快照？
- [TBD] 跨平板如何協調分派、避免同一人重新編號？實際 anchor／位置變體及作廢重做如何納入分析？
- [TBD] 參考測驗格式、RT 異常處置、cold-start 評估母體與正式模型交付介面為何？請以最新研究決策確認，這裡未設定門檻或最終模型。

## 17. Recommended Entry Points for ML Development

先核對 Git HEAD，再讀 [資料契約](DATA_SCHEMA.md) 與 SPEC §5–7。追一筆 response 用 `web/src/main.ts:311` → `web/src/session/local.ts:23` → `web/src/firebase/index.ts:73` → `database.rules.json:14`。理解難度與模型交付讀 `content/question_bank.json`、`models/item_params_mock_v1.json`、`web/src/adaptive/irt.ts:15`。最後對照 `models/baseline/baseline.py:73,101,145,212` 及 outputs 的欄序和評估分割。

## M1.2 後續註記

上方保留原 audit 當時的題庫與八欄 baseline。歷史 main 版本 `1f18222` 加入 knowledge／logic，當時的十欄順序和 T4 規劃相符。該階段的驗證與合成結果見 [M1.2 驗收](DEVELOPMENT_PROGRESS.md#m12-當前題庫相容性驗收)。舊版正式資料退出新版研究。

## 2026-12-04 上游 Baseline 相容性

`9e417f2` 將 `models/baseline/baseline.py` 改為免訓練的 Rule-based Predictor。它會拒絕 `knowledge`／`logic`，省略 `n_options` 時會把 Level 3 推導為 3 個選項，而 `prototype-0.4.2` 的 Level 3 為 9 個。其評估 CLI 仍可用 `--split_file` 讀取含 `test` 幼兒清單的 `child_split.json`，此介面與 T5 GroupKFold 產物各自獨立。

## M3.1 · Upstream `ee6cd1e` Audit

- v0.5.0 全部 60 題正式題換成 `v5_level` ID，練習 `practice_01` 保留單格。L1–2 重整單特徵與動物特徵，L3 使用低近似干擾的 AND，L4 增加近似干擾，L5 保留原難度概念並換 ID。140 份 Round 1 出題表的順序採 upstream，全部涵蓋五關和三題 anchor。Round 2 A 維持兩題一關，B 排除 A 保留題和已作答題，現有前端回歸覆蓋順序與隔離。
- SPEC.md 是唯一三方衝突。保留九格遊戲與前端 mock 設計，融入 T1–T6、已完成的六模型和 per-level IRT 契約。三種替代 IRT 候選及正式研究決策標為待確認。§5.3 的毀損文字依 ingestion、validation 與 artifact 原始實作修復。
- `test_acceptance_140_children` 原本由當前路徑讀取題庫，卻斷言 v0.4.2 指紋。用固定 Git 快照及測試範圍的 repo 根路徑注入重建原本 `current` provenance。工程 override 另在跨版本測試覆蓋，保留驗證及研究資格規則。
- Emulator 4.11.2 實際讀回含 `null` 的 index 0，原九格斷言失敗。整合測試忽略該表示形式的佔位值，驗證 keys 1–10、逐筆 `seq_num` 和 `n_options = 9`。本機 demo 重跑通過，RTDB Rules 與 renderer／upload adapter 皆沿用上游版本。
- Legacy predictor 維持獨立，直接執行已確認 `knowledge`／`logic` 和五關九格預設。歷史 3／6 格以明示 `n_options` 呼叫。ML 訓練的 baseline registry 與特徵表維持原本契約。
- 新版 per-level IRT 外折 3 在 full／smoke 皆觸發既有梯度拒絕。相同輸入獨立重建仍可重現，訓練未發布六模型輸出。後續 A1 已解決此 blocker，v5 外折 3 梯度範數 5.45e-7，兩種預算均完成驗收。逐折數值及影響見 [Development Progress](DEVELOPMENT_PROGRESS.md)。

正式 T4 使用自身的 m2-v1 schema、候選題資料與投影。上游整合後的 `KeyError: 'NUM_FEATURES'` 發生於回歸測試讀取舊常數，詳細修正見開發進度紀錄。

## T7 歷史與現行相容性

Sequential 評估在 model subset 下仍驗證整份 T6 run。評估重算 metadata、OOF 指紋並核對訓練檔 SHA-256，信任邊界為已知本機來源。T6 manifest 與整套產物可同時被替換，因此少了外部信任錨點時，無法認證來源。T6 fold model 的內容重播與型別驗證由 T6 訓練發布時完成。

原存 M3.1 Full／Smoke 使用 v0.5.0／v5。歷史 v0.4.2 的 T4／T5 沿用 M3.1 固定 fixture 驗收，原測試的 injected registry 產物不具 T7 資格。另以當時的 v4 full 和正式 registry 在新暫存路徑重建歷史工程模型。其 T6 run 指紋與 M3.1 六模型重建相同，T7 歷史評估成功。現行資料搭配歷史訓練 run 校驗失敗。 [實測紀錄](DEVELOPMENT_PROGRESS.md)
