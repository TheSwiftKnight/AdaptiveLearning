# Data Augmentation — Development Guide

## 1. 任務目標與開發守則

Round 1 實收樣本不足，希望從現有真實作答資料估計分布、生成額外幼兒場次，再與真實資料合併，沿用現有 ML 訓練流程。本任務採獨立 scripts，優先完成可用的工程模型，不重新設計 T1–T10。

- 先閱讀 `AGENTS.md`、`ml/README.md`、`docs/ml/DATA_SCHEMA.md`。
- 保留原本 `adaptive-ml generate`、`run-real.ps1`、`run-synthetic.ps1`、Config 及 Research Gate 的行為。
- 新增兩支 scripts：生成與合併；可選第三支 script 封裝既有 CLI。不要複製整套 ML pipeline。
- 不覆蓋原始資料、不把合成幼兒算作實收樣本、不把混合資料標記成 real 或 research eligible。混合資料統一走 synthetic / engineering 路徑，另外保存逐場來源資訊。
- 只做相關 targeted tests；不重跑既有完整 Synthetic Acceptance，不自行 commit 或 merge。

## 2. 原本 generate 如何運作（現行實作）

從 repo root 執行 PowerShell，先依 `ml/README.md` 完成環境設定：

```powershell
New-Item -ItemType Directory -Force data/synthetic/generated | Out-Null
adaptive-ml generate --children 140 --seed 42 --out data/synthetic/generated/baseline-140
```

輸出目錄須尚不存在。輸出為 `round1.json`（RTDB root）及 `round1.manifest.json`。可用 `--bank`、`--plans` 指定題庫及計畫，預設為 `content/question_bank.json`、`web/src/setup/question-plans.json`；`--anomaly` / `--all-anomalies` 是異常測試用途，不是資料增強。

| 程式 | 責任 |
|---|---|
| `ml/src/adaptive_ml/cli.py` | generate CLI、輸出 snapshot 與 manifest |
| `ml/src/adaptive_ml/data/synthetic.py` | `generate()` 配置 plans、ID；`_simulate()` 模擬每名幼兒 |
| `ml/src/adaptive_ml/data/ingest.py` | 讀取 RTDB JSON 與來源、雜湊 |
| `ml/src/adaptive_ml/data/validate.py` | 驗證題庫、作答、完整場次 |
| `ml/tests/test_synthetic.py` | 原生成器測試 |

### 2.1 生成邏輯（round1-v1）

1. 使用 `Random(seed)` 洗牌現有 R1 plans，依序分配，超過 plan 數則循環。每名幼兒一場、十道正式題。
2. 月齡 age 在 36–71 均勻抽樣；ability = (age − 54)/12 + Normal(0, 0.8²)；speed = Uniform(1, 3)。能力及速度在同一場內共享。
3. 難度 level、猜測機率 c = 1/n_options，答對機率 p = c + (1−c)/(1+exp(0.55×(level−3)−ability))。抽 Bernoulli(p) 決定正誤，再從對應合法選項抽樣。
4. 重播次數 r = Bernoulli(0.17) + Bernoulli(0.04)。作答時間 RT = round(0.3 + speed × Uniform(0.55,1.65) + 2.2×r, 3)。
5. 以固定首次音檔 2200 ms、feedback 1800 ms 推進時間，輸出 children、sessions、responses（1–10）。

上述分布是人工設定的工程假設，而非由實收資料學習。新版主要改變第 2–4 步，保留合法題序、欄位、正誤與時間的一致性。

## 3. Step 1 — 準備資料

由資料負責人提供授權、去識別的 R1 RTDB root JSON。實際檔名由團隊決定，以下使用 `data/real/round1.json`。先驗證再估計分布：

```powershell
$prep = 'data/synthetic/generated/augmentation-prep'
New-Item -ItemType Directory -Path $prep -ErrorAction Stop | Out-Null
adaptive-ml ingest --input data/real/round1.json --format root --source-kind real --out "$prep/raw"
if ($LASTEXITCODE -ne 0) { throw 'Ingest failed' }
adaptive-ml validate --input "$prep/raw" --out "$prep/clean"
if ($LASTEXITCODE -ne 0) { throw 'Validation failed' }
```

僅用符合現行題庫與 plans、通過資格檢查的完整 R1 場次估計分布及合併。參考 `cleaned.jsonl`、`sessions.jsonl`、`quality_report.json` 及現行欄位契約；按 child_id 分組。合併時以合法 session ID 清單從原始 JSON 取出原始場次與對應 children，不能將已 flatten 的 rows 直接當 RTDB root。若要評估真實泛化能力，先按幼兒 ID 留出 real test set，生成器與合併步驟只能接觸 training subset。

## 4. Step 2 — 開發 generate_empirical.py

建議路徑 `ml/scripts/generate_empirical.py`。讀取 Step 1 的 clean 資料，建立分布 profile 並生成 N 名新的幼兒。

| 項目 | 建議第一版 |
|---|---|
| 月齡 | 按幼兒抽樣實收月齡分布 |
| 答對率 | 以難度為主，資料足夠才加年齡／題型；稀疏群組回退至整體或平滑 |
| 個體差異 | 每場共享能力或總分傾向，避免每題完全獨立 |
| RT | 按難度、正誤等抽樣實收時間；資料少時回退至整體 |
| 重播 | 離散抽樣，盡量與 RT 聯合抽樣保留關聯 |
| 題目 | 使用原本合法 plans，不任意拼接作答列 |

不要求 GAN、VAE 或複雜生成模型。建議平滑答對率 + 個體隨機效果 + 條件抽樣；具體方法由負責人依資料量決定。例如群組答對率可用 (群組答對數 + λ×整體答對率)/(群組題數 + λ)。記錄 λ 與回退規則。不要因缺少某群組就將答對率設為零。

重用原生成器的題庫查表、合法選項、時間戳及輸出格式邏輯，但不改其預設行為。新 child ID 必須符合六字元合法字集，session ID 為合法 32 位十六進位字串；兩者均須與真實資料及其他生成場次不碰撞。不要複製真實幼兒完整作答場次或識別碼。

**提案介面（尚未實作）：**

```powershell
python ml/scripts/generate_empirical.py --reference-clean "$prep/clean" --children 100 --seed 42 --out data/synthetic/generated/empirical-100
```

輸出 `round1.json`、`round1.manifest.json`（synthetic、input_sha256、seed、生成器版本、方法、參考資料 fingerprint、題庫/plans 版本及雜湊），以及 `distribution_report.json` 或簡單比較圖表。相同輸入、參數與 seed 應可重現。輸出不得覆蓋既有檔案。

## 5. Step 3 — 開發 merge_datasets.py

建議路徑 `ml/scripts/merge_datasets.py`。

**Input：** 原始 Real RTDB JSON、合法且用於訓練的 Real session 清單、生成的 Synthetic RTDB JSON 與 manifest。

**Output：** `augmented.json`（維持 children / sessions 結構）、`augmented.manifest.json`（source_kind: synthetic，input_sha256 為合併 JSON 實際檔案 bytes 的 SHA-256）、`provenance.json`（每場 real / synthetic 來源及數量）。來源清單與混合檔包含真實資料，須受控保存。

合併要求：

- 只保留合法且被指定為 training 的真實場次；不修改其作答內容。
- 檢查 child/session ID 碰撞；有碰撞則拒絕並要求重新生成或一致地重編 synthetic ID，禁止直接 dict.update 覆蓋資料。
- 每場對應 child 存在，題庫版本與 plans 一致，十題完整且正誤標記合法。
- 核對輸入及輸出 counts、保存參考與生成檔案雜湊。混合來源資訊保存在 sidecar，不要求修改現行逐列資料契約。

**提案介面（尚未實作）：**

```powershell
python ml/scripts/merge_datasets.py --real data/real/round1.json --reference-clean "$prep/clean" --synthetic data/synthetic/generated/empirical-100/round1.json --out data/synthetic/generated/augmented-100
```

`--reference-clean` 限定可使用的 real sessions；若預留 hold-out，必須是 training-only clean/subset。合併 script 應驗證生成檔配對 manifest，不得自動把未授權資料納入。

## 6. Step 4 — 沿用現有 Training Pipeline

不能直接呼叫 `run-real.ps1`，因為它會把整份輸入當成 real；也不要直接呼叫 `run-synthetic.ps1` 期待讀入外部資料，該腳本會自行生成資料。現有 ingest 對整批設定一個 source_kind，因此最小改動方案為混合批次統一以 synthetic / engineering 執行，另以 provenance 保留真實來源。這是工程用途的折衷，不代表真實場次本身變成合成資料。

以下為現有 CLI 的串接範例（待 Step 3 產出後執行）。每個輸出目錄須尚不存在；先從 smoke 與單一 LR 開始，不必先跑完整 Nested Training。

```powershell
$inputDir = 'data/synthetic/generated/augmented-100'
$run = 'data/synthetic/generated/augmented-training-01'
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
adaptive-ml ingest --input "$inputDir/augmented.json" --manifest "$inputDir/augmented.manifest.json" --format root --source-kind synthetic --out "$run/raw"
if ($LASTEXITCODE -ne 0) { throw 'Ingest failed' }
adaptive-ml validate --input "$run/raw" --out "$run/clean"
if ($LASTEXITCODE -ne 0) { throw 'Validation failed' }
adaptive-ml features --input "$run/clean" --source-kind synthetic --out "$run/features"
if ($LASTEXITCODE -ne 0) { throw 'Features failed' }
adaptive-ml split --input "$run/features" --mode smoke --n-splits 2 --out "$run/folds"
if ($LASTEXITCODE -ne 0) { throw 'Split failed' }
adaptive-ml train --input "$run/features" --folds "$run/folds" --config ml/configs/training_smoke.json --purpose engineering --models logistic_regression --out "$run/models"
if ($LASTEXITCODE -ne 0) { throw 'Training failed' }
adaptive-ml refit --input "$run/features" --config ml/configs/training_smoke.json --purpose engineering --models logistic_regression --out "$run/bundle"
if ($LASTEXITCODE -ne 0) { throw 'Refit failed' }
```

檢查 quality report，確認場次數、response 數及 reject 數符合預期後才繼續訓練；CLI 成功退出不代表每場都有效。若需其他模型，依 `ml/README.md` 與 Experiment Guide 使用相應 Config / Model ID；XGBoost refit 需要指定凍結輪數。Bundle 僅供 engineering，實際驗證及 Test Vectors 生成依 `docs/ml/INFERENCE_INTEGRATION_GUIDE.md`。可選新增 `ml/scripts/run-augmented.ps1` 封裝以上指令，不修改原本 pipeline。

## 7. Step 5 — 驗收與研究限制

### 最低驗收（本次分工必做）

- 生成 N 名合法幼兒及 10N 筆 response；同 seed 可重現，ID 無碰撞。
- 合併後筆數等於納入的 real + synthetic，原始真實作答不被修改，來源可追溯。
- 比較 real reference 與 synthetic 的月齡、難度答對率、每人總分、RT median/P90、重播次數；提供樣本數及明顯差異，不要求完全一致。
- T1–T6 smoke 及至少一個 engineering refit 成功；報告實際執行的指令、結果與限制。
- 補少量 targeted tests：ID collision、seed、合法題序、缺群組回退、合併完整性、來源/manifest 正確。

### 模型效果（選用）

若只為取得遊戲端工程模型，可將可用 real 資料與 synthetic 合併後訓練；混合資料 GroupKFold 的結果只屬工程診斷，不能宣稱對未見真實幼兒的預測能力（生成器已看過全體 real，且 test fold 可能含 synthetic）。

若希望在報告比較 augmentation 有無改善，採較簡單的 child-disjoint real hold-out：先切出 real test，再以剩餘 real training 估計分布、生成與合併。比較 real-only 與 augmented 模型在同一 real test set 的 Brier、Log Loss 等指標。固定模型及參數或僅在 training 內選擇；不可使用 test 調生成器或比例。現有 GroupKFold evaluate 不能直接完成此種外部 hold-out，需要另寫小型評估 script，非本次最低交付要求。若樣本太少，誠實揭露不確定性；合成樣本不是新增獨立受試者。

## 8. 交付清單

| 交付項目 | 內容 |
|---|---|
| `ml/scripts/generate_empirical.py` | 生成器與使用方式 |
| `ml/scripts/merge_datasets.py` | 合併器與使用方式 |
| `ml/scripts/run-augmented.ps1` | 選用：CLI 封裝 |
| 生成及混合資料 | JSON + manifest + provenance，透過受控管道交接 |
| Distribution report | 真實與生成分布比較及方法假設 |
| 驗收紀錄 | targeted tests、實際訓練/匯出結果、已知限制 |

建議將資料與結果放於 `data/synthetic/generated/` 下的獨立 run（現行忽略策略仍須在本機確認），不要提交實收資料或含真實場次的混合檔。完成後更新本指南的實際指令與 `docs/ml/RESEARCH_DECISIONS.md` 中的研究用途及限制。先完成生成、合併與 smoke，再決定是否增加完整訓練或 hold-out 評估。
