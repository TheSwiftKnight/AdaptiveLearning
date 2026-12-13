# Phase 2 開發進度與交接

> `archive/` 不納入 Git；本文提及的本機快照僅供歷史追溯，其他組員不必取得。需要歷史版本時可查 Git history。現行開發與驗收不依賴 archive。

截至 2026-12-12。操作見 [ML README](../../ml/README.md)，規格見 [實作計畫](IMPLEMENTATION_PLAN.md)。

## 2026-12-13 正式 Round 2 入口開放（本機修改，未部署）

- 使用者確認開放正式 Round 2 以驗證 LR 完整流程；已移除設定頁停用與 submit 強制 Round 1 的兩層限制。Round 1／A 維持固定題組，只有 B 使用既有凍結 LR 與 92% 目標；模型、題庫及上傳格式未變。
- 實測：前端單元 27/27、正式／測試建置、音檔驗證及 `git diff --check` 通過。完整瀏覽器／Firebase 回歸尚未執行：本機預覽監聽 127.0.0.1:4173 被環境以 EPERM 拒絕，且尚無可用 Java Runtime 啟動 Emulator。
- Git 建立新 branch 被 `.git` 寫入權限拒絕，修改留在既有非 main 分支 `feat/lr-decision-records`；未 commit、push 或部署。下一步為另建分支交付 review／部署後，以正式版 Round 2、B→A 完成兩場，核對 sessions、B 的 selection_diagnostics 與 Google Sheets。測試者經使用者授權任選，預定選蔡佳蓁，並記錄新 session ID 供排除測試資料；既有驗證 session 未刪除。

## 2026-12-13 正式 Firebase 寫入驗證

- 使用者明確授權：只新增診斷節點規則及全新驗證 session／診斷，不得修改或刪除任何既有資料。唯讀保存線上規則並於部署前再核對；以獨立設定部署，只新增 `selection_diagnostics`，讀回確認原 `.read`、`.write`、`children`、`sessions` 規則完整保留。沒有部署整份本機規則，也沒有部署前端。
- 使用遊戲原本的 `uploadSession`／`uploadDiagnostics`，以未登入 Firebase client SDK 成功寫入正式 `shape-hunt-prod-default-rtdb`；沒有用管理員權限繞過資料寫入規則。只有兩個新路徑：`sessions/653476f1c46d4734b51f1344907fb0c5` 及同 ID 的 `selection_diagnostics`。沒有寫 children 或 Google Sheets，沒有更新／刪除既有紀錄。
- 驗證資料是合成十題，`app_version=verification-only-20261213`、`device=synthetic-lr-write-verification-not-a-child`，不得當真實幼兒資料。寫入前兩路徑均確認不存在；寫入後原 43 筆 session 鍵保留，新增恰一筆 session 及一筆診斷。
- 只以管理權限讀回這次新資料；十筆作答、十次決策、455 筆候選重算通過，最大機率差 0，無缺診斷。全部欄位與送出內容一致，僅 uploaded_at 為伺服器時間戳。備份規則、寫入路徑稽核、新資料、CSV 與摘要留存本機 ignored `data/report/firebase-live-verification-20261213-01/`，未自動清除雲端驗證紀錄。
- 本次證明現有程式到正式 Firebase 的 SDK 寫入與讀回，不是正式網站瀏覽器端到端驗收。正式 Round 2 仍未開放；使用者已要求提交診斷分支並開獨立 PR，後續仍需 review／合併及前端部署。已確認整合 PR #12 合併，但其較嚴格的 sessions 規則未在本次雲端驗證部署，不可誤認整份 repo 規則已同步上線。

## 2026-12-12 正式版選題診斷（獨立分支）

- `feat/lr-decision-records` 接續整合 commit `f321b86`／PR #12。原 session、response、Google Sheets 格式不變，B 另存 `selection_diagnostics/{session_id}`：版本／雜湊、初始曝光、十次決策及全部候選的特徵、機率、距離、選中標記。模型與 92% 政策未改。
- 完成十題後診斷進獨立待傳佇列；原作答成功後才送，失敗提供獨立補送，不重傳作答或 Sheet。測試版不寫 DB；正式版不顯示候選表或下載。create-only 診斷規則核對已存在 B 場、選中題與機率、特徵形狀，禁止公開讀取、覆寫與刪除。
- 前端 27/27、TypeScript、題庫驗證、正式／測試建置通過；Firebase 真實 adapter／Emulator 驗收通過，含診斷讀回重算、缺值保留、舊 session 規則，以及無對應場次／A／不完整／錯誤版本／目標／候選資料的拒絕。
- 完整 Chrome 真實音檔驗收 4/4 通過（案例約 5.5 分鐘；Windows 預覽子程序收尾另需停止已核對 PID，測試主程序正常 exit 0，總 6.8 分鐘）。測試版無寫入、A→B／B→A 兩種順序、作廢不上傳均通過。兩個 B 從 Emulator 讀回，共 20 次決策、910 筆候選，重算最大差 0、無缺診斷；兩個 A 均無診斷。
- 離線工具 `web/scripts/diagnostics-report.mjs` 驗證 root 匯出並另產生摘要 CSV、候選 CSV、缺診斷清單與 sessions-only JSON，不放寬原 ML 匯入檢查。操作與欄位見 [LR 診斷指南](../game/LR_DIAGNOSTICS.md)。實際 JSON／CSV／驗收摘要保留在本機 ignored `data/report/lr-diagnostics-acceptance-20261212-01/`。
- 本分支尚未 commit、push 或部署。實機驗收、正式 Round 2 開放及 Firebase 規則／前端部署仍待另行處理。若 create-only 診斷已寫入但瀏覽器跨重新載入遺失確認，可能留待傳需授權人員匯出核對；不自動覆寫或視為成功。

## 2026-12-12 LR 遊戲接線

- 使用者於 90%／92% 實玩後確認預設 92%。凍結 LR 直接在瀏覽器預測，條件 B 選最接近該場目標的候選題，同分隨機；不輸出 mock IRT θ／SE。新場次 `lr-target-v2`，測試版 `?inspect=1&target=0.9` 可比較 90%；歷史 v1／80%、v2／90% 證據及待傳紀錄保持可驗證、可重送。SPEC、型別與 RTDB 規則支援一致。目標值非已驗證的幼兒最佳值。
- 原始 `game-lr.json` 已匯入 `models/`；完整交接包存本機 ignored 交付目錄。啟動核對模型及配對題庫 SHA-256，不符合就停止；平板不需 Python 或額外推論服務。
- 最新前端回歸 24/24 通過，含 92% 預設、90% 測試隔離與動態標籤；原三組 Python 參考特徵及機率 parity 仍通過，容差 1e-12。正式／測試 build、TypeScript 檢查與題庫檢查通過。交付 JS 15/15 重播與音檔完整性已於先前驗證，未修改模型或音檔。
- 最新 Chrome 實玩為 90%、92% 各三種玩法、共六場 B，真實音檔、十題及下載證據重算均完成，最大差 2.22e-16。[比較結果與操作](../game/LR_TARGET_COMPARISON.md)：第五關題數，全對／全錯／前五對後五錯分別為 90% 的 7／5／6，92% 的 5／3／5。全錯離開第五關的題序由 90% 第七題提前至 92% 第五題；未宣稱成效或校準改善。90% 第一輪語音等待逾時未列通過，保留紀錄，第二輪完成。
- 最終預設 92% 的完整 Chrome 平板視窗回歸 4/4 通過（5.5 min），涵蓋無比較參數時的十題證據重算／測試版不寫入、A→B 與 B→A 各兩場實際 Firebase adapter／Emulator 上傳且第十題前無寫入、不重複題，以及長按作廢不上傳。下載證據確認預設 0.92。最新摘要、證據與截圖：`data/report/lr-default92-acceptance-20261212-01/`；90%／92% 比較彙總另存 `data/report/lr-target90-92-comparison-20261212-01/`。
- Firebase adapter／RTDB 規則驗收通過，拒絕錯誤模型版本、目標、缺政策、非法／缺機率及 mock θ，保留 create-only／拒絕讀取。交接待補的 15 項 PowerShell cleanup 與 Windows transient-lock 測試已補跑：16/16 通過（14.11 s）。未重新執行完整 Python 模型訓練回歸或 Joblib 參考推論；本機 Python／科學套件版本與交付環境不同。
- 試玩與證據操作：[LR 整合指南](../game/LR_INTEGRATION.md)。剩餘：實際 iPad／Android 語音、觸控、十題與耗時確認；正式部署與實際 DB 的 Round 2 入口開放另行授權。本次未 commit、push 或部署。
- 使用者實玩疑義後，另以真實 Chrome／音檔完成 60 月齡三場：全對 10/10、全錯 0/10、前五對後五錯 5/10；三份下載證據重算均通過。三場均第一題第 2 關、其後九題第 5 關；第十題答前預測分別 87.93%、84.07%、84.97%。此為播完即點的特定測試，反應時間非固定 3 秒。顯示工程接線正確尚不能證明適性效果；目前模型與 80% 政策在此測例未產生不同難度路徑，需研究端檢查模型歷史敏感度與政策，再決定是否調整。證據與第 1／6／10 題截圖：`data/report/lr-play-patterns-20261212-01/`；未修改凍結模型或選題政策。
- [預測偏高與政策調查](../game/LR_POLICY_INVESTIGATION.md)：本機新版 22 場的非空歷史僅 2/198 低於 50%，皆為第 2 題前；模型正確率從全錯改全對只增加 0.328303 logit，並有題序／歷史長度共同下降、反應時間與重播高敏感度。9 個目標 × 5 情境 × 3 玩法共 135 場／1,350 次決策的機制掃描完成。比較後依使用者確認採預設 92%、測試比較 90%；凍結模型未變，原始資料僅讀取匿名彙總，未重訓。

## 2026-12-12 最終 LR 調參與交付檢查

- 使用者已確認 LR 調參報告與設定：以新版 22 real 選參，以 22 real + 48 synthetic 重訓遊戲模型；C=0.1、class_weight=null、15 欄。
- 8 candidates / 32 fits 完成並可於本機重現。原 Baseline/Tuned 共 60 個折模型重載與 OOF 最大差 2.22e-16。
- 70 場／700 筆通過資料驗證；220 筆真實作答完整保留，48 個模擬個案與真實幼兒代碼互斥，700 筆歷史特徵重算一致。原始資料保留。
- v3 Bundle 分別綁定真實資料調參與混合資料重訓；重新 fit 的前處理、係數、截距及 700 筆預測與原模型一致。JavaScript 的 700 筆預測與 Python 最大差 2.22e-16。
- 跨平台分組修復完成：outer／inner 共用版本化 `PortableGroupKFold-v1`，明定同筆數幼兒的分派順序；保留原 Golden assignment 與舊分組重載驗證。真實資料調參重跑兩次結果檔完全相同，C=0.1、class_weight=null，Brier=0.077801，與原 Windows 結果一致。
- 最新完整 Python regression：753 collected，737 passed、0 failed、16 skipped，86.83 s。原三項失敗全數通過；15 項缺少 PowerShell、1 項需 Windows。執行環境使用本機既有 OpenMP 元件。
- 本次 Full 整合：140 個模擬個案／1,400 筆，六模型 Baseline 及 Nested CV 的 1,630／1,630 fits、OOF／重載驗證通過；Full 逐題與固定歷史比較完成 1,000 次幼兒 bootstrap，168 筆配對 CI，逐檔雜湊核對通過。
- 原 22 位真實幼兒的舊分組重載與保存的報告完全相同。既有 LR 的係數、版本及核准證據保留，重新訓練預測差 0，700 筆 JavaScript 比對最大差 2.22e-16。
- 最新交接套件：`data/report/real/final-lr-delivery-20261212-01/final-lr-handoff-portable-split.zip`。後續由整合負責人接入遊戲並驗收十題流程；平台驗收尚需在 PowerShell／Windows 補跑 16 項測試。本機缺少 PowerShell，連線下載亦因 DNS 無法解析而失敗。
- 結果與證據：[Final Tuning Report](FINAL_TUNING_REPORT.md)、[Final Model Handoff](FINAL_MODEL_HANDOFF.md)。本次驗收目錄：`data/report/real/portable-split-check-20261212-01/`。下方 2026-12-07 基準為先前工程驗收紀錄。

| 任務 | 狀態 | 交付 |
|---|---|---|
| T1–T3 / M1 | Completed | 本機 JSON ingestion、synthetic、m1-v2 validation |
| T4–T5 / M2、M2.1 | Completed | m2-v1 10/15 欄、共享 GroupKFold |
| T6 / M3 | Completed | 六模型、各折訓練及重載、OOF |
| M3.1 | Completed | v0.5.0 相容性、IRT v5 收斂、歷史 v4、parity |
| T7 A+B | Completed | Sequential OOF、七指標、十組配對、校準表及工程驗收 |
| T7 C | Completed | 固定前綴預測、分層指標、CLI 模式與產物驗證 |
| T7 D | Completed | 幼兒層級 bootstrap、配對與校準區間、離線 HTML／CSV／SVG，完整工程驗收通過 |
| T8 A | Completed | 六模型 Engineering 全量重訓、T4 資料與設定身分、固定輪數 XGBoost |
| T8 B | Completed | Engineering Bundle 原子匯出、T6 codec、manifest 與推論範例 |
| T8 C | Completed | 可信本機 Engineering Bundle 驗證、六模型及合法子集重載、預測一致性 |
| T8 D | Completed | CLI 串接、完整工程驗收與主 Bundle 保留 |
| T9 A / M4 | Completed | 版本化推論輸入／輸出、題庫綁定與同場前綴驗證 |
| T9 B / M4 | Completed | Python 單次載入與批次推論，六模型工程數值對照 |
| T9 C / M4 | Completed | Python 整合指南、六模型跨語言向量與重建工具 |
| T9 D / M4 | Completed | JSON 推論 CLI、Full／Smoke 重播及 Cleanup 後獨立推論 |
| T10 A / M5 | Completed | 工程 Experiment Config、特徵子集與消融、搜尋空間及調參政策 |
| T10 B / M5 | Completed | 共用 Nested Group CV、六模型外折重訓與 OOF、搜尋與重載驗證產物 |
| T10 C / M5 | Completed | 六模型 T7 配對比較、人工選模後的全資料搜尋、核准契約與 v2 工程 Bundle 交接 |
| T10 D / M5 | Completed | CLI、三支既有驗收腳本、指南與 v2 工程交接，完整工程驗收通過。 |

T7、T8 A–D Engineering 與 T9 A–D 已完成。Real Data Acceptance 待取得合格真實資料。

## 最新工程與本機驗收

- Research Gate 簡化：222 項 targeted tests 通過。隔離的 15 位模擬幼兒匯出僅用於測試 Real 程式分支，三次 `run-real.ps1` 通過；正式五折、六模型、70/70 次 Nested fit、168 筆配對區間，指定單一 XGBoost 完成 2/2 次 Final fit。Delivery 從預設 `approval.json` 交付 v2 並通過三種 CLI 向量重播。此為本機工程驗證，實收驗收仍待執行。

- Research Gate 簡化後完整 Automatic Regression：**728 collected / 728 passed / 0 failed / 0 errors / 0 skipped**，總耗時 595.28 s，Cleanup PASS；`data/report/automatic/20261207-213837/report.txt`。
- Research Gate 簡化後完整 Synthetic Unified Acceptance：**PASS**，140 人、1,400 筆，Full/Smoke Golden Fingerprints 相符，1,630/1,630 Nested fits、168 paired CI、v1/v2 replay、Research rejection、重現性及 Cleanup 通過；總耗時 2,942.79 s。`data/report/synthetic/20261207-222109-both-n140-seed42/report.txt`。以上本機報告可另存證據，不要求組員取得全部歷史輸出。
- T10 D 實作完成。Automatic `-Scope Experiment` 為 **48 passed，0 failed/errors/skipped**，Cleanup 通過。15 人 Synthetic Smoke 完成 90 次 Nested fit、168 筆配對 CI、6 次 Final fit、v1／v2 推論重播、輸出防護及 Cleanup 後重播。Real 腳本以明示 Fixture 驗證 Experiment 重用 T4/T5/T6、FinalTuning 與工程 Delivery。團隊確認 T10 基準：完整 Regression **725/725**、140 人 Full Nested **1,630/1,630 fits**、完整 Synthetic Unified Acceptance 通過。
- T10 C targeted tests **20 passed**，涵蓋六模型共用評估鍵、配對 bootstrap、Final Tuning 重現性、核准與證據變異拒絕、v2 自訂特徵重訓／重載／推論及 v1 相容性。工程交接使用 15 位 synthetic 幼兒與 2／2 折小型搜尋，正式研究仍為 Pending。
- T10 B targeted tests **52 passed**，涵蓋 A 設定、Nested CV 隔離、Outer Test 變異、搜尋重現與預算、六模型 OOF、重載、自訂欄序、Golden Fingerprints、Research Gate 與 T8/T9 v1 相容性。本次以 15 位 synthetic 幼兒執行 2／2 折小型驗證。Grid 為 48 次 fit（36 inner、12 outer），Random 每次 32 次 fit（20 inner、12 outer）。後續完整驗收見上述 T10 基準。
- T9 A–D Engineering 最終驗收通過。Automatic Regression Baseline 為 **677 passed，0 failed/errors/skipped**，Cleanup 通過。紀錄位於 `data/report/automatic/20261207-032101/`。
- Synthetic Full／Smoke（140 人、seed 42）各通過六模型推論、18 筆 CLI 重播、5 項拒絕案例、向量逐位元重現、Cleanup 與清理後獨立 IRT 推論。紀錄位於 `data/report/synthetic/20261207-032933-both-n140-seed42/`。

## 下一步與可重用輸入

- 推論端向交付人取得同 run 的 Bundle、匯出 receipt 與配對 vectors；repo 的舊 vectors 僅對應自己的模型版本。 [推論操作指南](INFERENCE_INTEGRATION_GUIDE.md)
- Research Gate 簡化後的完整回歸與 Synthetic Unified Acceptance 已通過。剩餘：實收 Real Data Acceptance、團隊研究決策與 TypeScript 遊戲整合。正式 run 保留完整資料與證據；跨電腦續跑尚未驗證，見 [Experiment Guide](EXPERIMENT_GUIDE.md)。
- 既有三階段支援合格 Real R1；實際選模、確認及實收 Bundle 須使用團隊授權的當前資料。Real Data Acceptance、正式研究統計政策、選模準則、正式參數範圍、XGBoost 全量輪數政策與部署格式仍待確認。T10 P2 尚待核准。
- 歷史 metadata fixture 隨 Git 提供。歷史手動檢查及工作目錄僅供重現當時結果；目前流程使用當次產物。舊版 35 場／350 筆不納入新版研究。

## 版本與尚待決策

Bank `prototype-0.5.0`、mock `mock-v4-nine-grid-bridge`、validation `m1-v2`、features `m2-v1`、training `t6-config-v5` / `t6-artifacts-v1`、evaluation `t7-config-v1` / `t7-artifacts-v1`，D 使用各模式 v2 run identity 與 `t7-report-v1`。歷史 v0.4.2/v4 各自綁定，不混版。

T10 A 的工程設定為 `t10-experiment-v1`，綁定既有 Baseline 設定與 `m2-v1`。預設使用 5／4 GroupKFold、Sequential Brier、seed 42 與每個特徵投影最多 24 組 Random Search 候選。 [實驗設定契約](DATA_SCHEMA.md#t10-checkpoint-a-實驗設定契約)

T10 B 使用 `t10-tuned-artifacts-v1` 保存通過 OOF 覆蓋與重載驗證的 Nested CV 結果。Full 範本按設定計算為 1,600 次 inner fit 與 30 次 outer refit。 [Tuned 產物契約](DATA_SCHEMA.md#t10-checkpoint-b-tuned-產物)

T10 C 交付 `t10-comparison-v1`、`t10-final-tuning-v1`、`t10-manual-approval-v1` 及 `t8-engineering-bundle-v2`。T9 沿用 v1 請求／回應介面，v2 vectors 另保存各模型有序投影。Research Refit 驗證當前合格 Real R1、六模型比較與人工確認子集。 [交接契約](DATA_SCHEMA.md#t10-checkpoint-c-比較核准與交接)

T8 A 的記憶體 refit 設定為 `t8-refit-v1`，綁定 T4 輸入及 T6 resolved config。XGBoost 工程輪數由呼叫端按模型明示，使用 profile 的輪數上限。

T8 B 的工程匯出格式為 `t8-engineering-bundle-v1`，Bundle 的模型版本由 manifest 內容及其逐檔 SHA-256 決定。

正式 cohort、資料疑義、主要指標、cold-start 研究目標、替代 IRT 候選與最終部署模型待團隊決議；無獨立參考測驗，不宣稱能力外部效度。詳見 [Research Decisions](RESEARCH_DECISIONS.md)。

## 歷史索引

<a id="m11-最終驗收"></a>
M1.1 最終驗收（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DEVELOPMENT_PROGRESS.md#m11-最終驗收`）：舊版真實匯出對帳，僅歷史用途。2026-12-03：40 場／400 筆，35 場／350 筆有效、5 場／50 筆隔離；有效作答 346 對、4 錯，錯答涉及 3 個 child groups。當時確認的 prototype-0.3.3 研究資料已退出新版正式研究。68 項 regression 通過。

<a id="m12-當前題庫相容性驗收"></a>
M1.2 當前題庫相容性驗收（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DEVELOPMENT_PROGRESS.md#m12-當前題庫相容性驗收`）。2026-12-03：prototype-0.4.1、m1-v2 的 140 人合成驗收 1,400 筆有效、791 對／609 錯、86 項測試通過；僅工程用途。其他 M2、M3、M3.1、T7 歷史指紋、逐折指標、測試與路徑均查 完整快照（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DEVELOPMENT_PROGRESS.md`）。歷史路徑可能已清理，不代表可用輸入。

## 更新方式

每個 checkpoint 完成時替換現行狀態與最新基準，簡記實際測試、決策、blocker 和下一步；必要的歷史證據可另存本機 milestone 文件或引用本機報告；團隊必要的驗收摘要、研究決策與契約須保留於 tracked 文件。不累加完整 logs、逐折表與重複指紋於此頁。
