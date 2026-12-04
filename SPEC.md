# SPEC — Adaptive Learning Companion (Group 10)

> 來源：`docs/Adaptive_Learning_Companion_Proposal_中文版.pdf`
> 狀態：Draft v0.5（2026-12-03）。標記 **[TBD]** 的地方要等團隊（尤其是幼教系）確認。

---

## 1. 專案概述

這是一個在**平板**上玩的網頁版圖片選擇遊戲（有 3、6、9 格）。遊戲會用語音念出指令，例如「請找出紅色的」，幼兒依照指令點選圖片。

系統會記錄每一筆作答，然後：
- 用機器學習預測幼兒在某一題答對的機率。
- 用 IRT 估計幼兒在「依特徵辨識圖形」這項任務上的能力 θ。
- 依照 θ 做**適性選題（Adaptive Testing）**。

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
施測設定另提供七位施測者必選選單：蔡佳蓁、江映柔、程湘妘、王芹婷、李湘芸、黃湘岑、林冠呈。Round 2 第二場沿用施測者；此資訊只存本機與 Google Sheets 登記表，不加入 Firebase payload。

1. **施測者設定畫面**：
   - 每次從首頁進入都是一位新孩子，不需操作任何代號欄位。Round 2 在同一次進入流程中接續第二場。
   - 用按鈕選擇 3、4 或 5 歲，再用下拉選單選擇 0–11 個月。儲存時換算為總月齡。
   - 目前僅開放 Round 1 正式蒐集：正式版的 Round 2 顯示為停用，附上「目前僅開放 Round 1」，開始施測時亦強制使用 Round 1。測試版仍可選擇 Round 2，第一場開始前手動選擇 A→B 或 B→A，設定畫面顯示目前的條件與場次。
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

### FR-5 關卡難度重設（2026-12-03）

試測發現 3–5 歲幼兒幾乎全對，重新設計 `prototype-0.4.0`，不沿用先前降低難度的設計。保留 60 題正式題（每關 12 題）與第零關；每個 session 仍為 10 題。

| 關卡 | 選項數 | 任務與干擾 |
|---|---|---|
| 0 | 1 | 圓形操作練習，不納入 IRT |
| 1 | 3 | 單一顏色／圖案／大小辨識，顏色、圖案、大小同時變化 |
| 2 | 6 | 同類任務，增加搜尋量與重複干擾特徵 |
| 3 | 9 | 原有辨識任務集中到前三關；另加入四隻腳／兩隻腳／有翅膀的動物特徵辨識 |
| 4 | 9 | 兩條件 AND；干擾項包含只符合第一條件與只符合第二條件的選項 |
| 5 | 9 | 三條件 AND，或兩組雙條件的 OR；提供只差一個條件的相近干擾項 |

每一正式題的三種視覺維度都變化，且每個選項的完整外觀組合不重複。

`prototype-0.4.1` 補充：Level 1–3 的純顏色題，錯誤選項須使用至少兩種非目標色；Level 2–3 使用全部三種非目標色，各色數量差不超過 1。正解、位置、圖案、大小與語音指令維持不變。

`prototype-0.4.2`：純大小題及含大小條件的複合題，所有選項僅使用大／小，不含 medium。純大小題找最大時只有正解為大，其餘全小；找最小時只有正解為小，其餘全大。複合題保留各條件的近似干擾，只有完整符合條件的選項為正解。若合併尺寸造成錯誤選項外觀重複，僅調整該錯誤選項顏色來保留外觀差異。顏色題與圖案題等未詢問大小的題目仍可保留中尺寸。大小面積比例維持小／中／大 = 45%／70%／100%。所有題目只有一個正解，沿用第一次點擊計分。OR 使用「…，或是…，找到其中一種就點它」，兩組完整條件中只有一組出現在盤面，避免多個合法答案。

動物用明確的狗、貓、馬、鴨、雞、魚、蝴蝶 SVG；四足動物畫出四隻腳，鴨／雞畫出兩隻腳及翅膀，蝴蝶畫出翅膀與六隻腳。特徵定義由前端固定目錄提供，題庫規則使用 `legs` / `wings` 判斷，不依賴顏色或畫面尺寸推測動物知識。依使用者確認，這版不納入「比你大／跑很快」。

所有正式題使用新題號 `v4_levelN_XX`；舊資料必須依 `bank_version` 分開分析，不將舊題的作答或難度參數直接套用。出題表重新產生，仍為 140 份、每份 10 題、涵蓋五關。模型版本同步更新但只保留模擬值，尚未校準；難度順序與鑑別度須用新試測結果檢驗，不能由設計直接宣稱成立。

新指令匯出至 `content/tts-scripts.tsv`，必須補齊對應錄音後才能完整施測；沿用指令使用原有音檔，新指令使用新路徑，不以舊錄音代替。正式採用前的幼教系題目／語音／適齡性審查 **[TBD]**。Round 2 正式開始後凍結規則不變。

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
- FR-7.2 建議的排法：依第一至第五階段順序（3→6→9→9→9 格）。**[TBD]**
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
- FR-8.4 每個條件都從相同的初始 θ（prior）開始，只用該條件裡已經作答的資料更新 θ。
- FR-8.6 條件 A 的固定題組在 5 個關卡之間要平衡，而且所有 Round 2 孩子都做同一份題組。這樣才能拿來做 §7.1 的外部驗證，也能和條件 B 公平比較。
- FR-8.5 模型和題目參數用 Round 1 結束時凍結的版本，並記錄 `model_version`。

### FR-9 適性選題引擎（條件 B）
- FR-9.1 流程：出題 → 記錄作答 → 更新 θ（用 EAP，並算出 SE）→ 預測候選題的答對率 → 選下一題 → 重複，共 10 題。
- FR-9.2 選題規則：在這個孩子沒做過的題目中，選 **Fisher information 最大**的那題。因為有猜對的機率（見 §6 任務 B），資訊量最大的題目會比目前 θ 稍微難一點，不是剛好等於 θ。同一關卡有多題時，隨機挑一題。
- FR-9.3 每一步的 θ、SE、所選題目和預測機率都要記錄下來。
- FR-9.4 選題邏輯寫在前端（`web/src/adaptive/`，純函式），模型參數從凍結的 `models/item_params_vX.json` 讀取。

---

## 5. 資料設計

### 5.1 題庫：`content/question_bank.json`

| 欄位 | 型別 | 說明 |
|---|---|---|
| `item_id` | string（唯一） | 題目代號，例如 `color_shape_003` |
| `level` | int | 關卡 0–5 |
| `question_type` | string | `practice` / `color` / `size` / `shape` / `knowledge` / `logic`（`hybrid` 保留相容歷史紀錄） |
| `prompt_text` | string | 實際念給孩子聽的指令，例如「請找出紅色的」 |
| `audio_ref` | string | 音檔路徑，例如 `audio/color_shape_003.mp3` |
| `target_features` | object | 單特徵題的條件；規則題為空物件，不同時使用兩種判斷方式 |
| `target_rule` | object（選用） | 遞迴條件：`{"all":[規則,…]}` 為 AND、`{"any":[規則,…]}` 為 OR，葉節點 `{"feature":"color","value":"red"}`；可用 color/shape/size/legs/wings |
| `options` | array | 所有選項。陣列順序就是畫面上的位置（0 起算） |
| `options[].option_id` | string | 題內唯一，例如 `"A"` |
| `options[].features` | object | 例如 `{"color":"red","shape":"circle","size":"large"}`，前端依此畫出 SVG |
| `correct_option_id` | string | 正解的 `option_id` |
| `n_options` | int | 1、3、6 或 9 |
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
| `n_options` | int | 3、6 或 9 |
| `selected_option` | int | 實際點的位置（0 起算） |
| `selected_option_id` | string | 點到的 `option_id` |
| `is_correct` | bool | 是否答對 |
| `response_time` | float | **秒**，從第一次語音播完到點擊 |
| `audio_replays` | int | 重播次數 |
| `presented_at` | number | 題目出現的時間（ms epoch） |
| `theta_before`, `se_before`, `p_predicted`, `theta_after`, `se_after` | float | 只有條件 B 才有 |

### 5.3 分析用格式（一列 = 一次作答）
- 匯出時把 session 的欄位（`child_id`、`age_month`、`round`、`condition`、`started_at`…）**複製到每一列 response**，變成一張平的表。
- 每一列的欄位包含：`child_id`、`age_month`、`response_time`、`session_id`、`time_stamp`（= `started_at`）、`question_difficulty`、`is_correct`、`question_type`、`question_id`、`selected_option`、`seq_num`。
- 匯出腳本：`ml/scripts/export_rtdb.py`。它用 Admin SDK 和 service account 讀取資料，金鑰**不進 git**。也可以從 Firebase Console 手動匯出 JSON。

?? ML pipeline ??????????????????????? `bank_version` ???????????????????????????????? metadata fingerprints ?????????????????????????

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

- 不允許從前端讀取、覆寫或刪除，資料只能由 Admin SDK 匯出。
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
| IRT（見任務 B） | **主要方法**，也用來做能力估計和選題 |
| Random Forest | 非線性比較 |
| XGBoost | 非線性比較 |

候選特徵：`age_month`、`n_options`、`question_type`、`level`、到目前為止的答對率、目前的 θ̂、最近 k 題的表現、平均 `response_time`、`seq_num`。
**注意**：特徵只能用該題**之前**的作答，不能偷看未來。

Round 1 離線特徵契約 `m2-v1` 固定為 10 個靜態欄及 5 個同場答前歷史欄。空歷史的計數為 0，平均值保留缺值。訓練資料逐題使用完整前綴，cold-start 可固定前 k 題（k = 0、3、5）作為 Q6–Q10 的共同歷史。正式特徵只接受與當前題庫及出題表指紋一致的 T3 合格資料。欄位契約見 [ML Data Schema](docs/ml/DATA_SCHEMA.md)。

Round 1 的分關平均只使用難度。Logistic Regression 與 Random Forest 均使用全部 15 個答前特徵，逐折以訓練資料估計中位數，Logistic Regression 再逐折標準化。固定設定及例外處理見 [ML Research Decisions](docs/ml/RESEARCH_DECISIONS.md)。

Static XGBoost 使用 10 個靜態欄位，Optimized XGBoost 使用全部 15 個答前欄位，由 XGBoost 原生處理缺值。兩者在每個外折的訓練集合內共用按幼兒分組的 80／20 驗證切分，各自依驗證 log loss 選擇輪數，再用完整外折訓練集合從頭重訓。外折測試資料僅供最終預測與 OOF 對照。內切資料不足時採預定固定輪數，外折訓練標籤只有一類時停止訓練。

### 任務 B：能力估計（IRT，固定猜測參數）

選擇題可以用猜的答對：3 宮格猜對的機率是 1/3，6 宮格為 1/6，9 宮格是 1/9。標準的 Rasch 模型沒有考慮這點，對低能力的孩子會**系統性低估答對率**，校準圖也會因此偏掉。所以用固定猜測參數的版本：

```
P(correct) = c + (1 - c) · 1 / (1 + exp(-(θ - b)))      c = 1 / n_options（固定，不估計）
```

**難度 b 的參數化**，以下三種都試，用 §7.1 的指標比較：
1. **因素式（LLTM）**：`b = β_grid[3、6 或 9] + β_rule[單特徵／動物特徵／AND／OR]`，視覺變化維度在新版全為 3，不另估其係數；資料量小時優先考慮此簡化模型。
2. **每關一個 b**：`b_level`，共 5 個參數。
3. **階層式**：`b_item = b_level + ε_item`，其中 ε ~ N(0, σ²)，讓資料少的題目往該關卡的平均值縮。

**估計方式**
- Round 1：用全部作答資料估計 b 和 θ，建議用 Bayesian 方法（例如 PyMC 或 NumPyro）或 MML。
- 線上（條件 B）：b 固定，θ 用 EAP 估計，prior 為 N(0, 1)。
- 每個 b 都要回報不確定性（SE 或 posterior SD）。
- 也要和「沒有猜測參數的標準 Rasch」比較，作為對照實驗。

### 非 ML 基準
- 固定選題（條件 A）
- 規則式調難度：例如答對兩題升一關、答錯一題降一關（模擬比較用）

---

## 7. 評估（Evaluation）

### 7.1 評估一：答對率預測（**目前優先**）

**目的**：判斷模型預測「某個孩子在某個難度的題目上會答對的機率」準不準。

**資料切分（避免資料洩漏）**
- 正式研究用 **五折 GroupKFold，以 `child_id` 分組**。六種比較模型共用同一份 T5 outer fold assignments，同一個孩子的所有場次都進入同一個 test fold。T5 以 T4 特徵資料集的語意指紋綁定切分；小樣本 smoke 模式供工程驗證。產物使用從 0 起算的 fold ID。詳見 [ML Data Schema](docs/ml/DATA_SCHEMA.md)。
- **新孩子情境（cold-start）**：test 的孩子先用前 k 題（k = 0、3、5）估 θ，再預測剩下的題目。對 k 畫一條學習曲線。k = 0 表示只用月齡和題目特徵來預測。
- 140 位孩子做 5-fold，每個 fold 的 test 約有 28 位孩子、280 筆作答。
- 題目參數 b 只能用 train fold 的資料估計。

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

1. 答對率預測模型，以及和基準模型的比較（含校準圖）。
2. 估計關卡難度和幼兒特定任務能力的 IRT 模型。
3. 有適性選題功能的平板遊戲原型。
4. 適性 vs 非適性測驗在效度與效率上的實驗報告（含效果量與不確定性）。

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

條件 B 使用模擬題目難度及 §6 的 IRT 機率與 EAP。正式版使用 Firebase RTDB 上傳，開發環境只使用 Emulator。試玩紀錄請使用虛構的施測資料。

### 語音交付（2026-11-23）

依使用者要求移除所有舊 TTS MP3，不生成新語音。題目文字唯一來源為 `content/question_bank.json` 的 `prompt_text`；`web/scripts/export-prompts.ts` 產生 `content/tts-scripts.tsv`（依 `prompt_text` 去重，每種指令一列，欄位為 `prompt_text`、`audio_paths`；多個路徑以 `; ` 分隔）。新音檔放在每題 `audio_ref` 指定的 `content/audio/` 路徑。缺音檔時顯示明確訊息並保持選項鎖定，不使用假計時或瀏覽器 TTS；補齊前無法完整試玩。

整合版使用新的本機佇列命名空間，舊模擬版 pending／receipt 不會被正式上傳流程讀取。

Firebase 上傳等待超過 15 秒時顯示失敗並保留 pending。SDK 尚在等待網路時，重送沿用同一筆寫入，避免重複新增。

為符合 TTS 服務要求，每種語音指令至少 10 個中文字（不計標點），並由題庫驗證程式檢查。指令採親切的「一起來找找看，…在哪裡呢？」，練習題為「一起試試看，點一下圓形吧！」；新版單特徵題保留原有文字；複合指令明確念出所有條件與連接詞。文字稿是給音檔製作者使用的衍生清單，遊戲仍只讀題庫。

新版 16 個 MP3 已由使用者提供並補齊，與題庫 `prototype-0.3.2` 對應；舊 TTS 不再使用。

合併 main 後，根目錄與 `web/` 的 Firebase 部署入口均使用根目錄 `database.rules.json`；`web/database.rules.json` 保留相同安全規則，禁止使用限時開放讀寫的規則。

環境設定同時相容既有根目錄與 main 的 `web/` 配置：同一變數以 `web/` 的設定優先，未提供的值回退至根目錄；本機開發仍使用 Emulator，正式 build 依 `VITE_USE_EMULATOR` 決定連線目標。
