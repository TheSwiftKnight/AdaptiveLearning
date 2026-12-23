# 圖形尋寶

幼兒在平板上聽語音指令，先做單格練習，再從九宮格圖片中選答案。每場 10 題，正式版完成後上傳 Firebase Realtime Database，測試版完全不寫入。研究規格見 [SPEC.md](SPEC.md)。

合格 Round 1 的 ML 實驗使用 `data/real/` 本機匯出，依序完成 Experiment、FinalTuning 與 Delivery。環境及操作見 [ML README](ml/README.md) 與 [Experiment Guide 第三章](docs/ml/EXPERIMENT_GUIDE.md#3-real-data--step-by-step-workflow)。

## 本機啟動

使用 Node.js 24、Firebase CLI 與 Java 21+ 啟動資料庫模擬器，parity 測試另需在 PATH 可執行的 `python3`（可先用 `python3 --version` 確認）。從專案根目錄執行：

```sh
npm ci --prefix web
cp web/.env.example .env.local
# 填入根目錄 .env.local 的 VITE_FIREBASE_* 設定
firebase emulators:start --project demo-shape-hunt --only database
# 保持 Emulator 執行，在另一個終端從專案根目錄執行
npm run dev --prefix web
```

Vite 同時支援根目錄與 `web/` 的環境設定：同一變數以 `web/` 優先，未提供的值回退至根目錄，既有設定不需搬移。本機開發一律連 `127.0.0.1:9000` 的資料庫模擬器。正式 build 讀取 `.env.production`（同樣以 `web/` 優先），`VITE_USE_EMULATOR=false` 才連實際資料庫。沒有 Auth、Firestore、Storage 或 Functions。

首頁可選正式版或測試版，`/test` 與 `npm run dev:test --prefix web` 只提供測試入口。年齡選擇完成後看操作教學，再做練習及 10 題。正式版僅開放 Round 2（Round 1 停用），測試版保留兩個輪次；Round 2 可選 A→B 或 B→A，同一位孩子兩場使用相同匿名代號。

正式版只在完成 10 題後傳送，上傳失敗或等待超過 15 秒時保留待傳紀錄，可在設定畫面重送。長按最左上角 3 秒確認作廢，或中途關閉，均不上傳。新上傳佇列與舊模擬版的本機資料隔離，避免模擬紀錄被送入資料庫。出題分派仍在本機，跨裝置協調待團隊確認。

## 題庫與 TTS 交付

現行題庫為 `prototype-0.5.0`，共 60 題正式題（每關 12 題）與 1 題練習。五關的單特徵、知識與複合指令設計及待審項目見 [SPEC FR-5](SPEC.md#fr-5-九宮格與中間難度重整2026-12-04)。

- 題目文字與正解唯一來源：[content/question_bank.json](content/question_bank.json)，每題的 `prompt_text` 是完整朗讀稿。
- 給 TTS 使用的不重複指令清單：[content/tts-scripts.tsv](content/tts-scripts.tsv)，只含 `prompt_text` 與 `audio_paths` 兩欄，可用試算表開啟。每種文字至少 10 個中文字（不計標點），只列一次；多個路徑以 `; ` 分隔，生成一次後複製到各路徑即可。
- 新 MP3 放在 **content/audio/**；路徑依清單 `audio_paths` 欄。相同文字共用音檔，目前共 **39 個題庫引用的 MP3**。
- 正確／錯誤的短音效保留在 `content/sounds/`。
- 答對顯示「答對了，你太棒了！」及煙火星光約 1.8 秒；沒有加入新的鼓勵語音。

缺少音檔會顯示提示並保持選項鎖定，反應時間仍從音檔真正播完開始計算。

修改文字後重新匯出清單：

```sh
npm run export:prompts --prefix web
npm run validate:bank --prefix web
# 補齊所有 MP3 後，正式部署前執行：
npm run validate:audio --prefix web
```

`validate:bank` 檢查唯一正解、階段變化維度、選項數、最大／最小措辭及出題表版本；`validate:audio` 額外要求所有音檔存在且非空。一般 build 允許音檔待補，以便審查畫面。

## 驗證與部署

```sh
npm test --prefix web
npm run build --prefix web
npm run build:test --prefix web
# 需 Firebase CLI 與 Java 21+，只對 demo 模擬器操作：
npm run test:integration --prefix web
```

整合測試使用實際 Firebase 寫入介面驗證完整 session、伺服器時間戳、測試版不寫入，以及拒絕讀取、覆寫、刪除及未完成 session。單元測試包括 TS/Python EAP parity（3／6／9 選項）、重送與重複上傳隔離。

兩個 build 輸出至 `web/dist/`、`web/dist-test/`。部署前先補齊音檔，確認 Firebase 目標：

```sh
npm run validate:audio --prefix web
firebase use
# 確認 dev/prod 目標與對應環境設定後：
firebase deploy --only hosting,database
```

Firebase 設定與規則整合自 `origin/backend`；`database.rules.json` 僅允許新增、拒絕讀取或改寫。條件 B 使用已交付的[凍結 LR](models/game-lr.json)，預設選預測答對率最接近 92% 的題目；啟動時核對模型與配對題庫雜湊。測試版開啟 `/test?inspect=1` 可查看候選排名並下載十題證據。[LR 整合驗收與試玩](docs/game/LR_INTEGRATION.md) 說明實機操作、跨語言重播及 Emulator 驗收。出題表可用 `node web/scripts/generate-plans.ts` 重建。

### Vercel 部署 

- 匯入本 repo，Production Branch 設為 `main`、Framework Preset 選 Vite、Node.js 選 24.x。
- Root Directory 設為 `web`，啟用 **Include source files outside of the Root Directory in the Build Step**，讓建置可使用 `content/` 與 `models/`。
- Install Command：`npm ci`；Build Command：`npm run validate:audio && npm run build`；Output Directory：`dist`。
- 依 `web/.env.example` 在 Vercel 填入六個 `VITE_FIREBASE_*`，類型選 Config，並設定 `VITE_USE_EMULATOR=false`。Production 使用正式 Firebase 專案設定；變數修改後須重新部署。
- `web/vercel.json` 提供 SPA rewrite，支援直接開啟或重新整理 `/test`，靜態資源仍由 Vercel 直接提供。
- Vercel 不會部署 Firebase Security Rules。從 repo 根目錄確認 `firebase use` 的目標後，另執行 `firebase deploy --only database`。

在 Emulator 或 dev 專案驗證正式版寫入時，使用虛構施測資料完成十題，確認畫面顯示上傳成功，並在對應的資料庫檢查 `/sessions` 的完整紀錄；測試版與 `/test` 不寫入資料庫。

### Round1 資料說明
目前一共有 39 筆 real data 和 101 筆 synthetic data，可以看 `round1_data.json` 和 `synthetic_data.json` 來確認，`provenance.csv` 中標示了 synthetic data 的 child_id，如訓練時需做 preprocessing 或其他操作時可使用。
