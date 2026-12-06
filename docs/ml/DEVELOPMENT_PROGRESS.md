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
| T7 D | Pending | 幼兒群集 bootstrap、CI、HTML |
| T8–T9 / M4 | Pending | 選模後 refit/export、共同 inference |
| T10 / M5 | Pending | CLI 整合與端到端驗收 |

T7 Overall: In Progress。M4/M5 未完成。正式研究仍 Pending Team Decisions；Real Data Acceptance: Pending Real Data。

## 最新工程與本機驗收

- T7 Checkpoint C 本機最終驗收已通過（2026-12-06）；Checkpoint A–C Completed，D Pending。
- Regression Baseline：Automatic **572 passed，0 failed/errors/skipped**。驗收紀錄：`data/report/automatic/20261206-160301`。
- Synthetic Full／Smoke 各輸出 **8,400 Sequential** 與 **12,600 Cold-start Predictions**；T4／T5／T6 golden fingerprints 不變，兩種評估重跑逐檔一致，八項防護及 Cleanup 通過。驗收紀錄：`data/report/synthetic/20261206-160803-both-n140-seed42`。

## 下一步與可重用輸入

- T7 D 接續幼兒群集 paired bootstrap、CI 與 HTML。正式研究統計政策待團隊決議。
- 選用本機完整現行工程 bundle（不保證其他組員持有）：`data/processed/t7 unified synthetic verified`（保留 T4、T5、Full/Smoke T6）；先驗配對與來源，再使用。兩組 manifest 各 68 檔已核對 SHA-256。若不存在，使用新版 Synthetic script 不加 Cleanup 重建（見 ML README），不要求取得本機歷史目錄。
- 歷史 v0.4.2 的 metadata fixture、`data/processed/synthetic/manual_test_v042_140`、原 M3.1 manual 與 historical model 仍保留；需要歷史相容性才查 archive。歷史 35 場/350 筆退出新版正式研究。

## 版本與尚待決策

Bank `prototype-0.5.0`、mock `mock-v4-nine-grid-bridge`、validation `m1-v2`、features `m2-v1`、training `t6-config-v5` / `t6-artifacts-v1`、evaluation `t7-config-v1` / `t7-artifacts-v1`。歷史 v0.4.2/v4 各自綁定，不混版。

正式 cohort、資料疑義、主要指標、cold-start 研究目標、替代 IRT 候選與最終部署模型待團隊決議；無獨立參考測驗，不宣稱能力外部效度。詳見 [Research Decisions](RESEARCH_DECISIONS.md)。

## 歷史索引

<a id="m11-最終驗收"></a>
M1.1 最終驗收（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DEVELOPMENT_PROGRESS.md#m11-最終驗收`）：舊版真實匯出對帳，僅歷史用途。2026-12-03：40 場／400 筆，35 場／350 筆有效、5 場／50 筆隔離；有效作答 346 對、4 錯，錯答涉及 3 個 child groups。當時確認的 prototype-0.3.3 研究資料已退出新版正式研究。68 項 regression 通過。

<a id="m12-當前題庫相容性驗收"></a>
M1.2 當前題庫相容性驗收（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DEVELOPMENT_PROGRESS.md#m12-當前題庫相容性驗收`）。2026-12-03：prototype-0.4.1、m1-v2 的 140 人合成驗收 1,400 筆有效、791 對／609 錯、86 項測試通過；僅工程用途。其他 M2、M3、M3.1、T7 歷史指紋、逐折指標、測試與路徑均查 完整快照（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DEVELOPMENT_PROGRESS.md`）。歷史路徑可能已清理，不代表可用輸入。

## 更新方式

每個 checkpoint 完成時替換現行狀態與最新基準，簡記實際測試、決策、blocker 和下一步；必要的歷史證據可另存本機 milestone 文件或引用本機報告；團隊必要的驗收摘要、研究決策與契約須保留於 tracked 文件。不累加完整 logs、逐折表與重複指紋於此頁。
