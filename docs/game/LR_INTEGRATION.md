# LR 遊戲整合與驗收

正式版獨立保存完整候選決策、補送與 Excel 匯出，見 [LR 診斷保存與驗收](LR_DIAGNOSTICS.md)。此功能維持原作答與 Google Sheets 欄位；診斷另存 `selection_diagnostics/{session_id}`。

2026-12-12：使用者於 90%／92% 比較後確認，條件 B 預設選最終交付 LR 預測答對率最接近 92% 的合法候選題。92% 是試玩設定，不保證十題的實際答對數，也不是已證實的幼兒最佳值。Round 1 與 A 沿用固定題組。

## 模型如何到平板

`models/game-lr.json` 以原始文字匯入前端，隨網站建置與部署。平板只需開 HTTPS 網址，不需要 repo、Python 或推論伺服器。遊戲啟動時以 Web Crypto 驗證模型原始 SHA-256，並核對題庫 SHA-256（只正規化 CRLF→LF）與版本；不符合就停止，不退回 mock。

- 模型版本：`t8-eng-0ffe1852377afb88cbc2f718096bdc22cee263b8df616366cdd00e0c6e38554a`
- 模型 SHA-256：`3c3ff2deb7fbf1d632796ce0bc70e6174cdeff80a089cc268531a9510de0f2c7`
- 題庫：`prototype-0.5.0`；交付 receipt 與配對 vectors 存於 `web/tests/fixtures/final-lr/`。
- 政策：`lr-target-v2`，預設 `target_probability=0.92`；每題記錄真正選題當下的 `p_predicted`，不記錄 mock θ／SE。
- 完整 ZIP 已匯入本機 `data/report/real/final-lr-delivery-20261212-01/`，此目錄依原規則不進 Git；既有題庫及 Python 程式沒有被覆蓋。

每次選題使用月齡、候選題資訊與同場已完成正式題的歷史。空歷史以模型內補值參數處理；數值 0 不會被當作缺值。排除 A 的保留題組與同幼兒已曝光題目後，預測全部候選題，選 `abs(p-0.92)` 最小者；距離差小於 1e-12 同分隨機。即使全部高於或低於 92%，仍選最近者。LR 同時使用題型等特徵，預測未必隨關卡單調變化；不應要求每次答錯必降一關或答對必升一關。

## 一起試玩：看得到選題依據

以下 PowerShell 從 repo 根目錄執行。目前電腦已備妥 gitignored 的可攜式 Node 24.12；其他電腦可使用既有 Node 24.12+，先執行 `npm.cmd ci --prefix web`。不要把 `node_modules` 或 `.tools` 加入 Git。

```powershell
# 只影響這個終端，不更改系統 Node。
$env:Path = (Resolve-Path '.tools/node_modules/node/bin').Path + ';' + $env:Path
node --version  # 預期 v24.12.0
Set-Location web
node scripts/preview-e2e.mjs
```

開啟 **http://127.0.0.1:4173/test?inspect=1**。這是建置後網站；此預覽以 demo Emulator 設定建置，沒有 Google Sheet 網址。測試版不寫入資料庫，單純試玩不需先啟動 Emulator。4173 必須未被其他服務占用。

1. 點「進入測試版」，選施測者、年齡，例如 5 歲 0 個月。
2. 選 Round 2、B→A，開始教學與練習；練習不計入模型歷史。
3. 第一題下方的「LR 整合檢查」應顯示完整模型版本、SHA-256 核對成功、目標 92%、歷史 0 題。
4. 查看候選表：綠色列是這次選中的題目，其距離目標應為最小值；同分可選其中任一題。展開特徵可看到 15 個答前欄位。
5. 聽完語音後作答。第二題歷史應為 1，依序增加至第十題的 9；語音播放時不能點選。
6. 完成十題，展開「查看本次測試紀錄」，確認 `model_version`、`selection_policy`、`target_probability` 與各題 `p_predicted`。
7. 點「下載本次測試證據」。檔案包含 session、初始曝光清單、每次全部候選題的特徵／機率／距離與選題耗時。
8. 可繼續 A 場；再另開一次新流程測 A→B，兩場題號應互斥，B 的第一題歷史仍為 0。

使用 `/test?inspect=1&target=0.9` 可比較 90%，只有測試版且開啟檢查時有效；預設及正式流程為 92%。下載證據保存該場目標，驗證器亦支援歷史 v1／80%、v2／90% 證據。

普通 `/test` 沒有檢查面板；加 `?inspect=1` 才開啟。實際平板使用已部署的 HTTPS 網址加 `/test?inspect=1`，並確認網址中的模型版本；HTTP 區網 IP 不一定有 Web Crypto，請勿把關閉雜湊驗證當解法。localhost 是瀏覽器允許的本機測試來源。

## 證明下載的紀錄來自這份模型

在 `web/`，把路徑換成你剛下載的檔案：

```powershell
node scripts/verify-lr-evidence.mjs 'C:\Users\user\Downloads\lr-test-實際檔名.json'
```

預期 `status: passed`、`questions: 10`、`max_abs_difference <= 1e-12`。驗證器重新核對模型／題庫、重建每題合法候選池及答前特徵，重新計算每個機率，並檢查實際選題距離最小、作答正誤及記錄機率一致。下載 JSON 本身可被人修改；這是可重算的工程證據，不是防偽簽章。

跨語言檢查：

```powershell
npm.cmd run replay:lr
npm.cmd run test:lr
npm.cmd test
```

`replay:lr` 使用交付的 JS 重播程式，應為 15 筆 passed。`test:lr` 額外從三組原始 request、配對題庫建立特徵，再以遊戲實際使用的 TypeScript 推論程式比對 Python 向量，容差 1e-12；也測模型改動拒絕、0／null、候選選擇與兩場隔離。

## 完整瀏覽器與資料庫驗收

第一個終端，在 repo 根目錄啟動本機 Emulator，等出現 ready：

```powershell
firebase.cmd emulators:start --project demo-shape-hunt --only database
```

第二個終端，先依前文切換 Node 24，進入 `web/`：

```powershell
npm.cmd run test:e2e
```

預設使用已安裝的 Chrome；若使用 Edge：`$env:PLAYWRIGHT_CHANNEL='msedge'`。測試自行建置及開啟 4173 預覽；先停止手動預覽服務。第一次執行 Emulator 可能下載 JAR；此電腦既有 Firebase CLI 14.1.0／Java 17 可啟動 RTDB Emulator，若更新 CLI，仍依根 README 準備 Java 21+。

瀏覽器測試不模擬 Audio、不跳過真實音檔 ended 事件，使用平板大小視窗，涵蓋：

- 測試版完整十題、交付模型身分、下載候選決策、重算證據及資料庫無新增。
- A→B 與 B→A 各兩場，經實際 Firebase adapter 寫入 demo Emulator，核對十題機率、版本、伺服器時間戳與不重複題。
- 已答正式題後長按 3 秒作廢，不上傳、清除草稿。

結果在 `web/playwright-report/index.html`、`web/test-results/`；成功的十題案例會留下 `lr-evidence.json` 與 `lr-inspection-tablet.png`。可執行 `npx.cmd playwright show-report` 查看報告。自動化的桌面 Chrome 平板視窗不能取代實際 iPad／Android 操作，實機語音、觸控及耗時需另行驗收。

Emulator 已啟動時，可另外執行 `node tests/firebase.integration.ts`，驗證 LR session 與錯誤版本／目標／機率／mock θ 的規則拒絕；該腳本使用每次執行獨立的 session ID，不覆寫既有驗收資料，也驗證 v1／80% 歷史重送與 v2／90%、92% 配對。既有單元測試另驗證上傳失敗保留、逾時與重送去重。

前端回歸與建置：`npm.cmd test`、`npm.cmd run validate:audio`、`npm.cmd run build`、`npm.cmd run build:test`。2026-12-13 使用者確認開放正式版 Round 2，本機修改已允許正式版選擇 Round 1／Round 2；線上可用性須於部署後確認。部署需要另行授權，本次不部署。

## 使用者驗收清單與交付範圍

從預覽服務開啟 `/test?inspect=1`，重新整理並開始新場次；不帶 `target` 參數即為預設 92%。

| 驗收項目 | 你的操作 | 通過條件 |
|---|---|---|
| 正確模型與預設 | 選測試版、5 歲 0 個月、Round 2、B→A，做完練習 | 第一題面板顯示 92%、完整交付模型版本與雜湊核對成功，歷史為 0 |
| 語音及計時 | 播放／重播題目，再點選 | 播放期間不能作答，播放結束才解鎖，操作沒有卡住 |
| 模型確實選題 | 看候選表綠色列及距離欄，展開 15 欄特徵 | 選中者距離 92% 最小，同分可任選；下一題歷史依序增加 |
| 完整十題 | 至少跑一場全對、一場全錯，可再跑前五對後五錯 | 都能完成十題，無同場重複題；比較實際選題，不要求完全重現本文題號／路徑，因反應時間及同分隨機會改變結果 |
| 數值與紀錄 | 完成 B 後下載證據，執行下方指令 | 驗證回傳 `passed`、`questions: 10`、`target_probability: 0.92`、最大機率差 ≤1e-12 |
| 兩場隔離 | 完成 A→B、B→A，對照兩場紀錄 | 同一個匿名代號，兩場題號不重複，B 第一題歷史仍為 0 |
| 作廢／上傳 | 在本機 Emulator 的正式入口完成十題、另開一場中途長按左上角 3 秒作廢 | 完成後顯示上傳成功且 DB 有完整十題；作廢那場沒有上傳。測試版不寫 DB。可參考自動化驗收報告，若手動檢查請只用虛構資料 |
| 實際平板 | 用同版本的 HTTPS 網址在目標 iPad／Android 完成至少一場 B | 語音、點選、重播、長按、切題與完整十題正常；平板顯示的目標亦為 92% |

在 repo 根目錄驗證剛下載的證據（替換實際檔名）：

```powershell
.\.tools\node_modules\node\bin\node.exe web/scripts/verify-lr-evidence.mjs 'C:\Users\user\Downloads\lr-test-實際檔名.json'
```

「模型接線、跨語言數值一致、本機端到端及使用者操作驗收」通過後，可將工程整合交付給組員 review，附上本指南、最新驗收摘要與下載證據。repo 規則要求以 PR 合回 main 且至少一位組員 review；目前尚未 commit、push、merge 或部署。若工作範圍包含正式施測可用，還要完成相同版本的部署、正式 Round 2 入口開放及實際平板驗收。

交付時一併記錄模型限制：全錯情境的真實樣本支持少、預測對歷史反應偏弱、全對也可能轉到低關卡。92% 為使用者核准的工程選題設定；幼兒學習效果、能力效度及機率校準屬另一個研究驗證項目，不能以本機試玩通過代替。
