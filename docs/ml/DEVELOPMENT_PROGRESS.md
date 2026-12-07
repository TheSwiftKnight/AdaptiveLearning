# Phase 2 開發進度與交接

> `archive/` 不納入 Git；本文提及的本機快照僅供歷史追溯，其他組員不必取得。需要歷史版本時可查 Git history。現行開發與驗收不依賴 archive。

截至 2026-12-07。操作見 [ML README](../../ml/README.md)，規格見 [實作計畫](IMPLEMENTATION_PLAN.md)。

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
| T10 D / M5 | Completed | CLI、三支既有驗收腳本、指南與 v2 工程交接。完整驗收待執行。 |

T7、T8 A–D Engineering 與 T9 A–D 已完成。Real Data Acceptance 待取得合格真實資料。

## 最新工程與本機驗收

- T10 D 實作完成。Automatic `-Scope Experiment` 為 **48 passed，0 failed/errors/skipped**，Cleanup 通過。15 人 Synthetic Smoke 完成 90 次 Nested fit、168 筆配對 CI、6 次 Final fit、v1／v2 推論重播、輸出防護及 Cleanup 後重播。Real 腳本以明示 Fixture 驗證 Experiment 重用 T4/T5/T6、FinalTuning 與工程 Delivery。完整 Regression 收集 **725 項**，尚未執行。140 人 Full Nested Search 與完整 Unified Acceptance 亦待執行。
- T10 C targeted tests **20 passed**，涵蓋六模型共用評估鍵、配對 bootstrap、Final Tuning 重現性、核准與證據變異拒絕、v2 自訂特徵重訓／重載／推論及 v1 相容性。工程交接使用 15 位 synthetic 幼兒與 2／2 折小型搜尋，正式研究仍為 Pending。
- T10 B targeted tests **52 passed**，涵蓋 A 設定、Nested CV 隔離、Outer Test 變異、搜尋重現與預算、六模型 OOF、重載、自訂欄序、Golden Fingerprints、Research Gate 與 T8/T9 v1 相容性。本次以 15 位 synthetic 幼兒執行 2／2 折小型驗證。Grid 為 48 次 fit（36 inner、12 outer），Random 每次 32 次 fit（20 inner、12 outer）。完整 Nested Search 和 677 項基準回歸排在適用 checkpoint。
- T9 A–D Engineering 最終驗收通過。Automatic Regression Baseline 為 **677 passed，0 failed/errors/skipped**，Cleanup 通過。紀錄位於 `data/report/automatic/20261207-032101/`。
- Synthetic Full／Smoke（140 人、seed 42）各通過六模型推論、18 筆 CLI 重播、5 項拒絕案例、向量逐位元重現、Cleanup 與清理後獨立 IRT 推論。紀錄位於 `data/report/synthetic/20261207-032933-both-n140-seed42/`。

## 下一步與可重用輸入

- 使用最終驗收目錄內同一 budget 的 Engineering Bundle、`logs/Refit-<budget>.log` 與 `inference-vectors-<budget>.json`。Guide 範例對應 T9 Full，repo 的 `data/synthetic/t9_inference_vectors.json` 對應 T8 Full。 [推論操作指南](INFERENCE_INTEGRATION_GUIDE.md)
- 逐一比對 T8 與 T9 的 Full、Smoke，模型檔雜湊及特徵資料指紋均相同。兩次 run 的來源路徑不同，T4 的 `feature_report.json` 記錄了不同的上游檔案雜湊。其原始檔 SHA-256 納入 manifest，因此產生不同的 `model_version`。
- 依 [Experiment Guide](EXPERIMENT_GUIDE.md#完整驗收) 執行完整 Regression、140 人 Full Nested Search 與 Unified Acceptance。TypeScript 移植為 Pending。
- 正式選模與 Research Bundle 保留 Pending，待完整合格的當前真實 R1 資料及團隊核准。Real Data Acceptance、正式研究統計政策、選模準則、正式參數範圍、XGBoost 全量輪數政策與部署格式仍待確認。T10 P2 尚待核准。
- 選用本機完整現行工程 bundle（不保證其他組員持有）：`data/processed/t7 unified synthetic verified`（保留 T4、T5、Full/Smoke T6）；先驗配對與來源，再使用。兩組 manifest 各 68 檔已核對 SHA-256。若不存在，使用新版 Synthetic script 不加 Cleanup 重建（見 ML README），不要求取得本機歷史目錄。
- 歷史 v0.4.2 的 metadata fixture、`data/processed/synthetic/manual_test_v042_140`、原 M3.1 manual 與 historical model 仍保留；需要歷史相容性才查 archive。歷史 35 場/350 筆退出新版正式研究。

## 版本與尚待決策

Bank `prototype-0.5.0`、mock `mock-v4-nine-grid-bridge`、validation `m1-v2`、features `m2-v1`、training `t6-config-v5` / `t6-artifacts-v1`、evaluation `t7-config-v1` / `t7-artifacts-v1`，D 使用各模式 v2 run identity 與 `t7-report-v1`。歷史 v0.4.2/v4 各自綁定，不混版。

T10 A 的工程設定為 `t10-experiment-v1`，綁定既有 Baseline 設定與 `m2-v1`。預設使用 5／4 GroupKFold、Sequential Brier、seed 42 與每個特徵投影最多 24 組 Random Search 候選。 [實驗設定契約](DATA_SCHEMA.md#t10-checkpoint-a-實驗設定契約)

T10 B 使用 `t10-tuned-artifacts-v1` 保存通過 OOF 覆蓋與重載驗證的 Nested CV 結果。Full 範本按設定計算為 1,600 次 inner fit 與 30 次 outer refit。 [Tuned 產物契約](DATA_SCHEMA.md#t10-checkpoint-b-tuned-產物)

T10 C 交付 `t10-comparison-v1`、`t10-final-tuning-v1`、`t10-manual-approval-v1` 及 `t8-engineering-bundle-v2`。T9 沿用 v1 請求／回應介面，v2 vectors 另保存各模型有序投影。正式 Research Refit 仍受既有資格及政策限制。 [交接契約](DATA_SCHEMA.md#t10-checkpoint-c-比較核准與交接)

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
