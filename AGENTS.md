# AGENTS.md

給所有在這個 repo 工作的 AI coding agent（Claude Code、Codex、Cursor…）和人類開發者共同遵守的規則。
專案要做什麼、需求有哪些，以 [SPEC.md](SPEC.md) 為準。**開始寫功能前先讀 SPEC.md 的相關需求章節。** ML 已核准方法與待決事項見 [RESEARCH_DECISIONS.md](docs/ml/RESEARCH_DECISIONS.md)；文件衝突不得自行裁決。`AGENTS_LEGACY.md` 為歷史參考文件，不具現行指令效力。

## 專案摘要
幼兒在平板上玩的九宮格圖形選擇語音遊戲（第 0 關單格練習、第 1–5 關正式題，每個 session 10 題）。Round 2 B 使用凍結 LR 選題，IRT 用於離線分析。
- `web/`：前端（Vite + TypeScript），分**測試版**和**正式版**，部署到 Firebase Hosting 或 Vercel
- `content/`：題庫和正解（`question_bank.json`）、語音檔。題庫是題目的**唯一來源**，跟著前端一起部署
- `ml/`：Python，負責離線分析、IRT 校準、預測模型與評估
- Firebase：**Hosting + Realtime Database**，只用免費的 Spark 方案。**不用 Authentication、Firestore、Storage、Cloud Functions**
- `docs/google-sheets/`：正式版施測登記用 Apps Script。操作見 [根 README](README.md)。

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
│   ├── .env.example         # VITE_FIREBASE_* 範本，根目錄亦可設定
│   ├── src/
│   │   ├── setup/           # 施測設定及 question-plans.json
│   │   ├── tutorial/        # 操作教學 + 第零關
│   │   ├── game/            # 九宮格、SVG 圖形、語音播放、反應時間計算
│   │   ├── session/         # 暫存作答、作廢（長按）、完成後上傳、失敗重送
│   │   ├── adaptive/        # LR 推論與選題、診斷、EAP 參考實作
│   │   └── types/           # 和 SPEC §5 對應的資料型別
│   ├── scripts/validate-bank.ts
│   └── tests/
├── ml/
│   ├── pyproject.toml
│   ├── src/adaptive_ml/
│   │   ├── data/            # 讀取匯出資料、攤平成一列一筆作答、切分（GroupKFold by child）
│   │   ├── features/
│   │   ├── models/          # baseline / logreg / irt / rf / xgb
│   │   ├── evaluation/      # brier / logloss / auc / ECE / calibration plot
│   │   ├── experiments/     # Nested CV、調參與核准
│   │   └── delivery/        # Bundle、LR 匯出及推論
│   ├── scripts/             # 驗收腳本、調參、重訓與交付
│   └── tests/
├── data/
│   ├── generator.py         # SDV 合成資料
│   ├── real/                # 授權原始匯出
│   ├── report/              # Round 1 比較、折模型與交付證據
│   ├── processed/           # 混合資料摘要與本機中間檔
│   └── synthetic/           # 公開測例
└── models/                  # game-lr.json 與歷史基準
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
  - 開發時 `npm run dev` 使用本機 RTDB Emulator；環境設定依根 README。
  - `npm run build` 自動連 prod 資料庫（讀 `web/.env.production`）。
  - 本機 Emulator 使用 `firebase emulators:start --project demo-shape-hunt --only database`，不需要連線至實際 dev 資料庫。
- 部署前先確認目標專案：`firebase use` 看目前是哪個專案，取得部署授權後才執行 `firebase deploy`。
- 不要加入需要 Blaze 付費方案的服務，例如 Cloud Functions 或新建的 Storage bucket。

## 前端規則
- **測試版不能寫入資料庫**：寫入函式在測試版要直接 no-op，不能只是把資料寫到另一個路徑。
- 正式版在 session **10 題全部完成後才一次上傳**。作答過程中只暫存在記憶體和 `localStorage`。
- `npm run build` 讀取 production 環境設定，`web/` 優先於根目錄。確認 `VITE_USE_EMULATOR=false` 及 prod 目標後才使用正式資料庫。
- 反應時間從音檔的 `ended` 事件開始算，語音播放時選項要鎖住。

## 資料與隱私
- 資料庫只存匿名 `child_id` 和月齡，**不存姓名、生日、照片、錄音**。
- Private repository 可追蹤已審查的研究資料與實驗證據。逐筆資料、含原始代碼與時間的快照及混合資料須先由團隊確認。身分對照、施測登記、憑證與核准人資料留在受控空間。見 [交付清單](README.md#資料取得與重現) 與 [稽核報告](docs/ml/AUDIT_REPORT.md)。
- 題目和正解只改 `content/question_bank.json`。改完要跑 `npm run validate:bank` 檢查；正式部署前另跑 `npm run validate:audio`。
- Round 2 開始後，題庫和 `models/` 裡的參數凍結，不能修改。

## ML 規範
- 切分一律以 **`child_id` 分組**，避免同一個孩子同時出現在 train 和 test。
- 特徵只能用該題**之前**的作答（不能 look-ahead）。
- 第零關（練習題）不進入 IRT 和評估。
- IRT 要用固定猜測參數 `c = 1/n_options`（見 SPEC §6）。
- `web/src/adaptive/`（TS）和 `web/tests/irt-reference.py`（Python）必須算出相同結果，EAP parity test 的 θ 和 SE 誤差 < 1e-6。
- 遊戲 LR 另用 `npm run replay:lr --prefix web` 驗證 15 筆向量，容差 1e-12。
- 固定 random seed，評估結果要附不確定性（CI 或 fold 標準差）。
- 六模型共用 outer folds；fit、補值、調參及校準只使用該折訓練資料，inner 分割亦以幼兒分組。同場歷史不得混場。
- 固定版本及 artifact 綁定；fixture/synthetic 僅供工程驗證，正式研究資格門檻不得放寬。
- 只載入可信本機模型；新產物不覆寫既有目錄，清理限本次授權範圍，失敗保留診斷，真實資料不自動清理。

## 常用指令
```bash
# 前端
cd web
npm ci
npm run dev            # 正式版（本機 Emulator）
npm run dev:test       # 測試版（不寫 DB）
npm run validate:bank
npm run test
npm run build          # 正式版 build（讀 production 環境設定）
npm run build:test     # 測試版 build

# Firebase
firebase use dev
firebase deploy --only database          # 部署 Security Rules 到 dev
firebase use prod
firebase deploy --only hosting,database  # 部署前端 + Security Rules 到 prod

# 本機 Emulator，不需要 dev 專案
firebase emulators:start --project demo-shape-hunt --only database
```

ML 安裝、CLI 與驗收指令見 [ml/README.md](ml/README.md)，不在此重複維護。

## Agent 行為準則
- 一次只改跟任務有關的檔案，不要順手重構無關的程式碼。
- 新增需求或改變設計時，先更新 SPEC.md 再寫程式。
- 不確定幼教相關的決定（題目、施測流程、metric 定義）時，標記 `[TBD]` 並詢問，不要自己假設。
- 開始前核對 branch、working tree 與任務範圍；未經授權不 commit、push、merge、reset 或清除既有產物。
- 開發期間跑相關測試；checkpoint 結束安排完整回歸與必要整合驗收。不得為節省額度放寬驗收門檻，或將未執行測試標為通過。回報變更、實測結果及 blockers 即可。

## ML 文件導讀（按需讀取）

- ML 任務先讀 [現行進度](docs/ml/DEVELOPMENT_PROGRESS.md)，再讀 [實作計畫](docs/ml/IMPLEMENTATION_PLAN.md) 的當前 Task。
- 依任務查閱 [資料契約](docs/ml/DATA_SCHEMA.md)、[驗證政策](docs/ml/VALIDATION_POLICY.md)、[研究決策](docs/ml/RESEARCH_DECISIONS.md)、[版本管理](docs/ml/VERSION_MANAGEMENT.md) 或 [稽核風險](docs/ml/AUDIT_REPORT.md) 的相關章節。
- 先搜尋標題、符號或相關測例，再讀必要範圍。不要預設完整讀取所有文件、歷史 archive、所有 logs 或整個 repo；需要歷史證據時才查指定段落。跨領域或需求不明時擴大閱讀範圍。
- 現行進度只保留最新狀態、基準、blockers、下一步；歷史細節按 milestone 封存。避免將完整 logs、fingerprints 或驗收紀錄重複貼入多份文件。
- `docs/ml/archive/` 為 Git ignored 的選用本機歷史紀錄；其他組員可能沒有此目錄。現行開發、測試與驗收不得依賴其存在；需要歷史證據時優先查 Git history，或在本機快照存在時查指定段落。

## ML README Maintenance Rules

- `ml/README.md` 是目前版本的操作手冊。只有任務明確授權時才能修改，且只更新與該任務直接相關的既有內容。
- 主章節、子章節、順序、表格欄位及用途由使用者指定。新增、刪除、重新命名、重排章節或調整結構前，須取得使用者明確批准，包括為 T7、T8 新增操作小節。
- Development Status 只保留任務與 Checkpoint 表。直接替換現有 Status，限用 Completed、In Progress、Pending。
- 新增程式檔案時，只在 File Structure 的既有目錄樹補上對應項目及一句用途。
- Usage & Acceptance 說明目的、前提、PowerShell 指令與預期結果。以最新 Regression Baseline 取代舊值；模型數量變動時，直接替換 Expected Counts。
- 共用訓練與評估驗收流程只保留一份；沿用現行 Unified Scripts 與既有操作小節，更新相關模型、指令、預期數量及仍適用的防護測試。
- Version Information 只替換對應的 Version Value。歷史狀態、測試基準與驗收結果均不累加於 README。
- 最新驗收摘要與交接記在 `docs/ml/DEVELOPMENT_PROGRESS.md`；詳細歷史驗收、Commit History、開發問題與解決過程移至 `docs/ml/archive/`；研究設計與 Hyperparameters 記在 `docs/ml/RESEARCH_DECISIONS.md`；相容性分析記在 `docs/ml/AUDIT_REPORT.md`；詳細資料格式記在 `docs/ml/DATA_SCHEMA.md`。
- 不得將 Implementation Report 附加至 README，也不得在 README 寫入給 Codex 的開發或維護指示。
