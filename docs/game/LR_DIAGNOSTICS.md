# 正式版選題診斷保存與驗收

本功能在 `feat/lr-decision-records`，接續 LR 整合版本；不改模型、92% 政策、原作答 payload 或 Google Sheets 欄位。正式 Round 2 開放與正式部署仍需另行授權。

2026-12-13 更新：使用者已授權並完成正式資料庫最小規則部署及單場合成資料驗證，僅新增診斷節點規則，原線上規則保留；前端尚未部署，正式 Round 2 仍未開放。結果見本文末「正式 Firebase 實測」。

## 儲存位置與時機

```text
sessions/{session_id}/responses/{1…10}       原本作答
selection_diagnostics/{session_id}           新增診斷，僅 B 條件
  schema_version: selection-diagnostics-v1
  session_id / model_version / model_sha256
  bank_version / bank_sha256 / selection_policy / target_probability
  completed_at / uploaded_at / feature_names
  initial_seen: { count, question_ids }
  decisions/{1…10}
    seq_num / history_count / elapsed_ms / selected_question_id
    candidates/{question_id}
      level / p_correct / distance / selected / values
```

每次出題記錄真正使用的全部候選計算結果，不於完成後重新預測。`selected` 為布林，應恰有一題 true，並與 `selected_question_id`、同序 `responses` 題號及機率一致。`history_count` 從 0 到 9。`values` 為 `feature_names` 順序的 15 欄；第一題的歷史缺值以 `missing` 保存，避免 Firebase 刪除 null。數值 0 仍為 0；驗證時才把 missing 還原為 null。空曝光清單可能由 Firebase 省略 `question_ids`，但 `count=0` 仍保留。

作答中決策留在記憶體，作廢／離開不上傳。完成十題時，診斷進入獨立 localStorage 待傳佇列 `shape-hunt:diagnostics:v1:pending:{session_id}`。原作答先依既有流程上傳，確認成功後才送診斷；成功移除診斷待傳項目，失敗保留。Google Sheets 登記維持既有路徑，不含診斷。

設定畫面的「補送選題診斷」只重送診斷；若作答尚未上傳，先補送作答。測試版完全不寫診斷或診斷佇列，仍以 `?inspect=1` 下載證據。正式版不顯示候選表／機率，也沒有 JSON 下載按鈕。

診斷與作答不是原子上傳，可能短暫只有作答；匯出報告列出 `missing_diagnostics`。舊場次沒有診斷屬正常，不能據此認定作答失敗。清除網站資料會清除尚未補送的本機佇列。診斷本機儲存失敗時，完成頁提供重試保存按鈕，請先完成保存再離開。

規則只允許新增、禁止公開讀取／覆寫／刪除，並檢查已存在 B 場次、十次決策、選中題與作答一致，以及特徵形狀及數值範圍。規則不在伺服器執行完整 LR；候選池完整性、所有機率和最小距離由離線重算驗證。這是可驗證的工程紀錄，不是防偽簽章。

## 手動確認 Firebase 結構

1. 在 repo 根目錄啟動 `firebase.cmd emulators:start --project demo-shape-hunt --only database`，若已運作不需重開。
2. 另一終端以本機 Node 24 執行：

   ```powershell
   .\.tools\node_modules\node\bin\node.exe --version
   Set-Location web
   ..\.tools\node_modules\node\bin\node.exe scripts/preview-e2e.mjs
   ```

3. 開啟 http://127.0.0.1:4173/，進入正式版，使用虛構匿名資料選 Round 2、B→A，完成練習和十題；正式畫面不應有 LR 候選表或下載按鈕。完成訊息應包含「選題診斷已儲存」。
4. 開啟 http://127.0.0.1:4000 的 Realtime Database，找到新 `sessions` 場次，複製 session ID，到同 ID 的 `selection_diagnostics`。
5. 展開 `decisions/1` 和 `/10`：歷史應為 0／9，各有候選表。`selected_question_id` 對應的候選 `selected=true`，且與 `sessions/{id}/responses/{序號}` 的題號、難度、機率一致。第一題 values 第 11–14 索引應是 missing。
6. 另做 A，確認只有作答、沒有該 ID 的診斷；另做 B 中途長按作廢，兩處均不應新增該場。

2026-12-13 使用者確認開放正式版 Round 2，本機前端已移除入口限制；部署後才能在正式站操作。上述是連本機 Emulator 的正式流程驗收，不能拿 `/test` 驗證上傳。

## 匯出給 Excel 與重新驗證

由有權限的人在 Firebase Console／Emulator UI 匯出資料庫根目錄 JSON，包含 `sessions` 和 `selection_diagnostics`。不要將 root 的讀取規則改成公開。若 Emulator UI 沒有匯出選單，可在本機 PowerShell 執行以下唯讀匯出；此 owner 存取僅限本機 Emulator：

```powershell
$diagnosticExport = Invoke-RestMethod 'http://127.0.0.1:9000/.json?ns=demo-shape-hunt-default-rtdb' -Headers @{ Authorization = 'Bearer owner' }
$diagnosticExport | ConvertTo-Json -Depth 100 | Set-Content -Encoding utf8 data/report/diagnostic-root.json
```

真實匯出只保存在 ignored 的資料目錄。從 repo 根目錄執行（輸出目錄必須是尚不存在的新目錄，父目錄需存在）：

```powershell
.\.tools\node_modules\node\bin\node.exe web/scripts/diagnostics-report.mjs data/report/diagnostic-root.json data/report/diagnostic-review-01
```

工具會核對身分、重建同場歷史與合法候選池、重算每一候選機率、檢查選中題距離最小及作答一致。任一現有診斷錯誤會使驗證失敗，不把錯誤列為通過，也不覆寫既有輸出。

本次新做的一場 B 預期 `verified_sessions=1`、`decisions=10`，其 session ID 不應出現在 `missing_diagnostics`。若根目錄包含更多場次，則每個已驗證 B 應各有十次決策。只有 `status=passed` 但 verified_sessions 為 0，不能證明新診斷已存入。

| 輸出 | 用途 |
|---|---|
| `verification.json` | 通過場次／決策／候選列數、各場最大誤差，以及缺診斷的 session IDs |
| `selection-summary.csv` | Excel 開啟：一列一次選題，含前題正誤及 level、此次選中題／level／機率、目標、實際作答 |
| `selection-candidates.csv` | Excel 開啟：一列一個候選，依 session_id＋seq_num 篩選，以 selected=true 找選中題，另含全部特徵 |
| `sessions.json` | 只保留原 sessions 及可選 children，供既有作答流程使用；不將診斷塞入作答欄位 |

兩份 CSV 以 UTF-8 BOM 輸出。`level` 是題庫等級，`p_correct` 是 0–1 機率，`distance` 是與目標機率的絕對差；Excel 可將後兩欄設為百分比。`previous_correct` 表示前一題正誤，第一題留空。原 Google Sheets 的「施測紀錄」仍是一場一列的登記表，不會自動加入這些欄位。

整庫新增診斷節點後，原 ML 匯入器會標記未知根節點。請匯出 `/sessions` 子樹，或使用此工具拆出的 `sessions.json`，不修改／放寬 ML 的未知欄位檢查。LR 原有 selection_policy／target_probability 的研究匯入相容性仍依既有 ML 契約管理；此工具不將 Round 2 宣稱為合格 R1 研究資料。

## 自動化驗收

在 `web/`、Node 24 環境執行：

```powershell
npm.cmd test
node tests/firebase.integration.ts
npm.cmd run test:e2e
npm.cmd run build
npm.cmd run build:test
```

Firebase 與瀏覽器測試需要本機 Emulator；Playwright 會自行啟動 4173，請先停手動預覽。涵蓋診斷失敗／重新載入補送／逾時去重、測試不寫入、規則拒絕案例，以及兩種 A/B 順序的真實瀏覽器十題寫入、讀回重算和 CSV 匯出。檢查 `web/test-results/` 的 `firebase-root.json` 與 `diagnostic-report/`，即可看到實際資料結構。實體平板、正式環境部署及額度仍需正式上線前驗收。

診斷沿用 create-only 限制；若伺服器已寫入，但瀏覽器在收到確認前關閉，重新載入後再送可能遭拒而保留待傳。請由授權人員匯出驗證既有節點後核對，不自動視為成功、不覆寫，也不刪真實紀錄。同一頁面內的逾時及重試共用同一筆 SDK 寫入，避免重複送出。

## 本次實測基準（2026-12-12）

- 前端單元 27/27、Firebase adapter／安全規則驗收、TypeScript、題庫與正式／測試建置通過。
- Chrome 完整 4/4 通過：測試版十題不寫入、A→B 與 B→A 真實音檔／完整上傳、作廢不寫入。Windows 測試收尾時停止已確認的預覽子程序後，runner 正常 exit 0；未停止 Emulator 或測試主程序。
- 實際兩場 B 的診斷共 20 次決策、910 筆候選，讀回重算最大差 0，兩場 A 沒有診斷。
- 本機證據：`data/report/lr-diagnostics-acceptance-20261212-01/firebase-root.json`、`report/verification.json`、`report/selection-summary.csv`、`report/selection-candidates.csv`；皆為 ignored 驗收產物。
- 尚未部署，實際平板及正式環境仍待驗收。

## 正式 Firebase 實測（2026-12-13）

驗證目標為 `shape-hunt-prod` 的 `shape-hunt-prod-default-rtdb`。使用者限定不得修改既有資料；因此只將當時線上規則加上 `selection_diagnostics`，原 root／children／sessions 規則保持相同，不直接部署整份本機較嚴格的規則。

全新驗證 ID：`653476f1c46d4734b51f1344907fb0c5`。只新增 `/sessions/{id}` 與 `/selection_diagnostics/{id}`，沒有新增 children、沒有傳送 Google Sheets，也沒有對既有資料發出更新或刪除。寫入前確認新路徑不存在；原 43 筆 session 鍵保留，事後新增清單只有上述一筆。驗證紀錄刻意保留供 Console 核對。

使用遊戲實際 `uploadSession` 和 `uploadDiagnostics`，編譯時設 DEV=false／VITE_USE_EMULATOR=false；未初始化 Auth、未傳入管理憑證。以管理權限唯讀取回新紀錄後，十筆作答／十次決策／455 筆候選重算通過，機率差為 0，所有資料與送出內容相同（uploaded_at 除外，由伺服器產生）。

這是合成資料，`app_version=verification-only-20261213`，`device=synthetic-lr-write-verification-not-a-child`，不能當成真實幼兒樣本。沒有從正式網站操作新版本；此結果只證明程式的真實 client SDK 寫入與資料驗證。正式網站、Round 2 開放及實機驗收仍需後續處理。

可在 [Firebase Console](https://console.firebase.google.com/project/shape-hunt-prod/database) 搜尋上述 session ID，分別展開 sessions 和 selection_diagnostics。本機完整稽核與 CSV：`data/report/firebase-live-verification-20261213-01/`，包括 live-rules-before／after、write-audit、record-check、firebase-readback、summary 及 report/。
