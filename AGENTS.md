# AGENTS.md

給所有在這個 repo 工作的 AI coding agent（Claude Code、Codex、Cursor…）和人類開發者共同遵守的規則。
專案要做什麼、需求有哪些，以 [SPEC.md](SPEC.md) 為準。**開始寫功能前先讀 SPEC.md。**

## 專案摘要
幼兒在平板上玩的 3／9 宮格圖形選擇語音遊戲（第 0–6 關，每個 session 10 題），加上 IRT 能力估計和適性選題。
- `web/`：前端（Vite + TypeScript），分**測試版**和**正式版**，部署到 Firebase Hosting
- `content/`：題庫和正解（`question_bank.json`）、語音檔。題庫是題目的**唯一來源**，跟著前端一起部署
- `ml/`：Python，負責離線分析、IRT 校準、預測模型與評估
- Firebase：**Hosting + Realtime Database**，只用免費的 Spark 方案。**不用 Authentication、Firestore、Storage、Cloud Functions**

## 建議檔案結構
```
AdaptiveLearning/
├── AGENTS.md / CLAUDE.md / SPEC.md / README.md
├── .gitignore
├── firebase.json            # Hosting + Realtime Database + Emulators 設定
├── .firebaserc              # 專案別名（dev / prod）
├── database.rules.json      # RTDB security rules（只能新增、不能讀取或修改）
├── docs/                    # 提案、設計文件、會議紀錄
├── content/
│   ├── question_bank.json   # 題目 + 選項特徵 + 正解（改動要開 PR，並經幼教系確認）
│   └── audio/               # 預先錄好的語音指令
├── web/
│   ├── .env.example         # VITE_FIREBASE_* 範本（真正的 .env 不進 git）
│   ├── src/
│   │   ├── setup/           # 施測者設定畫面（child_id、月齡、Round、條件）
│   │   ├── tutorial/        # 操作教學 + 第零關
│   │   ├── game/            # 3/9 宮格、SVG 圖形、語音播放、反應時間計算
│   │   ├── session/         # 暫存作答、作廢（長按）、完成後上傳、失敗重送
│   │   ├── adaptive/        # θ 更新（EAP）＋ 選題，純函式、不碰 Firebase
│   │   ├── firebase/        # 初始化、RTDB 寫入封裝（測試版要停用）
│   │   └── types/           # 和 SPEC §5 對應的資料型別
│   ├── scripts/validate-bank.ts
│   └── tests/
├── ml/
│   ├── pyproject.toml
│   ├── src/adaptive_ml/
│   │   ├── data/            # 讀取匯出資料、攤平成一列一筆作答、切分（GroupKFold by child）
│   │   ├── features/
│   │   ├── models/          # baseline / logreg / irt / rf / xgb
│   │   ├── cat/             # EAP、選題、模擬 CAT（Python 參考實作）
│   │   └── evaluation/      # brier / logloss / auc / ECE / calibration plot
│   ├── notebooks/           # 探索用，正式邏輯要搬到 src/
│   ├── scripts/             # export_rtdb.py、train.py、evaluate.py
│   └── tests/
├── data/                    # 不進 git（除了 synthetic/）
│   ├── raw/                 # RTDB 匯出的 JSON
│   ├── processed/
│   └── synthetic/           # 模擬資料，可以進 git
├── models/                  # 凍結的題目參數，例如 item_params_v1.json（前端會讀）
└── reports/figures/         # calibration graph 等圖表
```

## Git 工作流程
- `main` 永遠保持可部署、可執行。**不要直接 commit 到 `main`。**
- 每個新功能或修正都開新 branch：
  - `feat/<簡述>`：新功能，例如 `feat/eap-theta-update`
  - `fix/<簡述>`：修 bug
  - `exp/<簡述>`：ML 實驗或 notebook
  - `docs/<簡述>`：文件
  - `content/<簡述>`：題庫或語音
- 用 PR 合回 `main`，至少要有一位組員 review。改到題庫的 PR 還要經過幼教系確認。
- Commit message 用 Conventional Commits：`feat: ...`、`fix: ...`、`docs: ...`、`exp: ...`、`content: ...`。
- 改到資料 schema（SPEC §5）時，要在同一個 PR 一起更新 SPEC.md、`web/src/types/`、`database.rules.json`。

## Firebase 設定注意事項
- **絕對不要 commit**：service account 金鑰（`*serviceAccount*.json`、`*-firebase-adminsdk-*.json`）、`.env.local`、`.env.production`。這些都已經列在 `.gitignore`。
- 前端的 Firebase web config（`apiKey`、`databaseURL` 等）放在 `web/.env.local`（開發）和 `web/.env.production`（正式 build），repo 只放 `.env.example` 範本。
- **沒有 Authentication，所以安全完全靠 `database.rules.json`**：
  - 根節點 `.read` 和 `.write` 都設成 `false`。
  - `sessions` 和 `children` 只允許「新增」：`!data.exists()`。
  - 用 `.validate` 檢查必要欄位和型別。
  - 絕對不要寫成 `".read": true` 或 `".write": true`。
- 分 `dev`（`shape-hunt-dev`）和 `prod`（`shape-hunt-prod`）兩個 Firebase 專案（`.firebaserc` 設別名），兩個都在免費 Spark 方案內。
  - 開發時 `npm run dev` 連 dev 資料庫（讀 `web/.env.local`）。
  - `npm run build` 自動連 prod 資料庫（讀 `web/.env.production`）。
  - 本機也可選擇用 Emulator（`firebase emulators:start --only database`，並設 `VITE_USE_EMULATOR=true`），完全不需要 dev 專案。
- 部署前先確認目標專案：`firebase use` 看目前是哪個專案，再執行 `firebase deploy`。
- 不要加入需要 Blaze 付費方案的服務，例如 Cloud Functions 或新建的 Storage bucket。

## 前端規則
- **測試版不能寫入資料庫**：寫入函式在測試版要直接 no-op，不能只是把資料寫到另一個路徑。
- 正式版在 session **10 題全部完成後才一次上傳**。作答過程中只暫存在記憶體和 `localStorage`。
- 作廢（左上角長按 3 秒並確認）或中途離開時，**丟棄暫存資料、不上傳**。
- 反應時間從音檔的 `ended` 事件開始算，語音播放時選項要鎖住。

## 資料與隱私
- 資料庫只存匿名 `child_id` 和月齡，**不存姓名、生日、照片、錄音**。
- `data/raw/`、`data/processed/` 不進 git。範例資料只能用 `data/synthetic/`。
- 題目和正解只改 `content/question_bank.json`。改完要跑 `npm run validate:bank` 檢查。
- Round 2 開始後，題庫和 `models/` 裡的參數凍結，不能修改。

## ML 規範
- 切分一律以 **`child_id` 分組**，避免同一個孩子同時出現在 train 和 test。
- 特徵只能用該題**之前**的作答（不能 look-ahead）。
- 第零關（練習題）不進入 IRT 和評估。
- IRT 要用固定猜測參數 `c = 1/n_options`（見 SPEC §6）。
- `web/src/adaptive/`（TS）和 `ml/src/adaptive_ml/cat/`（Python）必須算出相同結果，要有 parity test（同一組輸入，θ 和 SE 的誤差 < 1e-6）。
- 固定 random seed，評估結果要附不確定性（CI 或 fold 標準差）。

## 常用指令
```bash
# 前端
cd web
npm ci
npm run dev            # 正式版（連 shape-hunt-dev，讀 .env.local）
npm run dev:test       # 測試版（不寫 DB）
npm run validate:bank
npm run test
npm run build          # 正式版 build（連 shape-hunt-prod，讀 .env.production）
npm run build:test     # 測試版 build

# Firebase
firebase use dev
firebase deploy --only database          # 部署 Security Rules 到 dev
firebase use prod
firebase deploy --only hosting,database  # 部署前端 + Security Rules 到 prod

# （選用）本機 Emulator，不需要 dev 專案
firebase emulators:start --only database
# 並在 web/.env.local 設 VITE_USE_EMULATOR=true

# ML
cd ml && pip install -e ".[dev]"
python scripts/export_rtdb.py --out ../data/raw/
pytest
python scripts/evaluate.py --model irt_guess
```

## Agent 行為準則
- 一次只改跟任務有關的檔案，不要順手重構無關的程式碼。
- 新增需求或改變設計時，先更新 SPEC.md 再寫程式。
- 不確定幼教相關的決定（題目、施測流程、metric 定義）時，標記 `[TBD]` 並詢問，不要自己假設。

## ML README Maintenance Rules

- `ml/README.md` 是目前版本的操作手冊。只有任務明確授權時才能修改，且只更新與該任務直接相關的既有內容。
- 主章節、子章節、順序、表格欄位及用途由使用者指定。新增、刪除、重新命名、重排章節或調整結構前，須取得使用者明確批准，包括為 T7、T8 新增操作小節。
- Development Status 只保留任務與 Checkpoint 表。直接替換現有 Status，限用 Completed、In Progress、Pending。
- 新增程式檔案時，只在 File Structure 的既有目錄樹補上對應項目及一句用途。
- Usage & Acceptance 說明目的、前提、PowerShell 指令與預期結果。以最新 Regression Baseline 取代舊值；模型數量變動時，直接替換 Expected Counts。
- T6 後續 Checkpoint 沿用 3.7，只更新可用模型、訓練指令、預期數量、模型專屬核對及仍適用的未實作模型防護測試。共用訓練驗收流程只保留一份。
- Version Information 只替換對應的 Version Value。歷史狀態、測試基準與驗收結果均不累加於 README。
- 歷史驗收、Commit History、開發問題與解決過程記在 `docs/ml/DEVELOPMENT_PROGRESS.md`；研究設計與 Hyperparameters 記在 `docs/ml/RESEARCH_DECISIONS.md`；相容性分析記在 `docs/ml/AUDIT_REPORT.md`；詳細資料格式記在 `docs/ml/DATA_SCHEMA.md`。
- 不得將 Implementation Report 附加至 README，也不得在 README 寫入給 Codex 的開發或維護指示。
