# SPEC — Adaptive Learning Companion (Group 10)

> 來源：`docs/Adaptive_Learning_Companion_Proposal_中文版.pdf`
> 規格 v0.5（含 2026-12-12 LR 交付決策）。[TBD] 為研究或幼教團隊待確認項目。實際收案與研究結果見 [最終調參報告](docs/ml/FINAL_TUNING_REPORT.md)。

---

## 1. 專案概述

這是一個在**平板**上玩的網頁版圖片選擇遊戲（正式題統一為九宮格，第零關為單格）。遊戲會用語音念出指令，例如「請找出紅色的」，幼兒依照指令點選圖片。

系統會記錄每一筆作答，然後：
- 用機器學習預測幼兒在某一題答對的機率。
- 用 IRT 估計幼兒在「依特徵辨識圖形」這項任務上的能力 θ。
- 遊戲條件 B 依凍結 LR 的答對率預測選題（FR-9）。IRT 用於離線比較與能力估計。

**核心研究問題**：和不依作答表現調整難度的測驗相比，ML-based Adaptive Testing 能不能更準、或用更少題目，估計出幼兒在特定任務上的能力？

**明確不做的事（Non-goals）**
- 不診斷整體認知發展，也不產生智力或正式發展評量分數。θ 只是「特定任務上的相對尺度」。新版加入動物特徵與複合語意後，需檢查題型間的表現與模型配適，不能直接將 θ 解讀為純視覺辨識能力。
- 不預先假設 ML 一定比固定策略好。這是小規模 Pilot Study，要報告效果大小和不確定性。
- 沒有提示（Hint）機制。
- 沒有登入／帳號系統。

---

## 2. 技術架構

| 層 | 選擇 | 說明 |
|---|---|---|
| 裝置 | 平板瀏覽器 | 用 Chrome／Safari 開網頁即可，可以「加到主畫面」全螢幕執行 |
| 前端 | Vite + TypeScript | 圖形與動物（顏色／形狀／大小）用 **SVG 直接畫**，不需要圖片素材 |
| Hosting | Vercel Hobby／Firebase Hosting | 放前端程式、語音檔、題庫 JSON；Vercel 以 `web/` 為 Root Directory，建置需包含根目錄的 `content/` 與 `models/` |
| 資料庫 | **Firebase Realtime Database** | 用免費的 Spark 方案就夠：1 GB 儲存、每月 10 GB 下載，30 位孩子的資料用量遠低於上限 |
| 驗證 | **不使用 Authentication** | 用資料庫的 security rules 限制「只能新增、不能讀取或修改」（見 §5.4） |
| ML | Python（離線） | 匯出資料庫 JSON 後做分析和訓練 |

> 不使用 Firebase Storage：新建的 Storage bucket 需要付費的 Blaze 方案。素材（音檔）直接放在 Hosting 就好。

---

## 3. 角色

| 角色 | 職責 |
|---|---|
| 資工系 | 遊戲前後端、作答資料紀錄、資料清理、IRT 與預測模型、適性選題、實驗與統計分析 |
| 幼教系 | 審查題目是否適齡、錄製或審核語音、招募幼兒並施測、設計參考測驗、解讀教育意義 |
| 施測者 | 在現場操作平板：選擇年齡與輪次、確認施測條件、必要時作廢 session |
| 幼兒 | 玩遊戲 |

---

## 4. 功能需求（Functional Requirements）

### FR-1 前端：兩個版本
- FR-1.1 **測試版**：給團隊成員測試平台。作答**完全不寫進資料庫**，只顯示在畫面上或印在 console。
- FR-1.2 **正式版**：給施測使用，session 完成後才上傳資料（見 FR-4）。
- FR-1.3 首頁提供「測試版」和「正式版」入口。進入後要明顯標示目前版本。專用測試 build 與 `/test` 僅提供測試版入口。
- FR-1.4 Vercel 部署須將前端路由轉送至 `index.html`，支援直接開啟與重新整理 `/test`；題庫、語音與其他靜態檔案仍直接提供原始檔案。

### FR-2 遊戲流程
正式版施測設定提供七位施測者必選選單：蔡佳蓁、江映柔、程湘妘、王芹婷、李湘芸、黃湘岑、林冠呈。Round 2 第二場沿用施測者；此資訊只存本機與 Google Sheets 登記表，不加入 Firebase payload。測試版直接設定年齡與輪次，無須選擇施測者。

1. **施測者設定畫面**：
   - 每次從首頁進入都是一位新孩子，不需操作任何代號欄位。Round 2 在同一次進入流程中接續第二場。
   - 用按鈕選擇 3、4 或 5 歲，再用下拉選單選擇 0–11 個月。儲存時換算為總月齡。
   - 2026-12-13 使用者確認正式版停用 Round 1，預設選取 Round 2，開始施測時亦強制使用 Round 2；測試版保留 Round 1／Round 2。Round 2 第一場開始前手動選擇 A→B 或 B→A，設定畫面顯示目前的條件與場次。
2. **操作教學畫面**：用動畫示範「聽語音 → 點圖片」，接著做第零關的練習題。
3. **正式 10 題**（1 個 session = 10 題，不含第零關）。
4. **結束畫面**：上傳資料，並顯示上傳成功或失敗。

### FR-3 作答規則
- FR-3.1 **每題只算第一次點擊**：點對就是答對，點錯就是答錯，兩種情況都在短暫回饋後自動換下一題。
- FR-3.2 **語音播放時選項會鎖住**，播完才能點。反應時間從「第一次語音播完」開始算，到點擊為止。
- FR-3.3 語音可以重播，重播次數記在 `audio_replays`。
- FR-3.4 原型在點選後短暫標記所選圖片。答對顯示綠色勾號、「答對了，你太棒了！」及煙火星光動畫約 1.8 秒並播放上行音效（減少動態效果設定下使用靜態星光），答錯顯示紅色叉號並播放下行音效。兩個版本都提供相同回饋。正式研究採用的回饋方式待幼教系確認 **[TBD]**。
- FR-3.5 **語音用預先錄好的音檔**，用音檔的 `ended` 事件當作反應時間的起點。不建議用瀏覽器內建的語音合成（Web Speech API）：不同平板的中文語音不一樣，而且「播完」事件在部分瀏覽器不可靠，會影響反應時間的準確度。

### FR-4 資料上傳與作廢
- FR-4.1 作答過程中，資料只暫存在前端（記憶體＋`localStorage`）。**10 題全部完成後，才把整個 session 一次上傳**到資料庫。
- FR-4.2 **作廢**（孩子跑開等狀況）：
  - 只給施測者用，要讓孩子不容易誤觸：在畫面左上角**長按 3 秒**才出現確認視窗，畫面上不顯示任何按鈕圖示。
  - 確認後直接**丟棄暫存資料**，什麼都不上傳。
  - 孩子沒做完就關掉網頁，資料同樣不會上傳。
  - 因此資料庫裡只有完成的 session，不需要額外的狀態欄位。
- FR-4.3 如果上傳失敗（例如沒網路），保留 `localStorage` 裡的資料，並在設定畫面顯示「有 N 筆待上傳」，讓施測者手動重送。
- FR-4.4 作廢後重做時，盡量出**同一關卡、但這個孩子沒做過的題目**。
- FR-4.5 正式版完成 10 題並成功上傳 Firebase 後，另將 session_id、tester_id、tester_name、completed_at（ms epoch）、child_id、age_month、round、condition 登記至 Google Sheets；接收端另加 received_at，兩個時間均以台灣時區顯示。Firebase schema 與安全規則不變。使用獨立本機佇列與明確成功回覆，失敗可補送且不得重送已成功的 Firebase 紀錄。接收端以 session_id 去重並加鎖避免並發重複。測試版、作廢與未完成場次不登記。未設定 VITE_TESTER_LOG_URL 時仍保留待登記資料並顯示狀態。
- FR-4.6 Google Sheets 透過 Apps Script 網頁應用程式接收資料；前端以隱藏表單 POST 與帶隨機 request ID 的 postMessage 確認寫入，避免將跨來源不透明回覆視為成功。接收程式限制來源、驗證固定施測者及各欄位，僅回覆該次結果，不提供表格讀取功能。此為無登入的施測者登記，無法作為身分認證；來源限制也不等於防偽認證。

### FR-5 九宮格與中間難度重整（2026-12-04）

題庫更新為 `prototype-0.5.0`，保留 60 題正式題（每關 12 題）及單格操作練習。依使用者確認，Level 1–5 每題全部為九宮格；第 0 關維持單格，不納入能力估計。每個 session 仍為 10 題。

| 關卡 | 選項數 | 任務與干擾 |
|---|---|---|
| 0 | 1 | 圓形操作練習，不進入 IRT |
| 1 | 9 | 單特徵顏色／圖案／大小；每題僅使用 3 種圖案，減少圖案搜尋種類 |
| 2 | 9 | 吸收原 Level 2–3 的單特徵任務，至少 5 種圖案，並納入四足／兩足／翅膀的動物特徵 |
| 3 | 9 | 顏色＋圖案雙條件 AND；1 個只符合顏色、1 個只符合圖案，其他 6 個都不符合兩個條件，作為中等難度 |
| 4 | 9 | 雙條件 AND；每個條件各有 3 個僅符合該條件的干擾項，共 6 個；另保留顏色＋動物特徵組合 |
| 5 | 9 | 三條件 AND，或兩組雙條件的 OR；保留只差一個條件的近似干擾 |

各正式題的顏色、圖案、大小均有變化，所有選項完整外觀組合不得重複，每題只有一個正解。Level 1–2 的純顏色題，錯誤選項須使用全部三種非目標色，各色數量差不超過 1。含大小條件的題目（包括複合題）只用大／小；純大小題只有正解具有目標尺寸，其餘都用相反尺寸。其他題目可保留 medium。面積比例維持小／中／大 = 45%／70%／100%。

Level 3 與 Level 4 的差別是需排除的近似干擾數量與知識需求，不再以格數區分。Level 3 複用現有顏色＋圖案雙條件語音，Level 1–2 及 Level 4–5 亦沿用文字完全相同的現有音檔，不需補錄。動物特徵仍限定四足、兩足、翅膀等明確條件，不加入大小／速度常識推測。OR 的兩組完整條件只有一組出現在盤面，維持唯一答案。

正式題使用新題號 `v5_levelN_XX`，舊資料依 `bank_version` 分開分析，不能直接套用舊題難度參數。重新產生 140 份出題表，維持每份 10 題、涵蓋五關與 3 題 anchor。前端使用與 `prototype-0.5.0` 綁定的模擬模型 `mock-v4-nine-grid-bridge`，各正式題猜測下限一律 `c = 1/9`；歷史資料仍依原本 `n_options` 計算。

這是依目前試測回饋制定的難度假設；Level 3 是否位於簡單與困難題之間，仍須新試測與題目校準確認。正式題目、近似干擾配置、語音與適齡性須幼教系審查 **[TBD]**，Round 2 正式開始後凍結規則不變。

### FR-6 題庫
- FR-6.1 題庫用一份檔案維護：`content/question_bank.json`，放在 repo 裡，跟著前端一起 build 和部署。**不放進資料庫**，所以不需要同步腳本。
- FR-6.2 題目和正解只改這份檔案。改動要開 PR，並經過幼教系確認。
- FR-6.3 用 `npm run validate:bank` 檢查格式，CI 和 build 前都會自動跑。檢查項目：
  - `item_id` 沒有重複
  - `options` 的數量等於 `n_options`
  - `correct_option_id` 存在，而且**只有正解符合** `target_features` 或 `target_rule`
  - 音檔路徑與文字稿一致；`validate:audio` 額外檢查所有 MP3 是否齊備（正式部署前必跑）
- FR-6.4 題庫有 `bank_version`。Round 2 開始後**凍結**，不能再改。
- FR-6.5 題量建議：第一到第五關每關至少 8–10 題，本版維持 60 題正式題。Round 1 和 Round 2 都從這個題庫抽題。

### FR-7 Round 1：資料蒐集模式
- FR-7.1 依預先排好的順序出題。每個 session 的 10 題涵蓋第一到第五關，每關至少 1 題。
- FR-7.2 建議的排法：依第一至第五階段順序（每關皆為 9 格）。**[TBD]**
- FR-7.3 安排幾題所有孩子都會做的**共同校準題（anchor）**，用來把不同孩子的難度尺度連在一起。
- FR-7.4 **每位孩子在 Round 1 做 1 個 session**。目標招募 **140 名幼兒**，所以 140 × 10 = **約 1,400 筆作答**。實際數量以招募情況為準。
- FR-7.5 每個孩子只做 10 題，題目分配要讓**每一題的作答數量差不多**：
  - 以 60 題的題庫來算，每題平均約 20 筆作答，其中 anchor 題約 140 筆。
  - 建議每個 session 放 2–3 題 anchor 題，其餘 7–8 題依關卡分層，從題庫中輪流分配（類似 balanced incomplete block design）。
  - 寫成題目分配腳本，事先產生 140 份出題表，不要讓前端執行時才隨機抽題。

### FR-8 Round 2：對照實驗模式
- FR-8.0 **Round 2 招募另一批新的 140 名幼兒**，和 Round 1 的孩子不重疊。和原提案「同一批幼兒」不同。
  - 好處一：沒有跨輪的練習效應。
  - 好處二：Round 1 訓練好的模型可以在完全沒看過的孩子身上驗證（見 §7.1 外部驗證）。
- FR-8.1 每位孩子做兩個 session：**A** 非適性（固定順序）和 **B** ML-based Adaptive，各 10 題。140 × 20 = **約 2,800 筆作答**。
- FR-8.2 用 counterbalancing：隨機分成一半 A→B、一半 B→A，每組 70 人。施測者依分派結果在前端選擇順序，同一次施測的兩場沿用該順序。
- FR-8.3 兩個條件都從**同一個題庫抽題**，可以用 Round 1 用過的題目，因為是不同的孩子。同一個孩子在 A 和 B 之間不能出現重複題。
- FR-8.4 每個條件都從空歷史開始，只使用該條件裡已完成的正式作答。歷史 IRT 模式另從相同初始 θ（prior）開始；目前 LR 不輸出 θ。
- FR-8.6 條件 A 的固定題組在 5 個關卡之間要平衡，而且所有 Round 2 孩子都做同一份題組。這樣才能拿來做 §7.1 的外部驗證，也能和條件 B 公平比較。
- FR-8.5 模型和題目參數用 Round 1 結束時凍結的版本，並記錄 `model_version`。

### FR-9 適性選題引擎（條件 B）
- FR-9.1 2026-12-12 使用者確認：條件 B 使用最終凍結 LR，流程為同場正式題答前歷史 → 預測合法候選題答對率 → 選題 → 記錄作答，重複共 10 題。第一題使用空歷史；練習及另一場資料不進入特徵。
- FR-9.2 2026-12-12 使用者於 90%／92% 實玩後確認：預設選擇 `abs(p_correct - 0.92)` 最小的候選題。92% 為目標答對率，不是最低門檻或已證實的幼兒最佳值。無候選題接近目標時仍選最近者；距離差小於 1e-12 視為同分並隨機選取，測試注入固定亂數。排除本場及同幼兒另一場已曝光題目，並沿用條件 A 保留題組規則。
- FR-9.3 新場次記錄完整 `model_version`、`selection_policy = lr-target-v2`、預設 `target_probability = 0.92` 及每題答前 `p_predicted`。歷史 v2／0.9、v1／0.8 資料及待傳紀錄仍可驗證與重送。LR 不產生 θ、SE，故不寫入 mock IRT 診斷；歷史 IRT 紀錄與獨立 EAP parity 測試保留。
- FR-9.4 推論與選題寫在前端（`web/src/adaptive/`，純函式），使用原封不動的 `models/game-lr.json` 及配對題庫。模型隨網站一起發布，平板不需 Python 或額外推論服務。部署前驗證交付 SHA-256、完整模型版本及配對向量；機率容差 1e-12。
- FR-9.5 測試版 `?inspect=1` 提供模型身分、候選題機率、選題距離、特徵與耗時，完成後可下載含十題決策的測試證據，不寫入資料庫。2026-12-13 使用者確認開放正式版 Round 2；正式版仍不顯示候選機率或下載按鈕。
- FR-9.6 只有測試版且 `inspect=1` 時，`target=0.9` 可比較 90%；其餘入口維持預設 92%。檢查面板、下載證據及驗證器都使用該場實際目標。
- FR-9.7 正式版 B 另存 `/selection_diagnostics/{session_id}`，不擴充原 `sessions` 作答或 Google Sheets 欄位。保存版本、模型／題庫雜湊、目標、初始曝光及十次選題的完整候選特徵、機率、距離與選中標記。缺值以字串 `missing` 保存，避免 RTDB 刪除 null 或截短陣列。
- FR-9.8 診斷只於十題完成後進入獨立本機待傳佇列，原作答上傳成功後才送診斷；診斷失敗不回退作答成功，也不重送作答或 Sheet，提供獨立補送。測試版及作廢場次不送診斷；舊場次無診斷仍可重送。正式版不顯示候選機率或下載按鈕。
- FR-9.9 診斷禁止公開讀取、只允許新增，且須對應已存在的 B 場次。授權人員從 Console 匯出後，以離線工具驗證十次決策、候選池、預測與所選題，另產生摘要及候選 CSV。一般作答分析匯出 `/sessions` 子樹；整庫匯出須先拆分，不直接交給原 ML 匯入器。

---

## 5. 資料設計

### 5.1 題庫：`content/question_bank.json`

| 欄位 | 型別 | 說明 |
|---|---|---|
| `item_id` | string（唯一） | 題目代號，例如 `v5_level1_01` |
| `level` | int | 關卡 0–5 |
| `question_type` | string | `practice` / `color` / `size` / `shape` / `knowledge` / `logic`（`hybrid` 保留相容歷史紀錄） |
| `prompt_text` | string | 實際念給孩子聽的指令，例如「請找出紅色的」 |
| `audio_ref` | string | 音檔路徑，例如 `audio/red.mp3` |
| `target_features` | object | 單特徵題的條件；規則題為空物件，不同時使用兩種判斷方式 |
| `target_rule` | object（選用） | 遞迴條件：`{"all":[規則,…]}` 為 AND、`{"any":[規則,…]}` 為 OR，葉節點 `{"feature":"color","value":"red"}`；可用 color/shape/size/legs/wings |
| `options` | array | 所有選項。陣列順序就是畫面上的位置（0 起算） |
| `options[].option_id` | string | 題內唯一，例如 `"A"` |
| `options[].features` | object | 例如 `{"color":"red","shape":"circle","size":"large"}`，前端依此畫出 SVG |
| `correct_option_id` | string | 正解的 `option_id` |
| `n_options` | int | 正式題為 9，練習題為 1 |
| `is_anchor` | bool | 是否為共同校準題 |

> 選項位置固定寫在題庫裡，執行時**不隨機打亂**。這樣每個孩子看到的畫面一樣，比較好重現和分析。如果要避免正解老是出現在同一格，在出題時就安排好位置。

### 5.2 Realtime Database 結構

```
/children/{child_id}
    created_at: number            // ms, ServerValue.TIMESTAMP

/sessions/{session_id}            // session 完成後一次寫入，之後不能修改
    child_id: string
    age_month: int
    round: 1 | 2
    condition: "R1" | "A" | "B"
    order_in_round2: 1 | 2 | null
    started_at: number            // ms epoch（遊戲開始時間）
    ended_at: number
    uploaded_at: number           // ServerValue.TIMESTAMP
    bank_version: string
    model_version: string | null
    selection_policy: "lr-target-v2"  // LR 條件 B 必填；歷史可為 lr-target-v1 或省略
    target_probability: 0.92         // LR 條件 B 必填；v2 可比較 0.9，歷史 v1 為 0.8
    app_version: string
    device: string                // userAgent 簡述
    responses: {
      "1": { ...response },       // key = seq_num
      ...
      "10": { ...response }
    }
```

每一筆 `response`：

| 欄位 | 型別 | 說明 |
|---|---|---|
| `seq_num` | int | 這個 session 中的第幾題（1–10） |
| `question_id` | string | 對應題庫的 `item_id` |
| `question_difficulty` | int | 關卡 1–5 |
| `question_type` | string | `color` / `size` / `shape` / `knowledge` / `logic`（歷史資料可能為 `hybrid`） |
| `n_options` | int | 新版正式題為 9；歷史資料可能為 3 或 6 |
| `selected_option` | int | 實際點的位置（0 起算） |
| `selected_option_id` | string | 點到的 `option_id` |
| `is_correct` | bool | 是否答對 |
| `response_time` | float | **秒**，從第一次語音播完到點擊 |
| `audio_replays` | int | 重播次數 |
| `presented_at` | number | 題目出現的時間（ms epoch） |
| `p_predicted` | float | LR 條件 B 必填，為選題當下、尚未回答的答對機率 |
| `theta_before`, `se_before`, `theta_after`, `se_after` | float（選用） | 歷史 IRT 條件 B 使用；目前 LR 不輸出 |

### 5.3 分析用格式（一列 = 一次作答）
- 離線匯入時把 session 的欄位（`child_id`、`age_month`、`round`、`condition`、`started_at`…）**複製到每一列 response**，變成一張平的表。
- 每一列的欄位包含：`child_id`、`age_month`、`response_time`、`session_id`、`time_stamp`（= `started_at`）、`question_difficulty`、`is_correct`、`question_type`、`question_id`、`selected_option`、`seq_num`。
- 由授權組員從 Firebase Console 匯出 RTDB JSON 至本機 `data/real/`，再由 `ml/scripts/run-real.ps1` 讀取。

ML pipeline 匯入時保留原始 `bank_version` 與題號，清理時依配對的題庫和出題表驗證。正式特徵只接受符合當前 metadata 指紋且具研究資格的清理資料。特徵、切分與訓練產物以各自的指紋和輸入 SHA-256 綁定，歷史快照可供獨立工程回歸驗收。詳見 [ML Data Schema](docs/ml/DATA_SCHEMA.md)。

### 5.4 Security Rules（沒有 Authentication 的保護方式）
因為沒有登入，任何拿到網址的人理論上都能寫入資料。所以 rules 只允許「新增」，並且檢查資料格式：

```json
{
  "rules": {
    ".read": false,
    ".write": false,
    "children": {
      "$cid": {
        ".write": "!data.exists()",
        ".validate": "$cid.matches(/^[A-Z2-9]{6}$/) && newData.hasChildren(['created_at'])"
      }
    },
    "sessions": {
      "$sid": {
        ".write": "!data.exists()",
        ".validate": "newData.hasChildren(['child_id','age_month','round','condition','started_at','responses']) && newData.child('age_month').isNumber() && newData.child('age_month').val() >= 24 && newData.child('age_month').val() <= 96 && newData.child('responses').hasChildren(['1','2','3','4','5','6','7','8','9','10']) && newData.child('child_id').isString() && newData.child('started_at').isNumber() && newData.child('ended_at').isNumber() && newData.child('uploaded_at').isNumber() && (newData.child('round').val() == 1 || newData.child('round').val() == 2) && (newData.child('condition').val() == 'R1' || newData.child('condition').val() == 'A' || newData.child('condition').val() == 'B')",
        "responses": {
          "$seq": {
          ".validate": "$seq.matches(/^(10|[1-9])$/) && newData.hasChildren(['seq_num','question_id','n_options','is_correct','response_time']) && newData.child('seq_num').isNumber() && newData.child('question_id').isString() && newData.child('is_correct').isBoolean() && newData.child('response_time').isNumber() && newData.child('response_time').val() >= 0 && (newData.child('n_options').val() == 3 || newData.child('n_options').val() == 6 || newData.child('n_options').val() == 9) && newData.child('question_type').isString() && (newData.child('question_type').val() == 'color' || newData.child('question_type').val() == 'size' || newData.child('question_type').val() == 'shape' || newData.child('question_type').val() == 'hybrid' || newData.child('question_type').val() == 'knowledge' || newData.child('question_type').val() == 'logic')"
          }
        }
      }
    }
  }
}
```

- 不允許從前端讀取、覆寫或刪除，授權組員可從 Firebase Console 匯出資料。
- 這對 Pilot Study 足夠。如果之後要更安全，可以開 **Anonymous Auth**：孩子和施測者都不會看到登入畫面，但 rules 能限制寫入者，而且同樣免費。
- 作答資料沿用匿名 `child_id` 作為分組欄位。前端使用隨機產生的 6 碼 A–Z／2–9 匿名識別值，Round 2 兩場共用此欄位。完成 10 題後才建立 `/children` 並上傳 `/sessions`；測試版完全不寫入。

### 5.5 Metric 決定事項
- [x] 反應時間：從**第一次語音播完**開始算，單位是秒
- [x] 答錯定義：第一次點擊就決定對錯，點錯直接換下一題
- [x] 中途離開：用作廢功能丟棄，或不上傳（FR-4）
- [x] 測試資料：測試版完全不寫入
- [x] Round 1：每位孩子 1 個 session（10 題），目標 140 人，約 1,400 筆作答
- [x] Round 2：另外招募 140 名新幼兒，每人做 A、B 各 1 個 session，約 2,800 筆作答
- [ ] Round 1 每個 session 的出題排法 **[TBD]**
- [ ] 參考測驗的資料格式（評估二要用）**[TBD]**

---

## 6. ML 問題定義

### 任務 A：答對率預測
預測 `P(is_correct | 作答歷史, 候選題目)`。

| 模型 | 角色 |
|---|---|
| Baseline：每關的平均答對率 | 下限參考 |
| Logistic Regression | 線性基準 |
| Per-level IRT（見任務 B） | 固定猜測下限的能力估計與機率預測 |
| Random Forest | 非線性比較 |
| Static XGBoost | 10 個靜態特徵 |
| Optimized XGBoost | 15 個靜態與答前歷史特徵 |

候選特徵：`age_month`、`n_options`、`question_type`、`level`、到目前為止的答對率、目前的 θ̂、最近 k 題的表現、平均 `response_time`、`seq_num`。
**注意**：特徵只能用該題**之前**的作答，不能偷看未來。

Round 1 離線特徵契約 `m2-v1` 固定為 10 個靜態欄及 5 個同場答前歷史欄。空歷史的計數為 0，平均值保留缺值。訓練資料逐題使用完整前綴，cold-start 可固定前 k 題（k = 0、3、5）作為 Q6–Q10 的共同歷史。正式特徵只接受與當前題庫及出題表指紋一致的 T3 合格資料。欄位契約見 [ML Data Schema](docs/ml/DATA_SCHEMA.md)。

Round 1 的分關平均只使用難度。Logistic Regression 與 Random Forest 均使用全部 15 個答前特徵，逐折以訓練資料估計中位數，Logistic Regression 再逐折標準化。固定設定及例外處理見 [ML Research Decisions](docs/ml/RESEARCH_DECISIONS.md)。

T6 固定 Baseline 的 Static XGBoost 使用 10 個靜態欄位，Optimized XGBoost 使用全部 15 個答前欄位，由 XGBoost 原生處理缺值。兩者在每個外折的訓練集合內共用按幼兒分組的 80／20 驗證切分，各自依驗證 log loss 選擇輪數，再用完整外折訓練集合從頭重訓。外折測試資料僅供最終預測與 OOF 對照。內切資料不足時採預定固定輪數，外折訓練標籤只有一類時停止訓練。

### T10 自動調參實驗

Real 三階段共用同一份 Experiment Config 與用途。Research 比較須使用當前合格 R1 全資料、正式五折與 Full 六模型。FinalTuning 只搜尋人工選定的模型；Delivery 從該次 Final 的 approval.json 核對人工確認與實驗證據，內部計算核准指紋，並接受舊呼叫提供的指紋。核准子集沿用 Bundle v2 與 T9 推論契約，從已驗證的來源與用途標記研究資格。Synthetic／Fixture 僅供工程驗證。研究政策由團隊討論並記錄於研究決策文件。

目標流程為 T1–T5 資料準備 → T6/T10 Baseline 與 Nested CV 自動調參 → T7 六模型比較報告 → 人工選模 → 全資料自動調參 → 人工核准 → T8 Refit & Freeze → T9 Inference。

Checkpoint A 新增工程用 Experiment Config，引用固定 T6/T7 profiles 並保留 Baseline 身分與既有產物。T4 繼續產出完整 15 欄。Static、Optimized、自訂子集及消融作為版本化的模型欄位投影。Mean 與 IRT 沿用固定設定。兩版 XGBoost 共用搜尋空間、方法和預算。預設為 Outer 5-fold、Inner 4-fold，均以 `child_id` 分組；調參、欄位搜尋與所有需擬合的前處理限於 inner 流程。每折只以該折 inner 結果決定設定，再從頭擬合完整 outer train 並產生 held-out OOF。預設以 pooled inner Sequential Brier 最小化；搜尋與同分政策見 [資料契約](docs/ml/DATA_SCHEMA.md#t10-checkpoint-a-實驗設定契約)。

Checkpoint B 使用獨立的工程 Tuned 產物版本。完整結果包含六模型的外折模型、候選評分、OOF、模型重載核對及資料、切分和配置指紋，驗證後才原子發布。Mean／IRT 使用既有固定配置及 Baseline fold seed；Tuned XGBoost 各候選使用明示的固定輪數。執行成本、進度與失敗診斷獨立記錄。

後續 T7 以相同外折與評估鍵呈現六個模型的 Baseline／Tuned 比較。團隊選定模型後，於合格的完整 Round 1 訓練資料上以分組 CV 決定最終設定。核准證據須綁定資料、比較報告及全資料搜尋結果，T8 才能依核准設定全量重訓與凍結。T9 依版本化 Bundle 的有序欄位及已擬合前處理推論。正式研究指標、搜尋範圍、選模及凍結仍須團隊核准 **[TBD]**。

Checkpoint C 交付工程比較、人工指定模型的全資料分組搜尋及明示核准契約。全資料 CV 分數只作調參。使用工程來源驗證核准交接與 v2 Bundle 的自訂欄序、固定 boosting rounds、重載及推論。正式研究 Refit 仍受既有研究資格及政策核准限制。

Checkpoint D 將上述階段接入現有 CLI 與驗收腳本。Synthetic 以明示啟用的工程核准測例演練完整交接。Real 將實驗、人工選模後的最終搜尋與人工核准後的 Delivery 分開執行，重用已綁定產物。核准測例僅適用 synthetic。完整回歸、140 人 Full Nested Search、Unified Acceptance 及實收研究資格各自記錄結果。

### 任務 B：能力估計（IRT，固定猜測參數）

選擇題可以用猜的答對：3 宮格猜對的機率是 1/3，6 宮格為 1/6，9 宮格是 1/9。標準的 Rasch 模型沒有考慮這點，對低能力的孩子會**系統性低估答對率**，校準圖也會因此偏掉。所以用固定猜測參數的版本：

```
P(correct) = c + (1 - c) · 1 / (1 + exp(-(θ - b)))      c = 1 / n_options（固定，不估計）
```

已實作的 per-level IRT 使用每關一個 `b_level`，共五個難度參數，鑑別度固定為 1。每個外折只用訓練幼兒的作答，以幼兒為單位在固定 N(0,1) 網格上積分能力，再用 N(0,3²) 難度先驗做懲罰邊際最大概似估計。保留估計出的難度順序，並記錄反轉。難度的不確定性以可用時的局部 `b_local_sd` 表示。

測試時每場從 θ=0、SE=1 開始，依同場答前歷史計算 EAP，將 θ 代入公式預測當題後才納入當題作答。能力 SE 是固定 b 下的後驗標準差。訓練及 EAP 共用 −8 至 8、步長 0.1 的 161 點常態權重網格。條件 B 的前端流程及模型部署另行管理。六模型工程基準的 full 與 smoke 使用 `t6-config-v5`，IRT 的 L-BFGS-B 使用 `optimizer_ftol=1e-13`，最終梯度無窮範數須 ≤1e-4。固定訓練設定見 [ML Research Decisions](docs/ml/RESEARCH_DECISIONS.md)。

待團隊確認的替代研究模型 **[TBD]** 包括 LLTM（以規則類型和近似干擾數描述難度。新版格數與視覺變化維度固定）、階層式 IRT（題目難度向關卡均值收縮）及無猜測參數的 Rasch。三者均未實作。是否納入正式比較、IRT 最終比較範圍、正式 R1 cohort 題庫、cold-start 評估目標、跨遊戲能力預測可行性及最終部署模型均待確認。

### T8 指定模型全量重訓

現行工程重訓使用已驗證的 Synthetic／Fixture Round 1 特徵，依明示的模型及版本化設定，重新擬合完整資料的前處理與模型。兩版 XGBoost 各需明示工程 boosting rounds，最終 fit 使用固定輪數。折模型及 held-out OOF 留在比較流程。正式重訓依 T10 核准流程交接，合格當前 Real R1 可依人工確認的選擇與固定輪數產出同格式 v2 Bundle；研究上採用該輪數的規則 **[TBD]**。

Engineering Bundle 以新目錄原子發布，記錄模型版本、來源與訓練身分、特徵契約、fitted model 與前處理、合計訓練摘要及逐檔 SHA-256。推論範例由綁定題庫及虛構場次建立。遊戲使用 `models/game-lr.json`，Python 參考模型採 v3 Bundle。

2026-12-12 遊戲模型交付採 LR：以當前 22 位真實幼兒的分組 CV 選參，經使用者確認後，以同版 22 real + 48 synthetic 重訓。新增 v3 Engineering Bundle，分別保存調參來源、核准紀錄與重訓資料綁定；匯出前核對真實作答及特徵完整保留於重訓資料。v1/v2 保持既有契約。遊戲另取得同模型版本的 JSON（補值、標準化、係數、截距）及 Python 參考預測向量，以供 JavaScript 實作與比對。

ML 統一驗收腳本在終端顯示已完成的測試或階段及耗時。執行中的階段在沒有內部計數時定期更新耗時。進度通道獨立於 CLI JSON、原始日誌、報告與 JUnit XML。

Automatic 把本次 pytest 產物隔離在 `pytest-temp/`，成功後可整目錄清理。正式驗收報告、日誌與 JUnit 位於該目錄之外。Synthetic 成功後可清理明列的可重建目錄，並保留正式證據、評估產物及主 Engineering Bundle。Real 保留本機產物。

### T9 本機推論

一次使用一個凍結模型，對目前題序的一組候選題回傳各題答對率及共用的模型版本。輸入含月齡、場次身分與同場已作答前綴，題目 metadata 與歷史正誤以模型綁定的題庫為準。IRT 另回傳共用的答前 θ 與 SE。工程推論沿用 T8 Research Gate、T4 答前特徵與既有 IRT EAP，只讀取已擬合的模型及前處理。適性選題仍依 FR-9。欄位與驗證方式見 [T9 推論契約](docs/ml/DATA_SCHEMA.md#t9-checkpoint-a-推論契約)。

### 非 ML 基準
- 固定選題（條件 A）
- 規則式調難度：例如答對兩題升一關、答錯一題降一關（模擬比較用）

---

## 7. 評估（Evaluation）

### 7.1 評估一：答對率預測（**目前優先**）

**目的**：判斷模型預測「某個孩子在某個難度的題目上會答對的機率」準不準。

**資料切分（避免資料洩漏）**
- 正式研究用 **五折 GroupKFold，以 `child_id` 分組**。六種比較模型共用同一份 T5 outer fold assignments，同一個孩子的所有場次都進入同一個 test fold。T5 以 T4 特徵資料集的語意指紋綁定切分；小樣本 smoke 模式供工程驗證。產物使用從 0 起算的 fold ID。詳見 [ML Data Schema](docs/ml/DATA_SCHEMA.md)。
- **跨平台分組重現**：新建 outer／inner folds 使用版本化的 GroupKFold 實作，依幼兒作答筆數由多至少分派；筆數相同時依 `child_id` 降序，分派到目前作答筆數最少的折，同量時取較小 fold ID。分組產物記錄實作版本。既有已保存的分組、模型與評估維持原紀錄，重載時核對保存的 assignments 與指紋。
- **新孩子情境（cold-start）**：既有 ML 規劃固定前 k 題（k = 0、3、5）作為歷史，三組共用 Q6–Q10 為預測目標。k = 0 使用空歷史，各模型依其輸入契約預測。正式研究的目標定義待團隊確認 **[TBD]**。
- 140 位孩子做 5-fold，每個 fold 的 test 約有 28 位孩子、280 筆作答。
- 題目參數 b 只能用 train fold 的資料估計。

**T7 工程評估（Checkpoint A–D）**

Sequential 評估使用 T6 保存的 held-out OOF 預測，以 `(session_id, seq_num)` 連結經過驗證的 T4 特徵與 T5 切分。評分前核對整個訓練 run 的身分、檔案 SHA-256、各模型 OOF 語意指紋與覆蓋率。Full 與 Smoke 評估使用同一組計算規則，並獨立記錄 T6 訓練預算。Research 使用具資格的 Real R1、Full 與六模型共同五折；正式研究協定待團隊確認 **[TBD]**。

Sequential 工程輸出含 pooled、分折及分難度 1–5 的 ROC-AUC、Log Loss、Brier Score、Accuracy、ECE 與聯合 logistic calibration intercept／slope，另含分折平均、樣本標準差、可靠度表、機率直方圖及配對點估計。只有 Log Loss 與校準 logit 使用 epsilon = 1e-6 截尾。Accuracy 門檻為 0.5，等頻箱依 `inverted_cdf` 建立，缺少有限估計時保存 null 與原因。

Cold-start 依 T5 test fold 重載 T6 模型，以同場固定前綴預測原序 Q6–Q10，保存逐題預測、共同覆蓋驗證與沿用上述七種指標的 pooled、分折、分難度及分題序摘要。Per-level Mean 與 Static XGBoost 在三組 k 的逐題機率須完全相同。CLI 支援 `sequential`（預設）、`cold-start` 與 `both`。

Checkpoint D 以 seed 42 對幼兒整群、有放回重抽樣（Full 1,000 次，Smoke 50 次）。同次抽樣保留每位抽中幼兒所有評估作答及重數，供所有模型及 k 共用。輸出 pooled 七指標、既定模型配對差值、Cold-start 同模型較長減較短前綴的差值，以及固定原箱的 Sequential 校準觀察答對率之 percentile 95% CI。只有該 replicate 的估計可定義時才納入，各區間保存有效及未定義次數。區間條件於既有 OOF 模型與評估樣本，未納入重訓、選模或多重比較調整。離線 HTML、CSV、SVG 由 canonical artifact 的彙總資料生成，交付目錄不含幼兒或場次識別欄位。

**指標**

| 指標 | 說明 |
|---|---|
| Brier Score | 機率的平方誤差，越低越好 |
| Log Loss | 對過度自信的錯誤懲罰較重 |
| ROC-AUC | 鑑別力（排序對不對） |
| ECE（Expected Calibration Error） | 校準的量化指標 |
| Calibration slope／intercept | 判斷是過度自信還是不夠自信 |

**Calibration graph（Reliability diagram）**
- X 軸是預測機率，Y 軸是實際答對率，畫對角線 y = x 當作完美校準的參考。
- Round 1 約 1,400 筆作答，建議用 **10 個等頻 bin（quantile bins）**，每個 bin 約 140 筆；如果再依關卡分組，每組改用 5 個 bin，每個點附上 **95% 信賴區間**（Wilson 或 bootstrap），下方再加一張預測機率分佈的直方圖。
- 每個模型各畫一張，再疊一張比較圖。
- **依關卡分組**：每一關各畫一張「預測答對率 vs 實際答對率」的圖，直接回答「在特定難度下準不準」。
- 必要時可以比較 Platt／isotonic 校準前後的差異。校準器只能在 train fold 內 fit。

**報告方式**：每個指標都報 fold 平均 ± 標準差，或 bootstrap 95% CI（以孩子為單位重抽樣）。

**外部驗證（Round 2 資料）**
- 把只用 Round 1 訓練、已經凍結的模型，拿去預測 Round 2 新孩子在**條件 A** 的作答（約 1,400 筆），再算一次上面所有指標和校準圖。
- 這是最乾淨的測試：孩子沒看過、時間點也不同，可以看出模型能不能推廣到新的一批孩子。
- 條件 B 的題目是依照模型選的，預測答對率會集中在中間，校準圖只能當作參考，不能和條件 A 直接比較。

### 7.2 評估二：能力估計效度
- 幼教系設計或審查一份獨立的參考測驗。
- 比較條件 A 和 B 估出來的 θ 跟參考測驗表現的 Pearson／Spearman 相關、排序一致性（Kendall τ），以及 SE(θ)。
- 參考測驗**不是**真實能力的絕對標準。**如果拿不到參考測驗，這部分結論要降級為探索性分析。**

### 7.3 評估三：適性測驗效率
- 在相同題數預算下，比較兩個條件在第 n 題（n = 3、5、7、10）時的效度和 SE(θ)。
- 如果有明確可達成的精度門檻 τ，再比較兩個條件達標所需的題數。
- 可以先用 Round 1 的參數做**模擬**（simulated CAT），預估 Round 2 的效果。

---

## 8. 非功能需求

- **隱私與倫理**：資料庫只存匿名 `child_id` 和月齡。若需保留姓名對照，交由幼教系另外保管。要取得家長知情同意，以及幼兒適當的參與同意。
- **資料完整性**：只上傳完成的 session，寫入後不能修改。上傳失敗要保留在本機，可以重送。
- **可重現性**：題庫、模型、前端都要有版本號，記錄在每個 session 上。分析用固定的 random seed。
- **成本**：Firebase 只用免費的 Spark 方案（Hosting＋Realtime Database）；前端亦可部署至 Vercel Hobby。

---

## 9. 預期成果（Deliverables）

現有交付包括 Round 1 六模型比較、最終 LR 與遊戲原型。140 人為招募目標。本批 Round 1 比較使用 22 位幼兒，混合重訓另含 48 個模擬個案。Round 2 外部驗證與效度／效率報告仍待取得資料及確認分析設計。

1. 答對率預測模型，以及和基準模型的比較（含校準圖）。
2. 估計關卡難度和幼兒特定任務能力的 IRT 模型。
3. 有適性選題功能的平板遊戲原型。
4. 適性與固定測驗的比較報告（規劃中）。無獨立參考測驗，能力外部效度尚無驗證依據。

---

## 10. 風險與限制

- **每位孩子的題數少**：Round 1 每人只有 10 題，所以每個孩子的 θ 估計不確定性很大，但 140 人加起來足夠估計題目難度。要分開報告「題目參數」和「個人 θ」的不確定性。
- **招募不足**：如果實際人數遠少於 140 人，改用因素式（LLTM）或關卡層級的難度參數，不要估每一題的難度。
- **年齡範圍廣**：140 人的月齡差距可能很大。要檢查同一題對不同年齡的孩子難度是否一致（DIF 分析），也可以把 `age_month` 加進 θ 的 prior。
- **適性選題的空間有限**：10 題、5 個關卡的情況下，適性選題能調整的範圍不大，效率差異可能很小，要誠實報告。
- **練習效應**：兩輪是不同的孩子，所以沒有跨輪的練習效應；但 Round 2 每個孩子要連續做 A 和 B → 用 counterbalancing、兩個條件不出重複題，並在分析時檢查順序效應。
- **兩批孩子不一樣**：如果 Round 2 孩子的年齡分佈和 Round 1 差很多，外部驗證的結果可能變差 → 要比較兩批孩子的月齡分佈。
- **沒有 Authentication**：任何人都能寫入資料 → 用 rules 限制只能新增並驗證格式，分析前再檢查有沒有異常 session。
- **關卡順序假設**：如果 Round 1 的資料顯示預設的關卡順序和實際答對率不一致，要回報給幼教系，在 Round 2 前調整。
- 單一遊戲任務只能支持特定技能的估計。

## 附錄：第一版前端試玩範圍

題庫、語音、共同校準題與出題表均為原型素材，幼教系審查與 Round 1 正式出題排法仍為 **[TBD]**。Round 1 試玩使用事先產生的 140 份出題表，依第一至第五階段順序出題。Round 2 試玩可手動選擇 A→B 或 B→A。跨裝置的正式分派仍待研究團隊確認。

條件 B 使用 FR-9 的凍結 LR 與預設 92% 目標選題政策，測試版可比較 90%。正式版使用 Firebase RTDB 上傳，開發環境只使用 Emulator。試玩紀錄請使用虛構的施測資料。

### 語音交付（2026-11-23）

依使用者要求移除所有舊 TTS MP3，不生成新語音。題目文字唯一來源為 `content/question_bank.json` 的 `prompt_text`；`web/scripts/export-prompts.ts` 產生 `content/tts-scripts.tsv`（依 `prompt_text` 去重，每種指令一列，欄位為 `prompt_text`、`audio_paths`；多個路徑以 `; ` 分隔）。新音檔放在每題 `audio_ref` 指定的 `content/audio/` 路徑。缺音檔時顯示明確訊息並保持選項鎖定，不使用假計時或瀏覽器 TTS；補齊前無法完整試玩。

整合版使用新的本機佇列命名空間，舊模擬版 pending／receipt 不會被正式上傳流程讀取。

Firebase 上傳等待超過 15 秒時顯示失敗並保留 pending。SDK 尚在等待網路時，重送沿用同一筆寫入，避免重複新增。

為符合 TTS 服務要求，每種語音指令至少 10 個中文字（不計標點），並由題庫驗證程式檢查。指令採親切的「一起來找找看，…在哪裡呢？」，練習題為「一起試試看，點一下圓形吧！」；新版單特徵題保留原有文字；複合指令明確念出所有條件與連接詞。文字稿是給音檔製作者使用的衍生清單，遊戲仍只讀題庫。

歷史題庫 `prototype-0.3.2` 使用 16 個 MP3。現行題庫引用 39 個語音檔，從根目錄以 `npm run validate:audio --prefix web` 核對。

合併 main 後，根目錄與 `web/` 的 Firebase 部署入口均使用根目錄 `database.rules.json`；`web/database.rules.json` 保留相同安全規則，禁止使用限時開放讀寫的規則。

環境設定同時相容既有根目錄與 main 的 `web/` 配置：同一變數以 `web/` 的設定優先，未提供的值回退至根目錄；本機開發仍使用 Emulator，正式 build 依 `VITE_USE_EMULATOR` 決定連線目標。
