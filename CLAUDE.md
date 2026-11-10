# CLAUDE.md

共同規則（檔案結構、Git 流程、Firebase、隱私、ML 規範）都在 AGENTS.md，這裡直接引用：

@AGENTS.md

需求與設計細節見 @SPEC.md

## Claude Code 專用補充
- 開始實作新功能前，先確認不在 `main` 上：`git branch --show-current`。如果在 `main`，先建立 `feat/...` branch。
- 只有在使用者要求時才 commit 或 push。
- 不要讀取、印出或修改 `.env*`、service account 金鑰檔。需要 Firebase 設定時，請使用者自行填寫 `.env`。
- 不要執行 `firebase deploy`，除非使用者明確要求，並且已經確認目標專案（`firebase use`）。
- 跑測試或試驗 Firestore 時，用 Emulator，不要連 prod。
- 做 ML 評估時，圖表輸出到 `reports/figures/`，數值結果附上 CI。
- 回覆使用者時用繁體中文，技術名詞可以保留英文。
