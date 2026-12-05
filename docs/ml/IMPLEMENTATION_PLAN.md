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
 T3 --> T4 & I
 T4 --> T5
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

正式模式從當前研究版本篩選 `eligible_formal_round1`。T4 從 T3 產物取得單一 bank version、bank fingerprint、policy version、source kind、eligibility 與已驗證 metadata。正式流程比對當前題庫與出題表的版本和指紋，逐題值仍來自 T3；整體 run 綁定由 T10 負責。T5 以 child_id 做五個 outer folds，六模型共用 assignments，同一幼兒不跨 folds，前處理在 fold 內 fit。新版研究仍需確保重複受測者身分一致。

歷史 M1.1 的 35 場只有 3 個 child groups 貢獻共 4 筆錯答，5-fold GroupKFold 必有至少兩個 test folds 沒有錯答。每 fold 記錄 train/test 的類別與群組數；單類 train 依 T6 的 fit_failed 規則，單類 test 的 ROC-AUC 記未定義並揭露可算 fold 數。解讀 Brier、log loss、calibration 與分關 IRT 時保留分母及不確定性。T8 model bundle 保存 bank version、fingerprint 與 feature schema，T9/T10 在候選題推論與重現時核對。版本來源見[版本保存規範](VERSION_MANAGEMENT.md)。

### T4　答前特徵

- **入口與相依。** `adaptive-ml features --input CLEAN_DIR --source-kind KIND --out NEW_DIR` 讀取 T3 三份必要產物，輸出逐列 features、schema 及 report。來源、canonical 場次、標籤計數與 metadata identity 均對帳。
- **共用計算。** `build_one(profile, prior_responses, candidate, *, mode="sequential")` 驗證同場情境與有序前綴。離線先計算特徵，再追加當題真值。T9 可呼叫同一介面。`frozen_prefix` 可讓 k=0、3、5 共用 Q6–Q10 候選並保留真實題序。
- **欄位契約。** 同一份 `m2-v1` 資料以 `static`（10 欄）或 `optimized`（15 欄）投影。`schema.py` 定義欄位與 groups，`build.py` 為每個 group 提供計算。未來擴充需為新契約升版並保留既有模型的欄位順序。公式、單位、缺值與產物契約見 [Data Schema](DATA_SCHEMA.md#t4-m2-v1-答前特徵)。
- **驗收。** 已通過固定 fixture、140 人合成管線、離線與逐題一致性、當題與未來結果變更、同幼兒不同場次隔離、凍結前綴與過期版本拒收測試。需 fit 的補值與縮放由 T6 在 training folds 內進行。驗收數字見 [Development Progress](DEVELOPMENT_PROGRESS.md)。

Per-level IRT 維持 p=c+(1-c)×sigmoid(theta-b_level)，c=1/n_options 依實際選項數計算，新 L3 為 9。target_rule、legs、wings 與動物屬性不增特徵。L4/L5 全為 logic，後續評估需注意與難度的相關性。

### T5　共享 GroupKFold

- 讀取並核對 T4 三份產物。`data/split.py` 依幼兒、場次和數字題序排序，以 scikit-learn 1.8.0 的 GroupKFold 分組。正式五折，`shuffle=False`、`random_state=None`，smoke 支援 2–5 折並記錄縮減原因。
- `adaptive-ml split` 發布 `child_folds.jsonl`、`response_folds.jsonl`、`split_report.json`。六個模型共用 `load_splits`，以 T4 語意指紋綁定逐筆 assignment 和各折診斷。詳細欄位見 [Data Schema](DATA_SCHEMA.md#t5-共用-outer-folds)。
- 驗收涵蓋每列恰好 held out 一次、同幼兒多場互斥、完整 train/test partition、換行與列序下的重現性、過期正式 metadata 拒收及單類／缺關診斷。T6 的模型訓練、inner 分割與前處理仍待後續。實測結果見 [Development Progress](DEVELOPMENT_PROGRESS.md)。

## Milestone 3 · Model Implementation

### T6　同一批 held-out 幼兒的六種機率預測

M3 與 T6 均為 Completed，T7–T10 為 Pending。

| Checkpoint | 範圍 | 狀態 |
|---|---|---|
| A | 共用設定與資格政策、T4/T5 載入、輸入轉換、registry、runner、OOF、產物與 CLI | Completed |
| B | Per-level Mean、Logistic Regression、Random Forest，含各折前處理與重載驗證 | Completed |
| C | Static／Optimized XGBoost，含共用的 inner 策略與原生模型格式 | Completed |
| D | Per-level IRT，含校準、EAP、場內序列推論及 parity | Completed |

`models/train.py` 透過 `load_splits` 一次核對和讀取 T4/T5，逐折為每個模型建立新狀態。Fit 取得該折訓練資料。Mean 透過 registry 投影至難度，LR／RF 沿用 `project_matrix` 的 15 欄。IRT 由 registry 投影完整資料列的候選題與場次欄位，再透過同場重播產生逐題預測。單題推論只取得候選題與答前歷史，重播在當題預測完成後才讀取標籤。模型以各自的 codec 儲存與重載。完整產物與測試見 [T6 資料契約](DATA_SCHEMA.md#t6-訓練產物)及 [Synthetic Data Pipeline](../../ml/README.md#34-synthetic-data-pipeline)。

建議先固定超參數，降低約 140 個獨立幼兒單位上的選擇變異。若需 early stopping／調參，只在 outer train 內依 child_id 做相同 inner 分割；imputer/scaler 等僅以 inner train fit。確定參數／迭代數後用全 outer train 重訓。不可以 outer test 選 threshold、超參數、停止輪次或校準器。各模型的 OOF 成績用於團隊比較；選中模型的 OOF 成績仍受選模影響。

|任務與檔案（models/）|訓練、推論及配置|單測與驗收|
|---|---|---|
|T6.1 mean.py|各關 train 正確數 s、筆數 n；內點用實際 s/n。極端 0/1 採預先固定的 (s+0.5)/(n+1)；缺關用 train 全域平滑率。記錄每關數量與 fallback。|手算含缺關／全對／全錯；換 test 標籤預測不變。|
|T6.2 xgboost_models.py，static|T4 static 10 欄，CPU hist。各折以排序後的幼兒 ID 和 fold seed 做單次 GroupShuffleSplit。內切 log loss 選輪後以全 outer train 重訓。|核對固定欄序、內切涵蓋與隔離、最佳輪數、完整重訓輪數及原生 JSON 重載。設定見 [研究決策](RESEARCH_DECISIONS.md#checkpoint-c-模型政策)。|
|T6.3 xgboost_models.py，optimized|加入 T4 五個答前歷史欄，原生處理 NaN。與 static 共用 seed、inner assignments、停止規則、預算及 outer folds，各自選輪。|核對相同 inner split 指紋，OOF 鍵與標籤對齊。以固定外折更動測試特徵及標籤，核對探索訓練、最終訓練及樹狀態。|
|T6.4 sklearn_models.py，LR|固定 optimized 15 欄、逐折 median 補值與標準化，L2 Logistic（C=1、max_iter=1000）。|五折收斂，補值與標準化統計對照各折訓練資料重算，測試資料變動後參數一致。|
|T6.5 sklearn_models.py，RF|固定 optimized 15 欄與逐折 median 補值，full 300 棵、smoke 12 棵，max_depth=4、min_samples_leaf=10、max_features=sqrt，使用 fold seed。|五折各 300 棵，重跑及重載機率一致，測試資料變動後各樹參數一致。|
|T6.6 irt.py|同一模組共用能力網格、校準與 EAP。每場單獨更新 EAP，將 θ 代入答對率公式。|五關參數、梯度有限差分、收斂與不確定性、同場歷史隔離、codec 重載與 Python／TS parity。|

指定模型的任一折失敗會中止整次執行，錯誤指出模型、折次及原因，暫存產物會清理。Checkpoint A 用測試替身驗證 OOF 機率範圍與 fit 隔離。Checkpoint B 以三模型 full-budget 工程執行驗證保存、重載、覆蓋及交叉模型對齊。Checkpoint C 另以兩模型、五模型及反轉執行順序的 full-budget 工程訓練驗證。Checkpoint D 增加 IRT-only、六模型、同配置重跑及六模型 smoke 驗收。 [開發紀錄](DEVELOPMENT_PROGRESS.md)

#### Per-level IRT 校準

鑑別度固定 1，c=1/n，p=c+(1−c) sigmoid(θ−b_level)。固定族群 θ prior 為 N(0,1) 定位並定尺度，每題選項數沿用已核對的 T4 資料。對每位 train 幼兒，把其正式作答的 Bernoulli log likelihood 在同一 θ 上相加，再以常態 prior 積分。不同幼兒的 log 邊際似然相加。實作用幼兒內的關卡、選項數和標籤計數加總相同的 log likelihood 項，跨合法場次仍以幼兒分組。

以 −8..8、0.1 間隔的常態權重格點，logsumexp 做積分；對五個 b 使用獨立 N(0,3²) 弱懲罰，從零開始用 L-BFGS-B 最小化負 log marginal likelihood 加懲罰。不強制關卡單調。保存 objective、梯度、收斂與各關兩類數量。用 penalized Hessian 逆矩陣對角線平方根報局部近似 SD；矩陣不正定／病態時報 NA，必要時以幼兒為單位 bootstrap 重估。此 SD 與 θ 的 posterior SD 分欄報告。替代方案為無懲罰 MML 或完整 Bayesian posterior；前者極端比例易發散，後者增加計算及診斷負擔。

缺整關時中止該折與整次發布。單關只有一類時記警示並繼續估計。整折只有一類時，工程訓練可在涵蓋全部關卡且收斂的條件下完成，研究訓練則拒絕。每關合併題目掩蓋題內差異，固定題序混入位置效應，小樣本下估計可能受 prior 影響。每一 outer fold 重新校準。完整 R1 的 b 待正式選定後匯出。

EAP 在相同 161 點以 log prior 加 prefix log likelihood 正規化，回 posterior mean 和 SD，空歷史回 (0,1)。ML 測試用 Node 直接執行 `web/src/adaptive/irt.ts`，使用 mock 與實際 fitted b，比較 θ、SE 及 plug-in p 的絕對誤差，容差為 1e−6、相對容差為 0。既有前端測試另保有 `web/tests/irt-reference.py`。

### M3.1 · Question Bank v0.5.0 Compatibility

整合 `ee6cd1e` 的題庫、出題表、音訊引用與 mock IRT。以固定 v0.4.2 fixture 保留歷史回歸，另以 repo 預設 metadata 驗收 v0.5.0。驗收涵蓋 T1–T5 獨立重建、跨版本拒絕、兩種預算的 T6 訓練與重載、跨語言 parity、前端和 RTDB Emulator。沿用 T1–T6 的契約與研究限制。

2026-12-05 A1 工程驗收 **PASS**。Codex 完成 v5 六模型 full／smoke、獨立 full 重跑與 540 案例 parity，ML 回歸 480 passed（103.69 秒）。使用者本機人工驗收 **PASS**，ML 回歸 480 passed（76.84 秒）。

**M3.1 已結案（Completed）。** 相容性合併提交 `d6807f3` 已整合至 `model-opt`（`eee60dc`），合併後回歸 480 passed（65.09 秒）。M1、M2、M2.1、M3 及 T1–T6 均為 Completed。T7–T10 維持 Pending。T7 Engineering Readiness 為 **GO**，實作待使用者批准。Formal Research Readiness 為 **Pending Team Decisions**。

## Milestone 4 · Evaluation & Delivery

### T7　評估與配對比較

T7 為 In Progress。Checkpoint A／B 已通過工程及本機人工驗收，可使用 `run_evaluation(features_dir, folds_dir, training_dir, config, out)` 或 `adaptive-ml evaluate`。Checkpoint C 固定前綴預測與 Checkpoint D 幼兒層級 bootstrap、區間、HTML 和最終整合維持 Pending。正式研究須先取得團隊決議。 [Development Progress](DEVELOPMENT_PROGRESS.md)

日常工程操作使用 `test-automatic.ps1` 跑回歸，`run-synthetic.ps1` 從全新合成資料驗證 T1–T7，`run-real.ps1` 從本機匯出執行工程流程。三支腳本沿用既有 CLI 和資料契約，預設在 Git 忽略的 `data/report/{automatic,synthetic,real}/` 下建立帶時間戳記的新目錄。Automatic 停用 pytest cache provider，成功後預設清除該次 pytest 暫存。Synthetic 可選擇僅保留驗收證據與評估產物。Real 完整保留本機輸入與產物。使用者已驗收原版 Unified Synthetic，耗時 89.22 秒。新版目錄與清理的工程驗收以 Development Progress 為準。 [操作與驗收](../../ml/README.md#3-usage--acceptance) [Development Progress](DEVELOPMENT_PROGRESS.md)

- **Checkpoint A 輸入**：驗證 T4、T5 與整份 T6 run，含 fold 模型檔、manifest、report、設定與 OOF。以 `(session_id, seq_num)` 連接保存的 held-out 預測與 T4／T5，逐模型檢查唯一性、共同覆蓋、fold、child、標籤及有限機率。驗證通過後才評分。
- **指標**：一般逐題（持續更新）OOF 為主。輸出 pooled、per-fold、per-level 的 ROC-AUC、Log Loss、Brier、ECE、calibration intercept/slope 及 accuracy（threshold .5）。Log Loss 與 logit 計算採固定 epsilon=1e−6，保留原始 p 作其他指標。校準擬合 logit(E[y])=α+β logit(p)，理想值 0/1；單類無 AUC、常數預測／完全分離／不收斂無可識別斜率時用 NA 與原因。此回歸僅作診斷。
- **Checkpoint A／B 校準表**：全體與逐折至多 10 個等頻 bins，每關至多 5 個。同 p 保持在同箱，常數機率採一箱。另保存固定十箱的機率直方圖。校準圖與區間屬 Checkpoint D 規劃。
- **不確定性**：列有效 fold 數、fold 平均 ± SD。建議固定 seed、按 child 整群有放回抽樣 1000 次，同次抽樣對所有模型共用，報 pooled metrics 與 Optimized 減 Static 的 paired Δ、percentile 95% CI，以及無法計算的次數。每次保留被重抽孩子的全部列及重數，圖的區間可固定原箱邊界按相同群集重抽。此區間條件於既有 OOF fits，未包含完整重訓／選模不確定性。
- **Cold-start 提案**：held-out 每場分別凍結前 k=0/3/5 筆，剩餘題不再更新。主比較皆預測原序 **6–10** 的相同五題，保留同一候選題／題序，只改所有模型可見的 prefix。另可報各 k 的完整後綴 k+1..10，分母不同，僅描述。列每個 k 的人／題／level、按 level/seq 分層，靜態模型各 k 應完全相同。此分析衡量既有固定題序後五題的資訊效益，不能外推至所有關卡。一般 OOF 仍逐題更新。
- **Checkpoint B 輸出**：原子發布 canonical 指標、校準與直方圖、幼兒及場次加總、十組配對點估計、resolved config、report 及 manifest。以 M3.1 Full／Smoke 與歷史 v0.4.2 驗證，並比對重跑指紋。Round 2 A 的外部預測與 B 的選題分布差異留待後續研究。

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
|M2 · T4、T5|T4 通過答前、冷啟動、混場與 offline/online 特徵測試後，T5 對已驗證的 T4 產物建立所有模型共用的幼兒互斥 folds。|
|M3 · T6 Checkpoint A → B → C → D|A 以測試替身驗收共用基礎設施。B–D 依序驗收正式模型的 fit 範圍、同鍵 OOF、EAP parity、校準與例外。|
|M4 · T7 → T8 → T9|六模型對齊，比較報表、校準圖與 k 報告可重建；各類 bundle 可重載，由共同 predictor 得到一致機率。|
|M5 · T10|整合 M1–4；單指令 smoke 與分段執行均通過，含單元／整合／E2E 測試與 README；將本機 real JSON 代入同一路徑。首份實收資料仍須獨立核對。|

## 程式沿用與實作前待確認事項

直接讀現有 bank、plans、mock JSON 格式與 fixture。正式 one-hot 欄位與順序由 m2-v1 定義，兩版 XGBoost 使用 T4 的 static／optimized 投影（10／15 欄）。歷史 XGBoost Baseline（`1f18222`）的設定與 sklearn 指標公式可供規劃參考。自 `9e417f2` 起，`models/baseline/baseline.py` 是獨立的免訓練平台預測器。以現有 TS probability/EAP 作 parity oracle。舊 fixture 和 web tests 可供對照。研究 pipeline 規劃 local reader、validator、generator、共享 split、prefix builder、六模型 adapters、評估、匯出與 CLI，取代舊 CSV 布林強轉、推測 n_options、舊 30×30 generator、單次 split、缺套件替代模型、以列序比對、等寬單次評估等做法。

本批 export 結構與研究範圍已完成驗收；跨裝置重複與後續個案覆核仍需研究團隊確認。建議先採共同完整場次以確保公平比較，但應報告排除偏差；敏感度分析可另行規劃。正式指標優先序、稀少關卡判讀、Logistic/RF 特徵集與 cold-start 母體待團隊確認。跨語言載入非 IRT 模型的環境 UNKNOWN，本階段交付可重現本機推論與 schema 給整合組員。每一 milestone 完成時依 [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md) 更新測試與剩餘風險。
