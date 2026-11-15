# 圖形尋寶

幼兒在平板上聽語音指令，再從 3 或 9 個圖形中點選答案。第一版包含施測設定、操作教學、第零關練習、正式 10 題，以及完成後的模擬上傳。研究設計與資料格式見 [SPEC.md](SPEC.md)。

## 本機啟動

使用 Node.js 24。執行測試另需 Python 3。

```sh
cd web
npm ci
npm run dev
```

開啟終端機顯示的網址。首頁可選擇正式版或測試版。正式版目前使用本機模擬上傳。`/test` 和 `npm run dev:test` 僅提供測試版入口。

## 試玩施測

1. 從首頁選擇版本。每次進入代表一位新孩子。按鈕選擇 3、4 或 5 歲，再從下拉選單選擇 0–11 個月。
2. Round 1 使用預產題組，每組包含 6 個關卡及 2 題共同校準題。Round 2 由施測者選擇 A→B 或 B→A。完成第一場後，點「繼續第二場」。兩場沿用年齡與選定的順序。
3. 看完操作示範後完成練習，再作答 10 題。若裝置擋住自動播放，按「聽題目」即可。要作廢時，長按畫面最左上角 3 秒，再確認。
4. 模擬版在第 10 題完成後才傳送。可在施測設定展開「模擬上傳設定」，勾選「模擬傳送失敗」。完成後回設定，取消勾選並按重送。測試版可在結束畫面查看作答 JSON。

試玩請使用模擬資料，並在同一瀏覽器使用一個分頁。題庫、出題紀錄、分派和上傳均在本機運作，尚無跨裝置同步。

## 構建與檢查

```sh
cd web
npm run validate:bank
npm test
npm run build
npm run build:test
```

兩個 build 分別輸出至 `web/dist/` 和 `web/dist-test/`，並先執行題庫檢查。測試涵蓋 TypeScript 與 Python 的 EAP 對照，以及模擬傳送與測試版隔離。

- [原型題庫](content/question_bank.json) 是題目與正解的唯一來源。MP3 在 `content/audio/`，以台灣華語合成後預先存檔。題目、語音和正式出題排法待幼教系審查。
- 出題表位於 [question-plans.json](web/src/setup/question-plans.json)，可用 `cd web && node scripts/generate-plans.ts` 重建。
- 條件 B 讀取 [模擬難度參數](models/item_params_mock_v1.json)，用規格中的 EAP 和 Fisher information 選題。校準模型與正式分派仍待接入。
- [本機傳送](web/src/session/local.ts) 是 Firebase 的替代介面。完成的模擬紀錄留在瀏覽器本機，測試版的作答只在結束畫面顯示。
