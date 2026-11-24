# Google Sheet 施測登記設定

目標試算表：https://docs.google.com/spreadsheets/d/1sAVMryxUMg0o2_k11IwYlEjhiuEA_8n_FIvZIRYz5kA/edit

不改 Firebase schema、規則或服務。每場正式測驗完成 10 題並成功上傳 Firebase 後，另外登記一列；Round 2 的 A/B 各一列，共用 child_id。施測者資料不加入 Firebase payload。

## 1. 設定 Google Apps Script

1. 開啟上述試算表 →「擴充功能」→「Apps Script」。
2. 將本資料夾的 `Code.gs` 完整貼進編輯器並儲存（若已有其他程式，避免重複的 doPost/doGet）。試算表 ID 已填好，分頁預設「施測紀錄」。
3. 左側「專案設定」→「指令碼屬性」新增 `ALLOWED_ORIGINS`，值填遊戲實際網址的來源，例如 `https://your-app.vercel.app,http://localhost:5173`。只填協定＋網域＋連接埠，沒有路徑與結尾斜線；多個來源以逗號分隔。不要直接照抄範例網域。
4. 在編輯器上方選 `setup` →「執行」，以試算表擁有者或有編輯權限的帳號授權。會建立「施測紀錄」分頁與表頭，不新增測試資料。若同名分頁已有不同表頭，程式會停止，避免覆寫。
5. 右上「部署」→「新增部署作業」→「網頁應用程式」。執行身分選「我」，存取權選「所有人」（包含未登入使用者）。試算表本身不必公開。若學校帳號不允許「所有人」，需由管理員開放或改用允許此設定的帳號。
6. 複製部署後以 `/exec` 結尾的網址；不要使用編輯器網址或 `/dev` 網址。

`ALLOWED_ORIGINS` 是 Google 端設定，不能放到前端 env 取代。來源限制與施測者選單不是登入驗證；公開接收端仍可能收到偽造請求。

## 2. 設定前端

在 `web/.env.local`（本機）或 `web/.env.production`（正式 build）新增：

```dotenv
VITE_TESTER_LOG_URL=https://script.google.com/macros/s/你的部署ID/exec
```

若使用 Vercel，在專案 Environment Variables 加入同名變數並重新部署。既有 Firebase env 不變。專案也相容根目錄設定，但同名值以 `web/` 為優先；請避免 web/ 的空值蓋掉根目錄有效值。變數會編入前端，更新後須重啟開發服務或重新打包。

留空時仍能上傳 Firebase，但施測登記保留在該瀏覽器，直到啟用後手動補送。測試版永遠不呼叫接收器。

## 3. 驗收

- 先用本機 Firebase Emulator 與虛構 child_id 驗收；Apps Script 指向另建的驗收用試算表副本，避免假資料混入研究登記。
- 正式版選施測者並完成 10 題，確認 Firebase 成功後 Sheet 恰好新增一列；完成畫面需顯示「Google Sheet 施測登記成功」。僅開啟 /exec 不是驗收。
- 測試版完成、未完成離開、作廢都不應新增列。
- 在 Firebase 上傳成功而 Sheet 失敗時，設定畫面應出現「補送施測登記」。重新載入仍保留；補送不得再次寫入 Firebase。
- Sheet 已寫入但瀏覽器未收到回覆時，重送相同 session_id 應成功且不新增第二列。
- 檢查 Round 2 的第二場沿用同一施測者、child_id，並有不同 session_id。
- 請在實際平板 Safari/Chrome 測試。此實作以隱藏表單與 Google HTML 回覆的 postMessage 確認寫入，未使用 no-cors 的不透明回應；瀏覽器擋住嵌入或 Google 要求登入時會逾時並保留待補送。

表頭依序為 session_id、tester_id、tester_name、completed_at、child_id、age_month、round、condition、received_at。completed_at 是裝置的測驗完成時間，received_at 是接收器時間，均以 Asia/Taipei 格式顯示，含 +08:00；age_month 為總月齡。不登記幼兒姓名或出生日期。

施測者 ID：T01 蔡佳蓁、T02 江映柔、T03 程湘妘、T04 王芹婷、T05 李湘芸、T06 黃湘岑、T07 林冠呈。順序與 ID 請勿任意調換。

Apps Script 修改後需「管理部署作業」→編輯→選「新版本」→部署，才會更新既有 /exec。若建立全新部署，須同步更新前端網址。Sheet 待補送資料只存在目前瀏覽器，清除網站資料前請先補送。

官方參考：[Web Apps](https://developers.google.com/apps-script/guides/web)、[HTML Service restrictions](https://developers.google.com/apps-script/guides/html/restrictions)、[HtmlOutput](https://developers.google.com/apps-script/reference/html/html-output)。
