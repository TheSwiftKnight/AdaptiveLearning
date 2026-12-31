# ML 稽核：現行風險與歷史索引

> `archive/` 不納入 Git；本文提及的本機快照僅供歷史追溯，其他組員不必取得。需要歷史版本時可查 Git history。現行開發與驗收不依賴 archive。

Private repository 交付審查以 `a71ffc3` 及 `chore/final-repository-cleanup` 工作區為準。沿用前次驗收。現行狀態見 [Development Progress](DEVELOPMENT_PROGRESS.md)。

## 去識別化檢查與待確認事項

- `round1_data.json` 與 `data/real/round1.json` 完全相同，390 筆作答未見姓名、生日、電話、地址、電子郵件或施測者欄位。6 碼幼兒代號及 32 碼場次鍵仍可連結登記表，並保留毫秒級時間。
- 39 場中有 31 場的月齡加裝置組合只出現一次，配合時間及作答序列有重新識別風險。團隊須確認是否允許追蹤這些欄位。原始 JSON 保持不變。
- `round2_data.json` 含 30 組 A／B 場次，同樣保留原始代碼、時間及裝置字串，與 Round 1 的代碼集合互斥。30 場 B 使用同一凍結版本及 0.92 目標。收案及追蹤範圍須由團隊確認。
- 合成資料與實收資料的幼兒及場次鍵互斥，但 7 種合成裝置字串均見於真實快照。`provenance.csv` 連結個案與來源，混合資料的 `provenance.json` 另含重編對照。
- 以下 43 個檔案已受 Git 追蹤，授權狀態待團隊確認。除 `provenance.csv` 外，路徑相對於 `data/report/real/r1-01/`。

| 類型 | 數量 | 檔案 |
|---|---:|---|
| 來源對照 | 1 | 根目錄 `provenance.csv` |
| 含原始代碼 | 33 | `experiment/raw/`、`experiment/clean/*.jsonl`（空白警示檔除外）、`experiment/features/features.jsonl`、`experiment/folds/*_folds.jsonl`、`experiment/experiment/tuned/inner_splits/`、兩組 `oof_predictions.jsonl`、兩組 `cold_start_predictions.jsonl` 與 `entity_summaries.jsonl`、`final-tuning/final/assignments.json` |
| 含核准資訊 | 2 | `final-tuning/approval.json` 和 `delivery/v2-bundle/refit_config.json` |
| 含本機帳號路徑 | 7 | 三階段的 `report.txt`、兩份 `logs/Environment.log`、`experiment/experiment-inputs.json` 與 `experiment/clean/quality_report.json` |

## 相容性與信任邊界

- v0.5.0 九格正式題、三 anchor；v0.4.2 依固定快照獨立回歸，不混用 dataset/split/model。數值收斂 A1 已解決 v5 外折 3 問題；詳見歷史進度。
- 平台 rule-based predictor 與六個研究比較模型獨立；舊 XGBoost baseline 僅歷史參考。前端 mock IRT 非正式校準參數。
- T7 即使選模型子集仍驗整份 T6 run；SHA-256/語意指紋核對完整性，但若 manifest 與產物一同替換，無外部信任錨點不能認證來源。只載入可信本機模型。
- 前次完整本機稽核核對 330 個綁定檔案，其中兩個配對 CSV 需按原始換行核對。完整續跑須使用授權的原始 run。
- 歷史調參指紋以 `2e65ed0e` 開頭，遊戲 v3 核准與 receipt 均為 `df7c06a7` 開頭。跨平台核對另有指紋。詳見 [調參報告](FINAL_TUNING_REPORT.md)。
- 本次驗證 ZIP 清單、核准、v3 Joblib 重載及 15 筆向量。混合資料的特徵與 schema 雜湊一致，重建的 feature_report.json 原始雜湊不同。700 筆 sklearn 與 JSON 預測最大差 2.22e-16。詳見 [模型交接](FINAL_MODEL_HANDOFF.md)。
