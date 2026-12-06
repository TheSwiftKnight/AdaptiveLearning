# Phase 2 開發進度與交接

> `archive/` 不納入 Git；本文提及的本機快照僅供歷史追溯，其他組員不必取得。需要歷史版本時可查 Git history。現行開發與驗收不依賴 archive。

截至 2026-12-06。操作見 [ML README](../../ml/README.md)，規格見 [實作計畫](IMPLEMENTATION_PLAN.md)。

| 任務 | 狀態 | 交付 |
|---|---|---|
| T1–T3 / M1 | Completed | 本機 JSON ingestion、synthetic、m1-v2 validation |
| T4–T5 / M2、M2.1 | Completed | m2-v1 10/15 欄、共享 GroupKFold |
| T6 / M3 | Completed | 六模型、各折訓練及重載、OOF |
| M3.1 | Completed | v0.5.0 相容性、IRT v5 收斂、歷史 v4、parity |
| T7 A+B | Completed | Sequential OOF、七指標、十組配對、校準表及工程驗收 |
| T7 C | Completed | 固定前綴預測、分層指標、CLI 模式與產物驗證 |
| T7 D | Completed | 幼兒層級 bootstrap、配對與校準區間、離線 HTML／CSV／SVG，完整工程驗收通過 |
| T8–T9 / M4 | Pending | 重訓與凍結匯出機制、Python inference 參考實作與整合指南 |
| T10 / M5 | Pending | Experiment Guide、Config／CLI 實驗操作與端到端驗收 |

T7 Overall: Completed（Engineering）。M4/M5 未完成。正式研究仍 Pending Team Decisions；Real Data Acceptance: Pending Real Data。

## 最新工程與本機驗收

- Automatic 完整回歸：**576 passed，0 failed/errors/skipped**（568.76 秒）；依賴檢查及 Cleanup 通過。
- Synthetic Unified Acceptance（Full／Smoke，140 人、seed 42）：**PASS**（594.13 秒）。T4／T5／T6 golden fingerprints 維持原值；各 budget 含六模型、五折、30 份 fold model、8,400 Sequential OOF、12,600 Cold-start predictions、2,268 筆 Cold-start 指標、574 筆 pooled／配對區間及 481 筆校準區間。標準六模型報表各含 7 CSV、21 SVG、1 HTML；Full／Smoke bootstrap 分別為 1,000／50 次。
- 獨立產物驗證、模型子集、八項預期拒絕、Git checks 與 Cleanup 均通過；Full／Smoke 沿用各自 T4–T6 產物重跑，canonical 表、bootstrap 區間及離線報表逐位元組一致。合成資料僅供工程驗收，Research Gate 持續生效。
- 本機驗收證據（evidence_only）：`data/report/automatic/20261206-170747/`、`data/report/synthetic/20261206-172019-both-n140-seed42/`；已清理可重建的訓練產物，不可直接用於模型重載。

## 下一步與可重用輸入

- 下一步為 T8：先建置重訓與模型匯出機制；正式模型待團隊實驗與選模後，以完整合格資料重訓及凍結。Real Data Acceptance、正式研究統計政策、選模準則、合法參數範圍與部署格式仍待確認；T10 P2 尚未批准。
- 選用本機完整現行工程 bundle（不保證其他組員持有）：`data/processed/t7 unified synthetic verified`（保留 T4、T5、Full/Smoke T6）；先驗配對與來源，再使用。兩組 manifest 各 68 檔已核對 SHA-256。若不存在，使用新版 Synthetic script 不加 Cleanup 重建（見 ML README），不要求取得本機歷史目錄。
- 歷史 v0.4.2 的 metadata fixture、`data/processed/synthetic/manual_test_v042_140`、原 M3.1 manual 與 historical model 仍保留；需要歷史相容性才查 archive。歷史 35 場/350 筆退出新版正式研究。

## 版本與尚待決策

Bank `prototype-0.5.0`、mock `mock-v4-nine-grid-bridge`、validation `m1-v2`、features `m2-v1`、training `t6-config-v5` / `t6-artifacts-v1`、evaluation `t7-config-v1` / `t7-artifacts-v1`，D 使用各模式 v2 run identity 與 `t7-report-v1`。歷史 v0.4.2/v4 各自綁定，不混版。

正式 cohort、資料疑義、主要指標、cold-start 研究目標、替代 IRT 候選與最終部署模型待團隊決議；無獨立參考測驗，不宣稱能力外部效度。詳見 [Research Decisions](RESEARCH_DECISIONS.md)。

## 歷史索引

<a id="m11-最終驗收"></a>
M1.1 最終驗收（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DEVELOPMENT_PROGRESS.md#m11-最終驗收`）：舊版真實匯出對帳，僅歷史用途。2026-12-03：40 場／400 筆，35 場／350 筆有效、5 場／50 筆隔離；有效作答 346 對、4 錯，錯答涉及 3 個 child groups。當時確認的 prototype-0.3.3 研究資料已退出新版正式研究。68 項 regression 通過。

<a id="m12-當前題庫相容性驗收"></a>
M1.2 當前題庫相容性驗收（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DEVELOPMENT_PROGRESS.md#m12-當前題庫相容性驗收`）。2026-12-03：prototype-0.4.1、m1-v2 的 140 人合成驗收 1,400 筆有效、791 對／609 錯、86 項測試通過；僅工程用途。其他 M2、M3、M3.1、T7 歷史指紋、逐折指標、測試與路徑均查 完整快照（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DEVELOPMENT_PROGRESS.md`）。歷史路徑可能已清理，不代表可用輸入。

## 更新方式

每個 checkpoint 完成時替換現行狀態與最新基準，簡記實際測試、決策、blocker 和下一步；必要的歷史證據可另存本機 milestone 文件或引用本機報告；團隊必要的驗收摘要、研究決策與契約須保留於 tracked 文件。不累加完整 logs、逐折表與重複指紋於此頁。
