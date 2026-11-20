# 圖形尋寶

幼兒在平板上聽語音指令，再從 3 或 9 個圖形中點選答案。每個 session 10 題，系統用 IRT 估計能力 θ，條件 B 下用 Fisher information 做適性選題。研究設計與資料格式見 [SPEC.md](SPEC.md)。

## 環境需求

- Node.js v22.6 以上（使用 `--experimental-strip-types` 執行 TypeScript 腳本）
- 執行測試另需 Python 3

## 本機啟動

**第一步：安裝相依套件**

```sh
cd web
npm ci
```

**第二步：建立環境變數檔**

複製範本並填入對應 Firebase 專案的設定值（從 Firebase Console → 專案設定 → 您的應用程式取得）：

```sh
cp web/.env.example web/.env.local     # 本機開發，連 shape-hunt-dev
cp web/.env.example web/.env.production  # 正式 build，連 shape-hunt-prod
```

兩個檔都需要填入：
- `VITE_FIREBASE_API_KEY`
- `VITE_FIREBASE_DATABASE_URL`（從各自專案的 Realtime Database 頁面複製）
- `VITE_FIREBASE_MESSAGING_SENDER_ID`
- `VITE_FIREBASE_APP_ID`

這兩個檔不進 git（已被 `.gitignore` 的 `.env.*` 規則排除）。

**第三步：啟動開發伺服器**

```sh
npm run dev        # 正式版，讀取 .env.local，連 shape-hunt-dev
npm run dev:test   # 測試版，完全不寫入資料庫
```

開啟終端機顯示的網址。首頁可選擇正式版或測試版。`/test` 和 `npm run dev:test` 僅提供測試版入口。

## 試玩施測

1. 從首頁選擇版本。每次進入代表一位新孩子。按鈕選擇 3、4 或 5 歲，再從下拉選單選擇 0–11 個月。
2. Round 1 使用預產題組，每組包含 6 個關卡及 2 題共同校準題。Round 2 由施測者選擇 A→B 或 B→A。完成第一場後，點「繼續第二場」。兩場沿用年齡與選定的順序。
3. 看完操作示範後完成練習，再作答 10 題。若裝置擋住自動播放，按「聽題目」即可。要作廢時，長按畫面最左上角 3 秒，再確認。
4. 正式版在第 10 題完成後才上傳資料至 Firebase Realtime Database。若上傳失敗，可從施測設定的「待上傳紀錄」重送。測試版不寫入資料庫，可在結束畫面查看作答 JSON。

## 構建與部署

```sh
# 在 web/ 目錄
npm run validate:bank   # 檢查題庫格式
npm test                # 執行測試
npm run build           # 正式版 build，輸出至 web/dist/，讀取 .env.production
npm run build:test      # 測試版 build，輸出至 web/dist-test/

# 在專案根目錄
firebase use prod
firebase deploy --only hosting       # 部署正式版前端
firebase deploy --only database      # 更新 Security Rules
```

兩個 build 都會先執行題庫檢查。測試涵蓋 TypeScript 與 Python 的 EAP 對照，以及正式版上傳與測試版隔離。

## 專案說明

- [原型題庫](content/question_bank.json) 是題目與正解的唯一來源。MP3 在 `content/audio/`，以台灣華語合成後預先存檔。題目、語音和正式出題排法待幼教系審查。
- 出題表位於 [question-plans.json](web/src/setup/question-plans.json)，可用 `cd web && node --experimental-strip-types scripts/generate-plans.ts` 重建。
- 條件 B 讀取 [模擬難度參數](models/item_params_mock_v1.json)，用規格中的 EAP 和 Fisher information 選題。校準模型與正式分派仍待接入。
- Firebase 設定見 [`firebase.json`](firebase.json)、[`.firebaserc`](.firebaserc)、[`database.rules.json`](database.rules.json)。資料庫 Security Rules 只允許新增，拒絕讀取、覆寫、刪除。
- [Firebase 寫入封裝](web/src/firebase/index.ts)：測試版呼叫為 no-op，正式版 session 完成後一次寫入 `/sessions/{id}`。
