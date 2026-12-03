# Round 1 ML Pipeline 實作計畫

2026-12-02，Phase 2 計畫已確認。目標是 **Pipeline Ready**。收案期間以測試版 fixture 驗資料契約，再以多位虛構幼兒驗證完整實驗。收案完成後可使用新的本機 JSON 和來源設定重跑。研究範圍見 [RESEARCH_DECISIONS.md](RESEARCH_DECISIONS.md)，各階段實作與驗收進度見 [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md)。

## 快照與 fixture 驗證

Audit 與初始規劃的 branch／HEAD 為 `model-opt`／`8661ce295e36437765b28b3040d1a2065eeed6a6`。Milestone 1 核對時，實測版 fixture 已位於 `data/synthetic/round1_test_session.json`。CLI 以明確檔案路徑讀取。

|對照來源|本次直接核對的結果及測試意義|
|---|---|
|DATA_SCHEMA §3–4、§19；web/src/types/index.ts、main.ts、firebase/index.ts|新版符合 CompletedSession。round=1、condition=R1、app_version=0.1.0，order_in_round2/model_version 為 null，無條件 B 的五個 IRT 欄位。responses 為字串鍵 1–10，與 seq_num 逐一相符。main 在測試結果畫面序列化完成的 payload；正式 upload 才在外層路徑提供 session_id，並寫入 serverTimestamp。匯出時 null 可能省略。§19 只列舊檔是 audit 時點差異。|
|content/question_bank.json、web/src/setup/question-plans.json|prototype-0.3.3；十題 ID 與 140 份中的 round1[0] 完全一致，L1–5 各 3/2/2/2/1 題。十筆 level/type/n、0-based index 對應的 option_id、依 correct_option_id 重算的布林標籤都相符。2 題答對，重播均為 0，可作 regression oracle；RT 為秒。其他 plan 或重播行為需另測。|
|data/synthetic/completed_session.json、web/tests/firebase.integration.ts|舊檔也有 10 筆，版本 prototype-0.1.0，含 level6_01；integration test 改套現行 plan 再上傳。保留原檔；沒有對應版題庫時只能測 parsing 及版本隔離。|
|正式 RTDB export|本機 root 與一基 responses array 已完成[首批驗收](DEVELOPMENT_PROGRESS.md#m11-最終驗收)。後續交付依相同流程重新驗證。|

## 架構與相依

```mermaid
flowchart TD
 subgraph S[Data Sources]
 F[測試版 fixture]
 R[本機正式 export]
 B[版本化 bank 與 plans]
 end
 subgraph D[Data Infrastructure]
 T2[T2 產生 synthetic JSON]
 T1[T1 攤平]
 T3[T3 驗證與清理]
 end
 subgraph P[Training Preparation]
 T4[T4 答前特徵]
 T5[T5 幼兒分組 folds]
 end
 subgraph M[Model Training]
 C[T6.2–6.5 XGB 兩版、Logistic、Forest]
 I[T6.1、6.6 分關平均、IRT]
 end
 subgraph E[Model Evaluation]
 T7[T7 OOF 比較與 cold-start]
 end
 subgraph H[Model Delivery]
 T8[T8 指定配置重訓與匯出]
 T9[T9 本機推論]
 end
 subgraph Z[Pipeline Integration]
 T10[T10 統一 CLI 與端到端驗收]
 end
 B --> T2
 F --> T2
 F --> T1
 R --> T1
 T2 --> T1 --> T3
 B --> T3
 T3 --> T4 & T5 & I
 T5 --> I & C
 T4 --> C
 I & C --> T7
 I & C & T7 --> T8
 T4 & T8 --> T9
 T1 & T2 & T3 & T4 & T5 & C & I & T7 & T8 & T9 --> T10
```

### 資料流與研究決策點

```mermaid
flowchart LR
 J[本機 JSON + 來源 manifest] --> Raw[raw rows + session 清單]
 Raw --> V{結構與題庫驗證}
 V --> Q[隔離列、warnings、品質報告]
 V --> Clean[完整且可分析的 R1 場次]
 Clean --> X[答前特徵與共用 fold map]
 X --> Fit[fold 內 fit]
 Fit --> Pred[各模型 keyed OOF 與 prefix 預測]
 Pred --> Rep[指標、圖、配對比較]
 Rep --> Choice[團隊明確指定模型與配置]
 Clean --> Full[全量重訓]
 Choice --> Full --> Bundle[模型、前處理、schema、manifest]
 Bundle --> Local[本機 candidate 機率推論]
```

### 建議檔案與依賴

以單一 Python package 和 argparse CLI 串接純函式。T1 建立最小 packaging，各任務才加入需要的模組與測試。以下均為規劃路徑。

```text
ml/
  pyproject.toml                  # 安裝、CLI entry point、pytest
  configs/{smoke,formal}.json     # seed、模型與 feature/evaluation 設定
  src/adaptive_ml/
    cli.py
    data/{ingest,synthetic,validate,split}.py
    features/build.py
    models/{train,mean,xgb,logistic,forest,irt}.py
    cat/eap.py
    evaluation/{metrics,cold_start,report}.py
    delivery/{export,inference}.py
  tests/                          # 每個 T 各自提交對應案例
  README.md
data/synthetic/                   # 僅虛構輸入及範例
data/raw/                         # 團隊交付的本機正式 JSON，git ignored
data/processed/{fixture,synthetic,real}/<run_id>/
  raw/ clean/ features/ folds/ models/ evaluation/ export/
```

提案使用 Python 3.11+、stdlib JSON/hashlib/pathlib/argparse、numpy、pandas、scipy（最佳化與 logsumexp）、scikit-learn、xgboost、matplotlib、joblib、pytest（開發）。首次可重現環境保存實測套件版本與 Python 版本。使用 CSV + JSON 型別描述／明確讀回 dtype，保留字串鍵、nullable 欄位及秒精度；替代方案 Parquet 自帶型別，先避免額外引擎。圖片 PNG，報告 Markdown/CSV/JSON。實驗 run 目錄均在現有 ignored 根之下；正式逐筆輸出及 fold 對照不得寫到版控的 baseline/outputs 或文件中。

## Milestone 1 · Data Infrastructure

Milestone 1 的階段產物採 JSONL ＋ JSON。原案規劃 CSV 加 JSON dtype 描述。改用 JSONL 可直接保存布林、null、字串鍵、巢狀原值、欄位 presence 與路徑，避免來回轉型。變動限於離線 CLI 產物及後續 T4/T5 讀取介面，欄位語意沿用資料契約。實際命令和檔名見 [ML README](../../ml/README.md)。

M1.2 CLI 使用當前題庫及 plans，T1 保留所有版本，T3 以 m1-v2 隔離其他版本。歷史回歸用 Git 固定快照，Python API 保留多版本 registry。

### T1　Local JSON ingestion

- **相依與輸入**：DATA_SCHEMA、實測 fixture。介面 `ingest(path, source_kind, input_format, session_id=None)`。來源分 fixture/synthetic/real；格式分 single、root（sessions + optional children）、sessions map。synthetic 採相同三種 envelope。先辨識明確結構；歧義或空節點要求指定格式，保留空 session 診斷。
- **處理與輸出**：`data/ingest.py` 逐 session 留原鍵與 JSON path，展開 object 的字串 response_key 或 array 的原 index。seq_num 取 payload；不以列序代填。辨識 1-based array 的首位 null 與緊密 0-based array；中間 null 另記異常。object 順序無語意；保留原定位供 T3 驗證。解析時偵測 JSON 重名鍵，避免解碼器靜默覆寫。
- **Raw contract**：session 清單逐場保存來源類型、檔案摘要 SHA-256、原路徑、外層鍵、session_id 與 id_origin、session metadata、response 容器形狀／筆數。raw rows 複製 session 欄及每個原始 response 欄（見 DATA_SCHEMA §3–4），附 response_key、欄位 presence、原始型別或 JSON 值片段。未知欄列入 summary。空場、解析錯誤及不可攤平節點亦有來源定位。輸出 raw、session index、ingestion summary（讀取／失敗／略過計數）。原 JSON 唯讀。
- **鍵**：正式資料保留外層 session_id，single real 需可信交付對照鍵；缺鍵或內外鍵衝突隔離。僅明示 fixture 的無鍵 single 用 `fixture-<sha256>`，對排序鍵、固定分隔符與 UTF-8 的 canonical payload 計算，不依路徑、時間或 child_id。synthetic 由 T2 提供模擬外鍵。分析主鍵 (session_id, seq_num) 在 T3 確認。
- **測試／驗收**：新版讀出 1 場、10 列、數值與 bool 型別正確；移動／重排 object 鍵仍得相同 fixture ID；正式 single 缺鍵不補。將相同 payload 包成 root、subtree 和兩種 array，指定同一測試鍵時核心欄逐列相等，provenance 仍不同。覆蓋空場、無法解析、重名鍵、洞、混合格式；核對輸入雜湊不變。

### T2　Synthetic generator

- **相依與輸入**：題庫、Round 1 plans、schema 與新版 fixture；可與 T1 分開開發。`generate(bank, plans, n_children, seed, anomalies)`，寫入 `data/synthetic` 下獨立測試目錄。檔案 `data/synthetic.py`。
- **演算法**：先驗 bank_version 與 plan 吻合，依 seed 排列 plan 並依序分配（超過 140 時另記 cycle）；每位虛構幼兒一個合法匿名格式的唯一鍵與一個模擬場鍵、月齡與能力，每場依指定 plan 做十題。以能力和 level 產生 Bernoulli 結果，由固定選項順序抽合法正／誤選項再回算標籤。用不同速度、正值 RT、非負重播數及可重現的模擬時鐘建立一致的時間順序，重播時間計入 RT。練習不入資料。
- **輸出**：RTDB 形狀的 JSON、生成設定與 manifest（source_kind=synthetic、seed、n、bank/plan hashes、plan index、生成器版本）、各自獨立的異常 fixture 與預期 issue code。真實／虛構來源由明確設定及 manifest 綁定；不可用 ID 字形猜測。
- **測試／驗收**：10/30/140 人各產生 10n 列，關卡 1–5、題序、metadata、index/ID、型別一致；同設定相同 hash，換 seed 可產生不同作答。正常檔全部通過 T1/T3；定向注入缺題、衝突鍵、索引越界、錯版本、極端 RT、單類／重播，逐案驗證。無單獨的 synthetic 訓練入口。

### T3　Validation 與 cleaning

- **相依與介面**：T1 raw rows、session index、以版本索引的 bank 與對應 plans。`validate(raw, banks, policy)` 於 `data/validate.py` 產生 cleaned、rejects、warnings、structural missing 計數與 quality report。cleaned 每列一筆可用正式題，保留原鍵、來源、typed session/response、驗證後的 bank metadata 及 policy version。實驗另標 round／condition eligibility。原始值及更正／排除原因可由 provenance 追溯。

|類型|規則與處置（建議）|
|---|---|
|Valid|檢查 child 格式、整數月齡及 Rules 範圍 24–96、round-condition 配對、R2 order、版本、timestamps、嚴格布林／數字、replays 非負整數、RT 有限非負秒。驗證 1..10 各一次與 object 鍵／array offset；按 seq 排序而非字典序。依 (bank_version, question_id) 核對 level/type/n、index 範圍、options[index].option_id 和標籤。排除 practice；R1 實驗只納 round=1/R1。|
|Structural missing|R1 的 order、model_version、B-only fields 為 null 或 absent 都合理；single fixture 無 uploaded_at。保留缺值原因，絕不補 0。正式 RTDB 的 uploaded_at 應為 server epoch ms，缺少須列品質疑義；不可由 ended_at 推算。|
|Rejected／隔離|非法型別（含字串 false）、不可能的選項／標籤、未知版本、重複或缺 seq、序號／鍵相衝、負 RT。遺漏作答不補錯。整場歷史不可確信時，整場移出**所有**模型的共同分析母體，區分出錯列和連帶隔離列，保留原序。缺版本快照待補件後可重驗。完全相同來源鍵與內容可依指紋去重並記錄別名；同鍵不同內容兩邊均隔離。|
|Warning／覆核|極端 RT、整場全錯、plan 不完全相符（程式可替換 seen 題）、時間逆序／裝置時鐘、UI 月齡範圍外、缺 children 節點、同 child 多場 R1 或月齡衝突，各自記原因。單純慢或低正確率保留；涉及身份、時間順序或版本歧義先標 pending，覆核前不進共同母體。無 children 節點時標記外鍵檢查不可用。不同 ID 是否同人 UNKNOWN。|

- **報告與驗收**：每項 issue 附來源、session/response 原定位、rule code、severity、處置與政策版號，另報讀入／有效／連帶隔離的場、人、題數及依版本、關卡、題序的缺值率、類別與曝光分布；分母可對帳。RT 從首次音檔 ended 到點選，包含後續重播。測新版 10 筆通過、舊版缺 bank 隔離、RTDB 省略 null、錯序／缺第 4 題仍保留原第 5 題定位、重複來源、錯標籤、相同 ID 跨版本及長 RT。比較各 envelope 清理後的核心列。無 blanket dropna 或以現版硬套舊 bank。

## Milestone 2 · Training Preparation

正式模式從當前研究版本篩選 `eligible_formal_round1`。T4 從 T3 產物取得單一 bank version、bank fingerprint、policy version、source kind、eligibility 與已驗證 metadata，避免重新讀取可能已更新的題庫。多版本或過期產物須拒收，正式版本綁定與過期防護留待 T4/T10。T5 以 child_id 做五個 outer folds，六模型共用 assignments，同一幼兒不跨 folds，前處理在 fold 內 fit。新版研究仍需確保重複受測者身分一致。

歷史 M1.1 的 35 場只有 3 個 child groups 貢獻共 4 筆錯答，5-fold GroupKFold 必有至少兩個 test folds 沒有錯答。每 fold 記錄 train/test 的類別與群組數；單類 train 依 T6 的 fit_failed 規則，單類 test 的 ROC-AUC 記未定義並揭露可算 fold 數。解讀 Brier、log loss、calibration 與分關 IRT 時保留分母及不確定性。T8 model bundle 保存 bank version、fingerprint 與 feature schema，T9/T10 在候選題推論與重現時核對。版本來源見[版本保存規範](VERSION_MANAGEMENT.md)。

### T4　答前特徵

- **相依／檔案**：T3 完整場次與品質報告。規劃 CLI 為 `adaptive-ml features --input data/processed/real/new_run/clean --source-kind real --out data/processed/real/new_run/features`，一般流程不要求 `--bank-version`，本次尚未實作。於 `features/build.py` 定義 `build_one(profile, prior_responses, candidate)`；離線按 session/seq 逐題先產生向量再 append 真值。T9 呼叫同一函式。candidate 明帶預計呈題的 seq_num，cold-start 凍結 prefix 時亦維持真實題序。
- **Feature contract**：兩張 keyed 表或同一張表的兩種欄位視圖；schema 記順序、dtype、單位、缺值語意與版本。鍵、group、target `is_correct` 只作 join／訓練標籤。m2-v1 的十個 static 欄依序為 age_month、question_difficulty、n_options、seq_num、type_color、type_shape、type_size、type_hybrid、type_knowledge、type_logic。順序與 baseline.py 相符。按下列順序接五個歷史欄。Static XGBoost 使用 10 欄，Optimized XGBoost、Logistic Regression、Random Forest 使用 15 欄。Per-level Mean／IRT 沿用原契約。舊八欄 artifact 禁止直接用於新版正式訓練。
- **核心歷史提案**：history_count = 已觀察題數；historical_accuracy = 前綴答對數/count；recent_accuracy = 最後至多 3 題的平均；historical_mean_response_time = 前綴 RT 秒平均；historical_mean_audio_replays = 前綴每題平均重播次數。第一題 count=0，其餘為 NA。Sequential 與 Frozen-prefix 共用離線／線上 builder。Cold-start k=0、3、5 使用 Q6–Q10 為共同候選。保留 count 辨識冷啟動；避免在只有十題的小樣本同時加入正／誤數、previous_correct、RT 變異或按題型稀疏切割。替代特徵須另立實驗設定。
- **測試／驗收**：fixture 第 1 題無歷史、第 4 題 count=3、accuracy=2/3。改當題／未來的對錯、選項、RT 或重播不改當題向量；改上一題只影響合理後綴。交錯輸入的不同場次（含同幼兒）仍各自重置。batch 與逐題 inference 相等。禁止 device、ID、全場統計、after θ、當題結果等欄進入 X。所有需 fit 的前處理延至 T6。

Per-level IRT 維持 p=c+(1-c)×sigmoid(theta-b_level)，c=1/n_options 依實際選項數計算，新 L3 為 9。target_rule、legs、wings 與動物屬性不增特徵。L4/L5 全為 logic，後續評估需注意與難度的相關性。

### T5　共享 GroupKFold

- **相依／檔案**：T3 eligible R1；`data/split.py` 提供 `make_folds(clean, config)`。固定排序與可重現的 GroupKFold（5 folds，以 child_id 分組）；記錄 seed、排序、實際 splitter 參數與套件版本。依資料指紋及政策版本保存 child→fold、(session_id,seq_num)→fold 對照，六模型讀同一份。
- **輸出**：fold assignments、split summary、各 fold 的人／場／列數、class、level、月齡分布；來源或資料 hash 改變即拒用舊 map。Synthetic 與 real 各自執行。
- **測試／驗收**：每列恰好 outer held-out 一次、同幼兒多場不跨 fold、換列序仍重現；正式不足 5 人停止並報告。smoke 才允許顯式降為 min(5,人數)，少於 2 人僅驗資料。單類 test 註記未定義指標，train 缺類或關卡依 T6 診斷，不重抽到「好看」為止。

## Milestone 3 · Model Implementation

### T6　同一批 held-out 幼兒的六種機率預測

`models/train.py` 讀 T5、T3 與 T4（Mean/IRT 僅需 T3/T5），依 model_name/config 呼叫各模組的 fit 與機率推論。每 fold 保存 estimator、前處理、train/inner validation 分組指紋、設定、seed、版本、診斷、逐題 OOF。每個 held-out 場次從空歷史開始，先預測當題，再揭示觀察值。不同模型共用資料母體與 score keys。模型收到 outer train 以外的資料只能做 transform/predict。

建議先固定超參數，降低約 140 個獨立幼兒單位上的選擇變異。若需 early stopping／調參，只在 outer train 內依 child_id 做相同 inner 分割；imputer/scaler 等僅以 inner train fit。確定參數／迭代數後用全 outer train 重訓。不可以 outer test 選 threshold、超參數、停止輪次或校準器。各模型的 OOF 成績用於團隊比較；選中模型的 OOF 成績仍受選模影響。

|任務與檔案（models/）|訓練、推論及配置提案|單測與驗收|
|---|---|---|
|T6.1 mean.py|各關 train 正確數 s、筆數 n；內點用實際 s/n。極端 0/1 採預先固定的 (s+0.5)/(n+1)；缺關用 train 全域平滑率。記錄每關數量與 fallback。|手算含缺關／全對／全錯；換 test 標籤預測不變。|
|T6.2 xgb.py，static|沿用 binary:logistic、hist、depth=3、eta=.05、min_child_weight=5、row/column subsample=.8、lambda=2、單執行緒、傳入 seed。至多 500 trees，inner child validation logloss patience=30，兩 XGB 共用 inner IDs；inner 資料不足可預設固定 100 棵，雙方同政策。|與 baseline.build_features 固定欄序核對；類別缺席仍同寬。套件缺失明確失敗。記錄最佳輪數及全 outer train 重訓輪數。|
|T6.3 同 xgb.py，history|只切換 feature configuration，加入 T4 五個 prefix 欄；XGB 原生處理 NA。與 static 使用同 seed、停止規則、預算及 folds，分別記實際樹數。|共用 factory、inner/outer map、OOF 鍵與 target 全等；prefix mutation 測試通過。需要嚴格固定容量時另報兩者同輪數的敏感度分析。|
|T6.4 logistic.py|建議 static + 核心歷史；固定類別 one-hot、數值 train median 補值（整欄缺值用固定 0）、標準化、L2 Logistic（C=1、max_iter=1000）。count 指示空 prefix。|檢查 encoder/scaler/imputer 的 fit 範圍、空歷史、正類索引與收斂狀態。|
|T6.5 forest.py|建議與 Logistic 相同資訊，固定 one-hot 與 train-only 補值；300 棵、max_depth=4、min_samples_leaf=10、max_features=sqrt、seed 固定。限制小葉節點，避免逐題記憶幼兒。|驗參數及獨立 fold estimator，類別／欄位順序、種子重現、held-out 機率合法。|
|T6.6 irt.py、cat/eap.py|依下節估五個 b，每場單獨用 EAP 更新；以 P(θ_EAP,b,n) 預測，與 TS 同式。|參數輸出五鍵、prior 與 prefix 測例、已知模擬方向及不收斂診斷；Python／TS parity。|

一般分類模型 outer train 單類時標為 fit_failed 並保留應預測鍵與原因；正式完整六模型比較停止，避免只在成功列上計分。若 inner validation 無法合理早停，記錄預定固定樹數方案。正常 synthetic smoke 須六模型皆成功，所有 OOF 機率有限且在 [0,1]；故障測例單獨驗錯。修改 held-out outcomes 不得改變已 fit 參數；它僅能影響該場後續答前預測。

#### Per-level IRT 校準

鑑別度固定 1，c=1/n，p=c+(1−c) sigmoid(θ−b_level)。固定族群 θ prior 為 N(0,1) 定位並定尺度，不同選項數直接取版本題庫。建議使用帶弱常態懲罰的 marginal maximum likelihood。對每位 train 幼兒，把其正式作答的 Bernoulli log likelihood 在同一 θ 上相加，再以常態 prior 積分；不同幼兒的 log 邊際似然相加。每人僅十題，積分消去個人參數，只最佳化五個共享難度，避免逐人聯合估計的不穩定。

以 −8..8、0.1 間隔的常態權重格點，logsumexp 做積分；對五個 b 使用獨立 N(0,3²) 弱懲罰，從零開始用 L-BFGS-B 最小化負 log marginal likelihood 加懲罰。不強制關卡單調。保存 objective、梯度、收斂與各關兩類數量。用 penalized Hessian 逆矩陣對角線平方根報局部近似 SD；矩陣不正定／病態時報 NA，必要時以幼兒為單位 bootstrap 重估。此 SD 與 θ 的 posterior SD 分欄報告。替代方案為無懲罰 MML 或完整 Bayesian posterior；前者極端比例易發散，後者增加計算及診斷負擔。

缺整關表示該 b 無資料支持，正式 fold 停止並報原因，不以 mock／test 補參數；僅一類或稀少觀察時保留弱懲罰、標示 prior 敏感性，覆核收斂與不確定性再准正式交付。每關合併題目掩蓋題內差異，固定題序混入位置效應，小樣本下估計可能受 prior 影響。每一 outer fold 重新校準；完整 R1 的 b 僅於正式選定後匯出。

EAP 在相同 161 點以 log prior 加 prefix log likelihood 正規化，回 posterior mean 和 SD；空歷史回 (0,1)。測試直接以同一組 b、n 和空／混合／全對／全錯 prefix 呼叫 `web/src/adaptive/irt.ts` 與 Python（可由 ML tests 啟動 Node），比較 θ 與 SE 絕對誤差 <1e−6，另比對 plug-in p。既有 web/tests/irt-reference.py 作第二參考。此處僅交付機率與能力推論。

## Milestone 4 · Evaluation & Delivery

### T7　評估與配對比較

- **輸入／介面／檔案**：T6 OOF、fold 模型與 T3/T4 歷史（重算 prefix 情境）、T5 map。於 `evaluation/{metrics,cold_start,report}.py` 實作 `evaluate(predictions, truth, folds, config)`。長表必含 child_id、session_id、seq_num、question_id、question_difficulty、fold_id、model_name、y_true、p_predicted，附 run/source、scenario、k。每模型每情境對照預期鍵集合，檢查唯一性、fold、真值與有限機率；有缺列或衝突先報差異，停止比較。
- **指標**：一般逐題（持續更新）OOF 為主。輸出 pooled、per-fold、per-level 的 ROC-AUC、Log Loss、Brier、ECE、calibration intercept/slope 及 accuracy（threshold .5）。Log Loss 與 logit 計算採固定 epsilon=1e−6，保留原始 p 作其他指標。校準擬合 logit(E[y])=α+β logit(p)，理想值 0/1；單類無 AUC、常數預測／完全分離／不收斂無可識別斜率時用 NA 與原因。此回歸僅作診斷。
- **校準圖**：全體至多 10 個等頻 bins，每關至多 5 個；同 p 不拆，重複邊界合併，常數機率採一箱。展示各箱 n、平均 p、實際比例、95% 區間、對角線與機率直方圖；ECE 為箱內絕對差依 n 加權。同時輸出逐模型圖與比較圖。
- **不確定性**：列有效 fold 數、fold 平均 ± SD。建議固定 seed、按 child 整群有放回抽樣 1000 次，同次抽樣對所有模型共用，報 pooled metrics 與 Optimized 減 Static 的 paired Δ、percentile 95% CI，以及無法計算的次數。每次保留被重抽孩子的全部列及重數，圖的區間可固定原箱邊界按相同群集重抽。此區間條件於既有 OOF fits，未包含完整重訓／選模不確定性。
- **Cold-start 提案**：held-out 每場分別凍結前 k=0/3/5 筆，剩餘題不再更新。主比較皆預測原序 **6–10** 的相同五題，保留同一候選題／題序，只改所有模型可見的 prefix。另可報各 k 的完整後綴 k+1..10，分母不同，僅描述。列每個 k 的人／題／level、按 level/seq 分層，靜態模型各 k 應完全相同。此分析衡量既有固定題序後五題的資訊效益，不能外推至所有關卡。一般 OOF 仍逐題更新。
- **輸出與驗收**：OOF、metrics、calibration plots/tables、配對比較與 cold-start 報告。以手算資料驗 Brier/ECE、極端 p 與單類 fold；打亂列序結果不變，漏鍵／重鍵／錯 fold 被擋。驗三個 k 的共同鍵、凍結後修改第 6 題結果不影響第 7 題。Round 2 A 待凍結後外部預測驗證，B 另報選題造成的分布差異，此階段只驗證 Round 1 pipeline。

### T8　指定模型重訓與匯出

- **相依／檔案**：T6 訓練器、T7 比較結果、完整符合 T3 政策的 Round 1 dataset、團隊明確選定的 model/config；`delivery/export.py`。介面 `refit_export(dataset, selection, run_manifest)`。重新 fit 全量前處理及 estimator；XGB 正式樹數依預先約定規則（如各 inner 最佳輪數中位數），寫入選定 config。比較流程到報告即止，收到 selection 才能產正式 artifact。
- **Bundle**：model_version、bank_version、feature schema／順序／缺值規則、fitted preprocessing、模型、推論範例、train manifest。記錄來源類型、輸入與配置 hash、程式 commit 與 dirty 狀態、依賴版本、seed、fold 檔指紋、政策版本、人場題數及收案完成／選模紀錄。Mean 用 JSON，XGB 用 native JSON + 前處理，Logistic／RF 用同版本 sklearn pipeline 的 joblib（限可信本機 artifact）；IRT 用 `item_params_vX.json`，鍵為 model_version、bank_version、difficulty_by_level（字串 "1".."5" → finite float），診斷／SD 另檔。
- **驗收**：逐一測六類匯出／載入，用空與非空歷史 golden cases 比對存檔前後 p（建議絕對誤差 ≤1e−6）。檢查 IRT schema 與現有 mock JSON 相容。synthetic 只寫 synthetic run 目錄，manifest 與版號標示 smoke；正式模式拒 synthetic/fixture、漏 selection、不完整或來源混合。使用新 run 目錄與完成標記，失敗的半成品不供載入。

### T9　本機 inference

- **相依與輸入**：T4、T8 bundle。`delivery/inference.py` 的 `load_model(path, expected_model_version, bank)` 回傳具 `predict_probability(child_profile, response_history, candidate_question) -> float` 的 predictor。profile 含月齡，history 含同場先前有序的作答，candidate 含版本、題號、原 seq 與可由 bank 驗證的 metadata。
- **處理與輸出**：只用已儲存的前處理與相同 build_one；IRT 可另回 θ/SE。核對 version、bundle 完整性、歷史早於 candidate、同場且屬同版，拒絕未見版本、非法選項或未知題。每次呼叫只回指定題的有限答對機率。交付本機 Python 使用說明與可重現的合成空／三題 prefix 範例，不需服務或前端。
- **驗收**：凍結 bundle 對相同輸入重複得同值，與 T6 batch 預測對齊；錯模型／題庫版本、混場與未來紀錄產生可定位錯誤。測試逐題更新與 T7 固定 prefix（candidate seq 可大於 history_count+1）。

## Milestone 5 · Pipeline Integration

### T10　CLI、重現性及測試

依賴 T1–T9。`cli.py` 僅編排相同模組，`ml/README.md` 記錄安裝、來源宣告、CLI、輸出、錯誤處理、選模交付與重跑範例。提案指令以下由 repo root 執行，套件已依 ml/pyproject.toml 安裝；路徑為後續實作的介面約定。

```sh
adaptive-ml run fixture --input data/synthetic/round1_test_session.json
adaptive-ml run smoke --children 30 --seed 42 --config ml/configs/smoke.json
adaptive-ml run formal --input data/raw/round1.json --format root --config ml/configs/formal.json
adaptive-ml export --run data/processed/real/r1 --selection data/raw/approved-model.json
```

fixture 執行 T1/T3/T4；smoke 先生成 JSON，再用共同 stages 執行六模型 OOF、報告、測試重訓／匯出及推論；formal 僅對本機授權 real export 執行至比較報告。final export 讀 selection 的模型、配置、研究版號與 run hash。可指定 run_id（例 r1）；已有完成的 run 不覆寫。各階段亦可用 `generate / ingest / validate / features / split / train / evaluate / export / predict` 子命令，首階段讀明確輸入，其餘讀前段 run manifest。metadata 保存 resolved config，出錯回非零碼及具體 reason，重跑須驗證上游 hash。

**測試／驗收**：各 T 自帶 unit/regression tests；integration 測四種來源／envelope 經相同清理及 synthetic→OOF→reload；端到端執行四種 CLI 模式（正式路徑以暫存的 RTDB 結構測例驗 orchestrator 與 release guard，實收驗收另列 UNVERIFIED）。相同 seed/config/input 重跑比對 folds、特徵、預測容差與報告計數，將 run ID／執行時間等非決定性 metadata 排除。測單階段重跑、缺套件、錯 bank、舊 manifest、寫入失敗與來源混用。通過 pytest 與 Python/TS parity 才記實作完成。

## 實作次序與 milestone 驗收門檻

|順序|前置與交付門檻|
|---|---|
|M1 · T1 → T2 → T3|以實測 fixture 起步，T2 可獨立開發。10 筆 oracle、root/subtree/array 結構測例及多幼兒生成資料通過；跨格式得到相同 cleaned 核心列，異常有可對帳品質報告。|
|M2 · T4、T5|M1 完成後可各自開發。通過答前、冷啟動、混場與 offline/online 特徵測試，所有模型共用 group-disjoint folds。|
|M3 · T6.1 → T6.2/3 → T6.4/5 → T6.6|Mean/IRT 可由 T3/T5 起步。六模型在正常 synthetic data 上對同鍵各預測一次；fit 範圍、EAP parity、校準、例外單測均通過。|
|M4 · T7 → T8 → T9|六模型對齊，比較報表、校準圖與 k 報告可重建；各類 bundle 可重載，由共同 predictor 得到一致機率。|
|M5 · T10|整合 M1–4；單指令 smoke 與分段執行均通過，含單元／整合／E2E 測試與 README；將本機 real JSON 代入同一路徑。首份實收資料仍須獨立核對。|

## 程式沿用與實作前待確認事項

直接讀現有 bank、plans、mock JSON 格式與 fixture；沿用 baseline 的固定 one-hot 定義、XGB 有效設定與 sklearn 指標公式，將它們抽入能接收配置與 fold 的模組。以現有 TS probability/EAP 作 parity oracle。保留 baseline.py、舊產物、舊 fixture 和 web tests 作歷史對照。新版新增 local reader、validator、generator、共享 split、prefix builder、六模型 adapters、評估、匯出與 CLI。取代舊 CSV 布林強轉、推測 n_options、舊 30×30 generator、單次 split、缺套件替代模型、以列序比對、等寬單次評估等做法。

本批 export 結構與研究範圍已完成驗收；跨裝置重複與後續個案覆核仍需研究團隊確認。建議先採共同完整場次以確保公平比較，但應報告排除偏差；敏感度分析可另行規劃。正式指標優先序、稀少關卡判讀、Logistic/RF 特徵集與 cold-start 母體待團隊確認。跨語言載入非 IRT 模型的環境 UNKNOWN，本階段交付可重現本機推論與 schema 給整合組員。每一 milestone 完成時依 [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md) 更新測試與剩餘風險。
