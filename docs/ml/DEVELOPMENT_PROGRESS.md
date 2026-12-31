# Phase 2 開發進度與交接

> `archive/` 不納入 Git；本文提及的本機快照僅供歷史追溯，其他組員不必取得。需要歷史版本時可查 Git history。現行開發與驗收不依賴 archive。

目前交付為 prototype-0.5.0 與凍結 LR。操作見 [ML README](../../ml/README.md)，結果見 [調參報告](FINAL_TUNING_REPORT.md)。早期工程驗收與整合紀錄可查 Git 歷史。

## 現行交付

- Round 1 六模型比較使用 22 位幼兒、220 筆，完成 1,630 次 Nested fits。LR 單獨調參後，以 22 real + 48 synthetic 的 700 筆資料重訓。遊戲載入 v3 的 JSON，條件 B 以 92% 為目標。
- 正式版設定頁開放 Round 2，A 使用固定題組。測試版支援兩輪，另有 [LR 試玩及診斷](../game/LR_INTEGRATION.md)。
- 2026-12-13 的正式 Firebase 驗證為合成場次，須從研究資料排除。線上部署狀態另行核對。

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

實收比較及混合重訓已完成。v3 受控套件已驗證並放置於既有交付目錄。

## 最新工程與本機驗收

- 最近完整 Python 回歸 753 項，737 通過、0 失敗、16 跳過。另於 Windows 補測 16 項通過。140 人 Synthetic Full 工程驗收完成 1,630 次 Nested fits。
- 前次隔離副本驗收通過前端 29 項、兩種建置、題庫與音檔檢查及 ML 定向 45 項。
- 最終交付驗證通過 70 份檔案雜湊、CPython 3.13.7 Bundle 重載、15 欄模型匯出與 15 筆推論比對。700 筆機率最大差 2.22e-16，前端 LR 測試 8 項通過。

## 下一步與可重用輸入

- 遊戲 JSON 可直接重播。Python 重載需受控交付包，見 [模型交接](FINAL_MODEL_HANDOFF.md)。
- 本機 `round2_data.json` 有 30 組 A／B 場次，B 的模型版本及目標均相符。待加入 `docs/final-report.pdf`，Repo 無法獨立重現 Round 2 研究結果。
- 交付前確認既有快照與 43 個待授權檔案的存取範圍。詳見 [稽核報告](AUDIT_REPORT.md)。

## 版本與尚待決策

Bank `prototype-0.5.0`、mock `mock-v4-nine-grid-bridge`、validation `m1-v2`、features `m2-v1`、training `t6-config-v5` / `t6-artifacts-v1`、evaluation `t7-config-v1` / `t7-artifacts-v1`，D 使用各模式 v2 run identity 與 `t7-report-v1`。歷史 v0.4.2/v4 各自綁定，不混版。

T10 A 的工程設定為 `t10-experiment-v1`，綁定既有 Baseline 設定與 `m2-v1`。預設使用 5／4 GroupKFold、Sequential Brier、seed 42 與每個特徵投影最多 24 組 Random Search 候選。 [實驗設定契約](DATA_SCHEMA.md#t10-checkpoint-a-實驗設定契約)

T10 B 使用 `t10-tuned-artifacts-v1` 保存通過 OOF 覆蓋與重載驗證的 Nested CV 結果。Full 範本按設定計算為 1,600 次 inner fit 與 30 次 outer refit。 [Tuned 產物契約](DATA_SCHEMA.md#t10-checkpoint-b-tuned-產物)

T10 C 交付 `t10-comparison-v1`、`t10-final-tuning-v1`、`t10-manual-approval-v1` 及 `t8-engineering-bundle-v2`。T9 沿用 v1 請求／回應介面，v2 vectors 另保存各模型有序投影。Research Refit 驗證當前合格 Real R1、六模型比較與人工確認子集。 [交接契約](DATA_SCHEMA.md#t10-checkpoint-c-比較核准與交接)

T8 A 的記憶體 refit 設定為 `t8-refit-v1`，綁定 T4 輸入及 T6 resolved config。XGBoost 工程輪數由呼叫端按模型明示，使用 profile 的輪數上限。

T8 B 的工程匯出格式為 `t8-engineering-bundle-v1`，Bundle 的模型版本由 manifest 內容及其逐檔 SHA-256 決定。

遊戲 LR 的 v3 交付已定。Round 2 分析、收案範圍及資料疑義見 [Research Decisions](RESEARCH_DECISIONS.md)。

## 歷史索引

<a id="m11-最終驗收"></a>

M1.1 歷史驗收為 prototype-0.3.3 的 40 場／400 筆，35 場有效、5 場隔離。v0.3.3 與 v0.4.2 僅作相容性參考。早期驗收詳見 Git 歷史與受控封存。

## 更新方式

每個 checkpoint 完成時替換現行狀態與最新基準，簡記實際測試、決策、blocker 和下一步；必要的歷史證據可另存本機 milestone 文件或引用本機報告；團隊必要的驗收摘要、研究決策與契約須保留於 tracked 文件。不累加完整 logs、逐折表與重複指紋於此頁。
