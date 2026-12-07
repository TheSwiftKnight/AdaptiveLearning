# Round 1 ML Pipeline 實作計畫

> `archive/` 不納入 Git；本文提及的本機快照僅供歷史追溯，其他組員不必取得。需要歷史版本時可查 Git history。現行開發與驗收不依賴 archive。

目標 Pipeline Ready；先以 fixture/synthetic 工程驗證，正式研究須有當前合格 real cohort 與團隊核准。已完成任務的原始詳細規格見 完整計畫快照（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/IMPLEMENTATION_PLAN.md`），當前狀態見 [Development Progress](DEVELOPMENT_PROGRESS.md)。

## 架構與相依

T2 generate 或本機 JSON → T1 ingest → T3 validate → T4 features → T5 split → T6 train → T7 evaluate → T8 匯出機制 → 團隊選模 → 正式凍結 → T9 inference → T10 experiment interface。JSONL + JSON 為已實作的離線契約；舊 CSV 提案只供歷史參考。操作以 ML README 與 CLI help 為準。

## 已完成 T1–T6（查契約，不重讀歷史）

| Task | 現行入口與關鍵約束 |
|---|---|
| T1 ingestion | `data/ingest.py`；single/root/sessions，原鍵、presence、provenance、SHA-256；不補正式 session ID |
| T2 synthetic | `data/synthetic.py`；同版 bank/plans、seed、每場十題、manifest、異常測例；不作研究證據 |
| T3 validation | `data/validate.py`；m1-v2、整場隔離、去重與 pending、來源資格；[規則表](VALIDATION_POLICY.md) |
| T4 features | `features/build.py`；`build_one` sequential/frozen_prefix，共用 m2-v1 10/15 欄；[契約](DATA_SCHEMA.md#t4-m2-v1-答前特徵) |
| T5 splits | `data/split.py`；child_id GroupKFold，正式五折，smoke 2–5；[契約](DATA_SCHEMA.md#t5-共用-outer-folds) |
| T6 train | `models/train.py`、registry、artifacts；六模型共用 outer folds，fold 內 fit，OOF、重載、原子發布；[契約](DATA_SCHEMA.md#t6-訓練產物)、[固定模型政策](RESEARCH_DECISIONS.md) |

M3.1 已完成；現行 v0.5.0/v5，歷史 v0.4.2/v4 隔離。不得用 outer test 調參、補值、選輪或校準。正式研究只使用當前符合資格的 real，工程不作模型選擇結論。

## Milestone 4 · Evaluation & Delivery

### T7　評估與配對比較

Model Evaluation Report, Figures & Data。每次實驗依實際模型集合自動交付 HTML、CSV、SVG 及統計分析。

T7 為 In Progress。Checkpoint A–D 共用 `run_evaluation(features_dir, folds_dir, training_dir, config, out)` 或 `adaptive-ml evaluate`。D 實作 Deliverable 3，完整驗收與正式研究仍待確認。 [Development Progress](DEVELOPMENT_PROGRESS.md)

日常工程操作與驗收請見 [ML README](../../ml/README.md#3-usage--acceptance) 及 [Development Progress](DEVELOPMENT_PROGRESS.md)。

- **Checkpoint A 輸入**：驗證 T4、T5 與整份 T6 run，含 fold 模型檔、manifest、report、設定與 OOF。以 `(session_id, seq_num)` 連接保存的 held-out 預測與 T4／T5，逐模型檢查唯一性、共同覆蓋、fold、child、標籤及有限機率。驗證通過後才評分。
- **指標**：一般逐題（持續更新）OOF 為主。輸出 pooled、per-fold、per-level 的 ROC-AUC、Log Loss、Brier、ECE、calibration intercept/slope 及 accuracy（threshold .5）。Log Loss 與 logit 計算採固定 epsilon=1e−6，保留原始 p 作其他指標。校準擬合 logit(E[y])=α+β logit(p)，理想值 0/1；單類無 AUC、常數預測／完全分離／不收斂無可識別斜率時用 NA 與原因。此回歸僅作診斷。
- **Checkpoint A／B 校準表**：全體與逐折至多 10 個等頻 bins，每關至多 5 個。同 p 保持在同箱，常數機率採一箱。另保存固定十箱的機率直方圖。
- **Checkpoint C**：依 T5 test fold 重載 T6 模型。每場分別凍結前 k=0/3/5 筆，以相同候選題與題序預測 Q6–Q10。驗證各模型／k 的唯一鍵、折次、幼兒、標籤、有限機率及共同覆蓋。Per-level Mean 與 Static XGBoost 的逐題機率須跨 k 完全相同。沿用七個指標，提供 pooled、各折、難度 1–5、題序 6–10 及分折平均／樣本標準差。每一分層保留幼兒、場次及作答數。此分析衡量固定題序後五題的資訊效益。CLI 的 `cold-start` 與 `both` 使用既有 Full／Smoke 設定範本；預設 `sequential`。
- **Checkpoint B 輸出**：原子發布 canonical 指標、校準與直方圖、幼兒及場次加總、十組配對點估計、resolved config、report 及 manifest。以 M3.1 Full／Smoke 與歷史 v0.4.2 驗證，並比對重跑指紋。Round 2 A 的外部預測與 B 的選題分布差異留待後續研究。
- **Checkpoint D**：驗證 A–C 的共同覆蓋後，以 seed 42 產生一組所有模型與 k 共用的幼兒重數。Full 1,000 次，Smoke 50 次。重評七指標、沿用十組模型配對，Cold-start 另做同模型三組較長減較短的 k 差值。Sequential calibration 固定原箱，計算觀察答對率區間。Canonical 區間保存 percentile 95% CI 及有效／未定義次數。由彙總表生成可離線閱讀的 HTML、CSV 與 SVG，重用 T4／T5／T6 產物，透過既有驗收腳本核對數值、雜湊及逐檔重現性。

### T8　指定模型重訓與匯出

先以 Synthetic／Fixture 驗收 Engineering Bundle 產出機制。正式選模與 Research Bundle 保留 Pending，須有完整合格的當前真實 R1 資料、收案與品質確認、團隊核准的模型配置及相應的比較證據。

| Checkpoint | 範圍與驗收 |
|---|---|
| A · Full-data Refit Infrastructure | 驗證 T4 產物，依明示的 T6 版本化配置及模型集合重新 fit 全量前處理與模型。六模型沿用 T6 訓練器與資料限制，T5 folds、T6 fold models 和 T7 OOF 評分不作重訓輸入。工程 XGBoost 每模型須明示 1 至所用 profile `max_rounds` 的整數，固定輪數 fit 並停用 early stopping。正式 rounds 來源與決定規則 **[TBD]**，Pending 期間封鎖 research。回傳記憶體模型、診斷、配置與輸入身分。 |
| B · Model Bundle Export | 將新工程模型、fitted preprocessing、特徵欄序及缺值規則、模型／題庫版本、來源／配置指紋、執行環境與推論範例寫入有工程標記的新目錄。沿用適用 codec，綁定雜湊及完成狀態。正式部署格式與研究核准證據仍待確認。 |
| C · Model Reload & Validation | 驗證完整性、用途、版本及可信本機檔案後重載。對六類模型核對空／非空歷史的存檔前後機率，IRT 另核對五關參數、能力診斷及與前端 mock 的契約相容性。 |
| D · CLI & Unified Acceptance | 串接既有 CLI／驗收腳本，驗證 Synthetic／Fixture 的重訓、匯出、重載，以及不合格來源、配置或身分的拒絕路徑。 |

### T9　本機 inference

Inference Module & Integration Guide。提供 Python 參考實作、輸入輸出契約、操作手冊與跨語言 test vectors。其他組員負責 TypeScript、適性選題及遊戲整合。

工程基準使用 `data/report/synthetic/20261207-001754-both-n140-seed42/engineering-bundle-full`。沿用 T8 本機信任、版本綁定與 Research Gate，全程使用凍結參數與已擬合的前處理。

| Checkpoint | 範圍與驗收 |
|---|---|
| A · Inference Input／Output Contract | 定義單模型、多候選的版本化契約。綁定 Bundle 和題庫，驗證月齡、同場有序前綴、題序、題目及選項，並驗證機率及 IRT 診斷的輸出形狀。以 targeted tests 涵蓋逐題、固定前綴、拒絕路徑與版本綁定。[資料契約](DATA_SCHEMA.md#t9-checkpoint-a-推論契約) |
| B · Python Inference Module | 用 T8 loader 重載模型，重用 T4 `build_one`、T6 欄位投影與 IRT EAP。用凍結 Bundle 驗證六個模型的重複推論一致性與 T6 batch／IRT replay 的對齊。 |
| C · Integration Guide & Cross-language Test Vectors | 說明 Python 呼叫、版本核對與資料映射。交付空歷史、三題前綴與固定前綴的合成向量，綁定模型／題庫版本，記錄每題機率及適用的 θ／SE。以 Python 重算向量，供組員驗證跨語言 IRT θ／SE 誤差均小於 1e-6。[整合指南](INFERENCE_INTEGRATION_GUIDE.md) |
| D · CLI & Unified Acceptance | 將 `predict` 接到同一個 Python 入口，串接既有驗收腳本，覆蓋版本錯配、跨場與未來資料拒絕，以及凍結 Bundle 的可重現推論。 |

## Milestone 5 · Pipeline Integration

### T10　CLI、重現性及測試

Experiment Guide & Interface。透過 Config、CLI 與既有 scripts 免改原始碼執行及比較實驗。P0 為固定 baseline 比較、調參與模型子集比較，P1 為特徵消融與 seed 敏感度，P2 的學習曲線與合成資料擴增待核准。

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


## 待決事項

正式研究的指標優先序、cohort、資料疑義、cold-start 目標、替代 IRT 與部署環境見 [Research Decisions](RESEARCH_DECISIONS.md)。未獲批准的提案保持待決，不因文件整理而視為已實作。
