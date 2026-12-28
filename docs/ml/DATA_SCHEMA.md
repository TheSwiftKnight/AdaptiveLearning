# 施測資料契約與離線分析欄位

> `archive/` 不納入 Git；本文提及的本機快照僅供歷史追溯，其他組員不必取得。需要歷史版本時可查 Git history。現行開發與驗收不依賴 archive。
 
當前 ML 產物見 T4–T10 各節。§1–19 的前端／RTDB 來源證據主要來自 2026-12-02 audit (`8661ce295e36437765b28b3040d1a2065eeed6a6`)，及後續相容性補驗；SOURCE 行號、VERIFIED/UNKNOWN 均按原稽核時點解讀，不是本次重新驗證。當前題庫 `prototype-0.5.0`，正式題皆 9 選項；歷史版本分開。原快照與範例見 歷史資料契約（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DATA_SCHEMA.md`）。精確驗證規則見 [Validation Policy](VALIDATION_POLICY.md)，研究資格另見 [Research Decisions](RESEARCH_DECISIONS.md)。

## 1. Firebase RTDB Structure

```text
/children/{child_id}/created_at
/sessions/{session_id}/{session 欄位}
/sessions/{session_id}/responses/{1 … 10}/{response 欄位}
/selection_diagnostics/{session_id}  # B 場獨立選題診斷，不加入 session/response 或 Sheet 欄位
```

SOURCE：歷史 child/session 契約見 `web/src/firebase/index.ts`、`database.rules.json`。根層拒讀寫；記錄只准新增，無 Auth。child 與 session 是兩次獨立 set。題庫與模型由應用程式帶入。正式研究的平表粒度為一筆有效正式作答，主鍵為 (session_id, seq_num)；session_id 從路徑取出。SPEC §5.3 的 time_stamp 是 started_at 別名，RTDB 沒有獨立同名欄位。

2026-12-12 新增獨立 `selection-diagnostics-v1` 契約：型別見 `web/src/types/index.ts:SelectionDiagnostics`，操作與完整結構見 [LR 診斷保存與驗收](../game/LR_DIAGNOSTICS.md)。B 的十次選題保存當時全部候選、選中標記、機率、距離及特徵；`values` 中的缺值用字串 `missing`，`initial_seen.count=0` 時 `question_ids` 可因 RTDB 空集合語意而省略。診斷在完成十題及作答成功後獨立 set；不增加原 session、response、Sheet 欄位。原作答分析須匯出 sessions 子樹或用診斷報告工具拆分 root，不放寬 ML 的未知欄位及研究資格檢查。

## 2. Participant-level Schema

| 欄位 | 型別、合法域及單位 | 產生／儲存、缺值語意 |
|---|---|---|
| children 路徑鍵 child_id | string，Rules 要求 6 碼 [A-Z2-9] | `main.ts:213` 於設定產生，Round 2 同次流程沿用；首頁重開會配新代號。實作 alphabet 字串有 34 字元但使用 byte % 32，因此實際不會抽到末兩字元 8、9。不可用較窄字元集拒收歷史資料。 |
| created_at | number，伺服器 Unix epoch 毫秒 | `ensureChild:101` 在完整場次上傳前嘗試建立。Rules 只驗鍵存在，未驗型別。建立失敗被捕捉，不能因 participant 節點缺少便推定 session 無效。 |

age_month 每場存在 session；child 節點無月齡、施測者或作答陣列。本機 ChildProgress（`web/src/session/local.ts:6`）持有 round、assignment（從 0）、firstCondition?、seen、completed。這些是出題控制資訊，未上傳。

## 3. Session-level Schema

下表及 §4 的 **規則** 欄標示 RTDB 強制的最小條件。「無」表示前端仍可能必填，舊版／其他 writer 可漏寫。TS 的 number 要依產生方式另分整數與浮點。

| 欄位 | 前端型別與值域／單位 | 來源和意義 | 規則 |
|---|---|---|---|
| session_id（路徑鍵） | string，現行 32 碼小寫 hex | 每次開始用 16 random bytes；R2 兩場不同 | 只限節點新增，無格式檢查 |
| child_id | string，同 §2 | Setup 的匿名分組鍵 | 必有、string；未驗 regex／外鍵 |
| age_month | int，月；UI 36–71 | 選 3/4/5 歲 ×12 加 0–11 月；同次 R2 沿用 | 必有、number、24–96 含端點，未限整數 |
| round | int 1/2 | 設定決定研究輪次；正式入口強制 1 | 值 1/2 |
| condition | enum string R1/A/B | 該輪場次的出題方式 | 枚舉，不驗與 round 配對 |
| order_in_round2 | int 1/2 或 null | R2 場次位置；R1 草稿寫 null | 無 |
| started_at | int，裝置 epoch ms | 設定先賦值，呈現第一題正式題時覆寫，已排除教學 | 必有、number |
| ended_at | int，裝置 epoch ms | 第十題首次點選後進入 finish 即賦值 | 必有、number |
| uploaded_at | int，伺服器 epoch ms | uploadSession 於 set 附 serverTimestamp；草稿和 CompletedSession 無此欄 | 必有、number |
| bank_version | string，取載入題庫的版本 | 建立 draft 時從載入題庫複製。回接 metadata 的必要條件 | 無 |
| model_version | string 或 null | B 從 mockModel.model_version 複製；其餘 draft 寫 null | 無 |
| app_version | string，此版 0.1.0 | web/package.json 的 version；不同 commit 可能相同 | 無 |
| device | string | 開始時取瀏覽器 navigator.userAgent；自由文字 | 無 |
| responses | Record<string,Response> | draft 從空物件累積；完成時整場一次上傳 | 必有鍵 1–10、子鍵限此集合 |

SOURCE：`web/src/types/index.ts:30 Setup,57 SessionDraft,66 CompletedSession`；`web/src/main.ts:129,211–234 showSetup,315 showQuestion,436 finish`；`web/src/firebase/index.ts:73`；`database.rules.json:14`。UI 範圍外但在 Rules 內的月齡應標記版本／來源待查。device 不適合作為穩定的裝置或人員鍵。

## 4. Response-level Schema

每列描述所呈現題目的第一次有效點擊。下表共用來源 `web/src/types/index.ts:38 Response`、`web/src/main.ts:311,362–394 showQuestion`、`web/src/game/audio.ts:9,26–40 questionAudio`、`database.rules.json:17`。

| 欄位 | 前端型別、單位、合法域 | 產生時機／語意 | 規則 |
|---|---|---|---|
| response 路徑鍵 | string "1"…"10" | 作答時 String(seq) | 必為十個合法鍵之一 |
| seq_num | int 1–10 | 已有 response 數 +1，正式場內次序 | 必有 number，未驗等於鍵 |
| question_id | string | 呈題的 item_id。與 bank_version 合成查表鍵 | 必有 string |
| question_difficulty | int 1–5 | 題庫 level 的快照，離散設計關卡 | 無 |
| question_type | string，color/size/shape/hybrid/knowledge/logic | 題庫 question_type | 核對允許的正式題型 |
| n_options | int 3/6/9 | 呈題時選項數，推論 c=1/n | 目前正式題為 9，歷史資料依配對題庫可為 3／6／9 |
| selected_option | int 0…n_options−1 | 首擊在原始 options 陣列的位置 | 無 |
| selected_option_id | string，題內 ID | 被點選的 options[index].option_id | 無 |
| is_correct | boolean | selected_option_id 與 correct_option_id 相等 | 必有 boolean |
| response_time | 有限 number ≥0，秒 | 單調時鐘 performance.now() 減首次音訊 ended，再除 1,000；含首播後重播或停頓 | 必有 number ≥0 |
| audio_replays | int ≥0，次 | 首次 ended 後成功再次啟動播放的次數 | 無 |
| presented_at | int，裝置 epoch ms | 畫出題目後、開始播放前擷取 Date.now() | 無 |
| theta_before | 有限 number，能力尺度 | B 以先前作答 EAP 的平均；空 history=0，網格 [−8,8] | 無 |
| se_before | 有限 number ≥0，能力尺度 | B 的答前 posterior SD，初值 1 | 無 |
| p_predicted | 有限 number，機率 [1/n,1] | B 用 before θ、該關 b 與 n 預測本題 | 無 |
| theta_after | 有限 number，能力尺度 | B 加入本題 is_correct 後的 EAP 平均，網格同上 | 無 |
| se_after | 有限 number ≥0，能力尺度 | B 加入本題後的 posterior SD | 無 |

語音未播畢、重播中、播放失敗時答案按鈕鎖定；首擊後鎖定至轉題。RT 不含首播長度，也不是 epoch 時間差的直接量測。不存在錯誤點擊數、逐次 replay 時刻或點擊時刻。練習不進 responses，B 每場獨立 history。數值算法見 `web/src/adaptive/irt.ts:15,29`。

## 5. Question Bank Schema

`content/question_bank.json` 為版本化靜態資料（根物件包含 bank_version, items）。`web/src/types/index.ts:1–26 Features/Option/Item` 定義形狀；`web/scripts/validate-bank.ts:14–78` 驗證現版更窄的規格。

| 欄位 | 必要性與型別 | 值域、意義與儲存時機 |
|---|---|---|
| bank_version | 必填 string | 維護題庫時指定的非空版本；與 plan/model 相等；每 session 複製 |
| items | 必填 array<Item> | 61 題，含 1 題練習及 60 題正式 |
| item_id | 必填 string | 非空、版本內唯一；對應 response.question_id |
| level | 必填 int | 0 練習，1–5 正式；對應 response.question_difficulty |
| question_type | 必填 enum string | level 0 practice；正式 color/size/shape/hybrid/knowledge/logic |
| prompt_text | 必填 string | 實際語音文字，至少 10 個漢字；一個 audio_ref 對應同文 |
| audio_ref | 必填 string | 相對 content/ 的 audio/*.mp3，檔名小寫英數及連字號；多題可共用 |
| target_features | 必填 object，鍵為 Features 的子集 | 單特徵題指定條件，規則題使用空物件 |
| target_rule | 選用 object | 規則題使用遞迴 all/any 或 feature/value 葉節點 |
| options | 必填有序 array<Option> | 順序即呈現位置。長度等於 n_options。作答時無洗牌 |
| options[].option_id | 必填 string | 非空、題內唯一，與 selected_option_id 同層比對 |
| options[].features | 必填 object | 每個選項三個特徵都存在，用於 SVG 呈現及找唯一符合目標者 |
| features.color | 必填 enum string（當在 options 內） | red、blue、yellow、green |
| features.shape | 同上 | circle、square、triangle、star、heart、rabbit、watering_can、fish、umbrella |
| features.size | 同上 | small、medium、large；大小題只用 small/large，唯一最大或最小 |
| correct_option_id | 必填 string | 符合題目條件的唯一選項 ID，T3 依此與實際選項核對標籤 |
| n_options | 必填 int | `prototype-0.5.0` 的 L1–5 都是 9，L0 練習為 1。歷史正式題仍依相符版本使用 3／6／9。 |
| is_anchor | 必填 boolean | 跨 R1 計畫的共同校準題，練習必為 false |

VERIFIED 執行含音檔存在／非空檢查的 validator 成功，版本一致。本批正式研究使用的版本見 §19。

## 6. Complete Data Dictionary 的關聯與衍生欄

§2–5 涵蓋完整 RTDB 與題庫字典。離線 flatten 時，以 session 外層鍵及 responses 子鍵保留原始定位，複製同場月齡、輪次、條件、版本等，再依 (bank_version, question_id) 多對一 join 題庫；不可把 item_id 單獨當跨版主鍵。JSON 數字鍵在不同匯出／SDK 可能呈為 object 或按索引排列的 array（索引 0 可能為 null）；應保留實際鍵或索引後再檢查 1–10，不能先刪空再重編。本批實際匯出形狀見 §19。測試取值方式見 `web/tests/firebase.integration.ts:49–58`。

| 相關資料 | 欄位與用途 |
|---|---|
| 出題表 | web/src/setup/question-plans.json 的 bank_version、round1（140 個有序 ID 陣列）、conditionA（10 個 ID）；記錄表定安排，資料庫只存實際呈題。 |
| IRT 參數 | models/item_params_mock_v1.json 的 model_version、bank_version、difficulty_by_level（以關卡字串為鍵，值為連續 b）。檔名與 model_version 分別管理。 |
| 本機 receipt | 儲存 pending 內容與 uploaded_at；此時間來自 adapter 回傳的裝置時間，RTDB uploaded_at 才是伺服器值。 |
| Sheets 旁路 | session_id、tester_id、tester_name、completed_at（即 ended_at）、child_id、age_month、round、condition；接收端新增 received_at，兩個時間以台灣時區顯示。無逐題資料。不需要施測者姓名即可做主要分析。 |
| Baseline CSV | B 腳本接受 childId/ageMonths/questionId/skill/presetDifficulty/correct/seq/sessionId/isTestData 的別名；is_test_data 是外部平表旗標，非 RTDB 欄位。 |

SOURCE：`web/src/session/local.ts:73`、`web/src/session/tester-log.ts:5 TesterLog,16 createTesterLogStore`、`docs/google-sheets/Code.gs:48 appendRecord_,79 taiwanTime_`、`models/baseline/baseline.py:52–69`。

## 7. Required / Optional / Nullable

**應用層**要求 §2–5 表中列出的欄位，例外是五個 IRT 欄在 Response 型別為 optional，只有 B 寫入；order_in_round2、model_version 在 draft 可顯式 null。uploaded_at 直到上傳才存在，participant 建立也可能與 session 不同步。題庫物件沒有 nullable 欄。

**持久層**的 null 在 RTDB 表示沒有該子節點，因此 export 中 R1 的 order_in_round2/model_version、A 的 model_version 可缺鍵。B 的五個欄位在 Rules 都不強制；對現行前端產物則應全部存在。分開統計結構性缺值與應產生而遺失的值。Rules 未禁止 response 多出未定義的欄位，匯入時應保留來源版本資訊。

## 8. Data Types and Units

裝置及 server 的 *_at 都是 Unix epoch 毫秒；response_time 是秒；age_month 是整月；seq_num 為 1-based，selected_option 為 0-based；θ、b、SE 是 IRT 相對尺度，p 是機率。序號、關卡、年齡、選項位置、重播數應檢查整數；Rules 多數只驗 number。將布林與數字做顯式型別驗證後再進 CSV，避免把字串 "false" 當真值。

## 9. Round / Condition 差異

| 欄位／機制 | Round 1 | Round 2 A | Round 2 B |
|---|---|---|---|
| round、condition | 1、R1 | 2、A | 2、B |
| order_in_round2 | null／缺鍵 | 1 或 2 | 1 或 2，同孩子兩場互補 |
| model_version | null／缺鍵 | null／缺鍵 | mock-v2-five-stages（此快照） |
| 五個 IRT 欄位 | 省略 | 省略，可離線 replay | 五欄均記錄 |
| 題源 | 本機 assignment 對應固定 plan | 固定每關兩題 | 排除保留 A 題與 seen 後最大 Fisher information |
| 正式資料可用度 | 正式 UI 已開放，本批已確認 35 場 | 僅測試 UI 開放 | 僅測試 UI 開放 |

資料庫接受三種 condition，正式 UI 有更窄限制。現行 generated payload 的差異見 `web/src/main.ts:129,213,383`；分析時勿僅依有無 θ 欄推定輪次。

## 10. Data Validation Constraints

1. **結構**：逐 session 查必要型別、有限數、完整十鍵、非空 child_id 與版本，區別缺鍵與合法 null；依版本檢查 UI 值域。僅有 children 節點不算完成場。
2. **鍵與去重**：同份 export 的 RTDB 唯一路徑天然同鍵一值；合併多份 snapshot 時同 (session_id,seq_num) 可能再次出現。區分完全相同與同鍵衝突，另標記同孩子同條件多場、近同時間與題序。自動去重不能只用 question_id 或 child_id。
3. **候選資料品質指標**：依版本、round/condition、月齡、關卡／題型／anchor、場次位置統計完整度、曝光數、結果正負類、RT 分布與重播。樣本小時保留分母及孩子數。閾值、排除政策 [TBD]。
4. **驗證範圍**：Rules 阻擋缺少必要題鍵及不合法 n_options，但不驗證每個欄位、label 正確性或參與來源。離線檢查需區分 schema 違反與可疑但仍合法的觀測。

## 11. Cross-field Validation Rules

| 對象 | 檢核與解讀 |
|---|---|
| 時序 | response key == seq_num；按數值排 1–10，勿字典序排序。第一筆 presented_at 應接近 started_at，呈題時刻應在 started_at…ended_at 且隨題序遞增；裝置時鐘跳動需調查。uploaded_at 來自另一時鐘，延遲／時差不能直接視為作答時間。 |
| 題目與 label | 查相同版本 item；level>0、question_type、n_options 必須一致。用選項位置查 ID、用 ID 與正解重算 is_correct，檢查索引越界。舊版 join 不到時不可硬套新版。 |
| 場次與孩子 | round=1 ↔ R1，round=2 ↔ A/B；現行同場不重題。R1 單場應涵蓋五關；R2 同次流程同 ID／月齡，場次 1/2 各一，A/B 題不重複。查重做替換及未完成配對，不擅自刪除。 |
| IRT | B 首題 (θ,SE)=(0,1)，相鄰 before 應接前題 after；依 model_version 對應的 b、n、答前 θ 重算 p，依 prefix 重算 EAP。不能以新參數檢驗舊 logged p。 |
| 時間與重播 | RT 非負且有限，replays 非負整數；長尾與背景停留、重播相關，無既定上限。可比對相鄰呈題時距以發現單位異常，時鐘不同只能作異常訊號。 |

## 12. Missing Value Semantics

缺少第 k 題並非答錯；缺少歷史 RT／θ 並非 0。首題沒有 prior response，可明列 history_count=0。A、R1 本來無 logged θ；若離線產生 θ，記錄所用 fold／參數版本並與 logged 值區別。unknown bank_version 或 n_options 缺失時先標示，只有取得相符題庫才可回補。作廢及中途退出不留 RTDB 分母，無法用「無 session」辨別未參加、退出或待上傳。

## 13. Data Quality Risks 與上傳生命週期

`web/src/main.ts:66 attachDiscard,90 stopSession,436 finish,504 pagehide`、`web/src/session/local.ts:23 createLocalStore`：正式版逐題在記憶體及 localStorage 草稿暫存，tab 的 sessionStorage 追蹤 active-draft。長按三秒確認作廢或離開清除活動草稿；seen 在呈題時另存。第十題完成轉 pending，重送沿用同 session_id；成功後存 receipt、移除 pending。測試模式的作答及上傳為 no-op，但仍存本機分派進度。

同頁 inFlight 避免重複送，15 秒逾時不取消 SDK write。重載／跨分頁／receipt 寫入失敗可能留下無法判別的 pending；create-only 拒絕覆寫，無 client read-back。children 可孤立或缺漏。Sheets 另用 queue、鎖與 session_id 去重，未登記不表示 RTDB 遺失。這些都是 SOURCE／INFERENCE 的可能情形，實際發生率 UNKNOWN。

## 14. Synthetic JSON Examples

範例移至 原資料契約 §14（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/DATA_SCHEMA.md#14-synthetic-json-examples`）。不要以歷史範例代替當前 metadata。

## 15. Potential Static Features

答前可知 age_month、seq_num、question_type、level、n_options。版本化題庫也提供盤面變化維度、目標屬性、anchor 標記等候選特徵。歷史 XGBoost Baseline（`1f18222`）曾使用十欄，正式 T4 的欄序以本文 m2-v1 契約及其投影為準，共十個靜態欄與五個同場答前歷史欄。關卡、選項數、固定題序與 anchor 曝光有相依性，解讀模型時需檢查。child_id 僅用於分組，session_id 用於定位。是否納入額外盤面欄尚未定案。

## 16. Potential Historical Features

以 (session_id,seq_num) 排序，預測第 t 題只取 seq<t 的正確數／分母、累積正確率、最近 k 題、歷史平均 RT／重播數、使用凍結 b 的答前 θ/SE。空 prefix 記為 0 筆，平均值的缺失依模型決定處理方式。R2 各 condition 的能力從相同 prior 開始；跨場特徵不能默認合併。SPEC §7.1 的 cold-start 用 k=0/3/5 前綴評估剩餘題，需明定剩餘題評估時是否再更新與分母。

## 17. Prediction Target

一列一筆正式首次有效點選；y=is_correct，估計 P(y=true | 候選題、作答前可取得資訊)。`web/src/main.ts:365–391` 定義真值與 B 的 logged prediction。RT、所選選項與 after θ 會在此時才產生。輸出機率應可回對 session_id/seq_num 及模型版本，以便不同模型比較同一題。

## 18. Potential Data Leakage Risks

- 先依 child_id 分 fold；同孩子多場不可分開。重新編號造成的物理同人問題只能由施測流程佐證。任何 b、每關平均、歷史特徵所需人口先驗、補值器、調參與校準器應只用 training partition fit。
- 禁用當題 is_correct 衍生欄、所選選項、RT、replays、theta_after/se_after、全場正確率或結束時間作為當題特徵。B 的 before/p 本身反映特定選題模型，須審視部署可得性及參數是否含測試資料。
- 留 R2 A 作凍結後外部驗證；勿將其用於調參。B 的模型選題造成曝光偏差；同一題在不同條件被選中的機率不同。不同位置變體、anchor 重複及固定順序可能提高已知題目的泛化表現，評估需註明預測對象。

## 19. Actual Data 與 Source Code Schema 的一致性

| 資料 | 本次結果 | 可作何種判讀 |
|---|---|---|
| 真實 RTDB export | **2026-12-03 VERIFIED**。本次本機 root 有 children 與 sessions。40 場 responses 均為一基 array，index 0 為 null，index 1–10 對應 seq_num。 | 舊版 35 場 R1 為歷史開發驗收，退出新版研究。節點、外鍵、作答與原始 label 已對帳，計數見 [M1.1 最終驗收](DEVELOPMENT_PROGRESS.md#m11-最終驗收)。 |
| data/synthetic/round1_test_session.json | Milestone 1 實測版單場 payload，prototype-0.3.3。十題依 Round 1 第一份 plan，兩題答對。無 RTDB 場次鍵、children 節點或 uploaded_at。 | 用於 core 資料契約、版本題庫及 label regression。 |
| data/synthetic/completed_session.json | VERIFIED 為單個 session payload，舊版 prototype-0.1.0，含 10 筆、沒有 server uploaded_at，含一題 L6。十個題號中九個同名可在當時的題庫找到。 | 可檢查舊資料形狀，不能當現版 ground truth。Emulator 測試先以新 plan 重寫題號、選項與 label 再寫入。見 web/tests/firebase.integration.ts:37–48。 |
| baseline 模擬資料 | VERIFIED 預設 30×30 rows，實際每個假孩子分成 9/10/10/1 列四場；有現版沒有的題型與關卡。 | 適合測通舊 flat CSV 流程，不能作真實資料品質或模型效度證據。見 models/baseline/baseline.py:101 make_synthetic。 |

後續批次仍需保存交付範圍與對應部署快照。節點合法性、session 的 child_id 格式、外鍵存在性及依 session status 計算的 child 集合是四種不同的檢查。§11 的 R2 跨場配對與重題屬研究核對項目，現行 T3 只檢查場內重題及適用的跨場月齡／重複 R1。實際處置見 [m1-v2 規則表](VALIDATION_POLICY.md)，部署內容辨識見[版本保存規範](VERSION_MANAGEMENT.md)。

### M1.2 metadata 契約

正式題型為 color、shape、size、hybrid、knowledge、logic。正解依版本題庫的 correct_option_id 和所選選項決定。T1 保留原始版本和鍵，T3 以當前題庫驗證並整場隔離其他版本。品質報告保存 policy version、canonical bank/plan fingerprints、來源、輸入指紋及 metadata mode。

## T4 m2-v1 答前特徵

| Group | 欄位依序 | 型別與語意 |
|---|---|---|
| `static` | `age_month`, `question_difficulty`, `n_options`, `seq_num`, `type_color`, `type_shape`, `type_size`, `type_hybrid`, `type_knowledge`, `type_logic` | 10 個整數，分別為月齡、關卡、實際選項數、場內位置與固定題型指標。每個正式候選題恰有一欄指標為 1。 |
| `historical_basic` | `history_count`, `historical_accuracy`, `recent_accuracy`, `historical_mean_response_time`, `historical_mean_audio_replays` | 整數筆數，加上四個浮點平均值。答對率取同場前綴的 bool 平均，最近答對率取前綴最後至多三筆。RT 為秒，重播為每題平均次數。 |

空前綴的 `history_count` 為 0，四個平均值為 JSON `null`。Sequential 使用 Q1–Q(i−1) 預測 Qi。Frozen-prefix 使用固定的 Q1–Qk，候選 Q6–Q10 保留原 `seq_num`，預測間不更新前綴。兩種模式都透過 `build_one` 驗證場次、幼兒、題庫、round、condition 與題序。無需 fit 的欄位計算由 T4 執行，補值與縮放由後續訓練 fold 處理。

`features.jsonl` 以 `(session_id, seq_num)` 為鍵，依場次與數字題序排序。`child_id` 供分組，`question_id`、`question_type`、`is_anchor` 供追蹤及分析。`target.is_correct` 保存真值；`observation` 保存當題 `response_time`、`audio_replays`。模型向量只取 `features` 中 schema 明定的欄位；`static` 投影首 10 欄，`optimized` 投影 15 欄。`feature_schema.json` 保存模型欄位順序、型別、單位、缺值與視窗定義。`feature_report.json` 保存不含受測者 ID 的來源指紋、對帳計數與分布。

T4 對帳 `sessions.jsonl`、`cleaned.jsonl` 及 `quality_report.json`。只納入 T3 有效 R1 canonical 場次，每場十題。使用已驗證的 `bank_metadata`，檢查其題型、關卡與選項數和逐題值一致。正式版需符合 `eligible_formal_round1` 和當前版本防護；fixture／synthetic 用 `eligible_round1` 並保留來源。

## T10 Checkpoint A 實驗設定契約

`ml/configs/experiment_full.json` 為 `t10-experiment-v1` 工程範本。Python 入口為 `adaptive_ml.experiments.config.load_experiment_config(path)`。外部設定及巢狀物件採明確欄位契約，拒絕重複鍵、未知欄位、非法值與不完整設定。`document()` 回傳 resolved 設定，`fingerprint` 為其 canonical JSON SHA-256。Baseline 使用現行六模型、seed 42 與既有 T6/T7 設定身分，T10 seed 只控制 Tuned。Resolved 設定另保存 `m2-v1` schema、明確欄序及搜尋政策。

| 欄位 | 契約 |
|---|---|
| `schema_version`, `purpose` | `t10-experiment-v1`，`engineering` 或 `research`。Config 的資格預設為 false；研究 run 於驗證 current real、正式五折和 Full 六模型後取得資格。 |
| `baseline` | `training_budget` 與 `evaluation_profile` 各為 `full` 或 `smoke`，對應現行版本。T7 Sequential 為搜尋及比較的基準模式。 |
| `feature_sets` | 四個表格模型 ID 各有 1–16 個候選。每個候選為 `{"kind":"static"}`、`{"kind":"optimized"}`、`{"kind":"custom","columns":[...]}` 或 `{"kind":"ablation","base":"optimized","drop":[...]}`，`base` 亦可為 `static`。欄位只取完整 T4 的 15 欄，消融只能移除基底欄位。拒絕空結果、重複／未知欄名及同模型重複投影。所有結果依 T4 欄序正規化。Static XGBoost 只接受靜態欄。Mean／IRT 使用既有結構化輸入。 |
| `tuning` | `outer_folds`、`inner_folds` 為 2–5 的整數。範本為 5／4，Outer 須符合供比較的 T5 assignments，正式 outer 仍須五折。`seed` 為 uint32。`primary_metric` 為 `sequential_brier`（範本）或 `sequential_log_loss`，皆以合併的 inner validation 作答計算並最小化。 |
| `tuning.search` | `strategy` 為 `grid` 或 `random`，`max_trials_per_feature_set` 為 1–128。每個模型的每一項特徵投影均使用該模型家族的同一批超參數組合。Grid 要求笛卡兒積可全數納入預算。Random 由已排序的有限笛卡兒積等機率、不放回抽取至預算或上限，兩版 XGBoost 共用同一個家族抽樣序列。 |
| `tuning.spaces` | 必須含 `logistic_regression`、`random_forest`、`xgboost` 三組。每個參數給 1–64 個合法且互異的離散值。省略的維度沿用該 T6 profile 固定值；XGBoost 必須明示 `n_estimators`。 |

| 模型家族 | 可搜尋欄位與工程邊界（含端點，另有註明者除外） |
|---|---|
| Logistic Regression | `C` 1e-4–100；`class_weight` 為 `null` 或 `balanced`。固定 L2、`lbfgs` 與既有補值／縮放。 |
| Random Forest | `n_estimators` 整數 1–300；`max_depth` 整數 1–16；`min_samples_leaf` 整數 1–50；`max_features` 為 `sqrt`、`log2` 或 `null`；`class_weight` 為 `null` 或 `balanced`。 |
| Static／Optimized XGBoost | `n_estimators` 整數 1–profile 的 `max_rounds`（Full 500、Smoke 20）；`max_depth` 整數 1–8；`learning_rate` 0.001–1；`min_child_weight` 0–100；`subsample`、`colsample_bytree` 大於 0 且至多 1；`reg_lambda`、`reg_alpha`、`gamma` 0–100。Tuned 依固定輪數評估及 refit。 |
| Per-level Mean／IRT | 無搜尋維度。沿用平滑、固定猜測參數及 IRT 校準配置。 |

B 以相同的 inner splits 評估各候選。GroupKFold 使用不打亂分組。搜尋以 `(seed + family_offset) % 2**32` 初始化各家族的 PCG64，LR／RF／XGBoost 的 offset 依序為 0／1／2，所有 outer folds 重用同一批候選。Tuned 估計器以 `(seed + outer_fold_id + inner_fold_id + 1) % 2**32` 作 inner seed，以 `(seed + outer_fold_id) % 2**32` 作 outer refit seed。Mean／IRT 使用 Baseline 的 fold seed。全資料搜尋的 seed 規則由 C 定義。精確同分時先取較少欄位，再依含 `feature_names` 和 `parameters` 的 canonical 候選 JSON 位元組升序。折數／訓練資格不符、fit 失敗或預測非有限值時中止並保留診斷。

T8/T9 現行 v1 Bundle 依 registry 的固定投影驗證；自訂投影已由 C 的 v2 版本支援。交接身分需綁定 T4／題庫、T5／T7 比較、完整資料搜尋、選定模型及其欄序、超參數、適用的固定輪數和人工核准。新 Bundle 應保存明確有序欄名及 fitted preprocessing，reload 核對欄數、欄序與模型狀態。T9 在既有答前特徵建構後按 Bundle 欄序投影，並驗證空／非空歷史、缺值、重載與推論 parity。既有 v1 Bundle 仍由固定投影的版本路徑重載。

## T10 Checkpoint B Tuned 產物

Python 入口 `adaptive_ml.experiments.nested.run_nested_training(features_dir, folds_dir, config, out, progress=None)` 接受 A 已解析的 engineering 或 research 設定，核對 T4 和 T5 產物及實際外折數，回傳 `run_report.json` 內容。`progress` 可傳入接收已完成操作事件的函式。各 outer fold 的搜尋只接收該折 train rows；每個候選的評估以該折 inner validation 的逐題分數合併計算，按作答列加權。所有候選各自全新 fit 前處理及模型。Outer test 只在各模型已選定並重訓之後用於 OOF 與重載對照。Tuned XGBoost 的 `n_estimators` 即單一候選及其勝出重訓的固定輪數。

| 路徑 | 內容 |
|---|---|
| `manifest.json`, `experiment_config.json` | `t10-tuned-artifacts-v1` run 身分、用途及資格標記、T4 dataset、T5 split、resolved config、有序 inner split／模型指紋、OOF 語意指紋、逐檔 SHA-256。重跑身分排除成本與進度的執行時間。 |
| `inner_splits/fold_<id>.json` | 每個 outer fold 的共用 inner validation assignments，保存匿名幼兒與作答鍵、outer train 指紋及 T5／config 綁定。 |
| `<model>/fold_<id>/search.jsonl` | 每個完成候選的 ID、實際欄序、超參數、pooled Brier／Log Loss、主要分數及逐內折的 seed、計數和警示。固定 Mean／IRT 沿用 T6 配置與種子。 |
| `<model>/fold_<id>/fold_manifest.json` 及模型檔 | 該折勝出設定、明確欄序、完整外折重訓配置、實際輪數、診斷、模型 bytes 與 codec 綁定。沿用 T6 JSON 或 joblib codec。 |
| `<model>/oof_predictions.jsonl` | T6 OOF 列格式，涵蓋六模型的所有共同 held-out 作答鍵。IRT 保留答前 θ／SE。 |
| `progress.jsonl`, `run_report.json` | 已完成的 fit／評分／重載等操作、已完成與計畫 fit 數、逐階段耗時、環境、T4/T5 原檔雜湊、候選與 OOF 計數及重載容差。 |

`adaptive_ml.experiments.artifacts.load_tuned_fold_model(run_dir, model_id, fold_id, expected_run_fingerprint=…, trusted_local=True)` 核對版本、設定及切分綁定和模型雜湊後重載。`predict_records(records)` 重用實際欄序與已擬合的前處理，對 IRT 使用既有 sequential replay。成功 run 經 OOF 覆蓋與重載對齊核對後原子發布。失敗會在同層 `.t10-*` 暫存內保留已完成的候選與 `failure.json`，其中含操作、fold、模型、候選（適用時）及錯誤訊息。T6 固定 Baseline 與 T8/T9 v1 各自沿用原有載入入口。

## T10 Checkpoint C 比較、核准與交接

`adaptive_ml.experiments.evaluation.run_comparison(...)` 以可信本機 T6 Baseline、B 的 Tuned run、T4 及 T5 為輸入。預設 `both`，並支援 `sequential` 與 `cold-start`。兩組先對相同作答鍵、外折、幼兒、真值及情境做覆蓋核對。各自保存原 T7 的 canonical 指標、校準、Bootstrap CI 和離線 HTML／CSV／SVG 到 `baseline/`、`tuned/`。根目錄的 `paired_comparisons.{jsonl,csv}` 保存各模型各情境的 Tuned 減 Baseline，`paired_bootstrap_intervals.{jsonl,csv}` 保存 pooled 95% CI。兩組共用同一組幼兒 bootstrap 重數。`fold_settings.jsonl` 保存每折的特徵欄序、超參數、選定輪數及搜尋結果，`search_cost.json` 保存 B 實測成本。`t10-comparison-v1` manifest 綁定 T4／T5、實驗設定、兩組 run 和逐檔雜湊。

`adaptive_ml.experiments.approval.run_final_tuning(...)` 讀取匹配的六模型 Sequential 證據與明示 `model_ids`。以完整 T4 訓練集、原 inner 折數與相同 GroupKFold、候選及排序規則重跑搜尋。Final CV 在既有 inner seed 公式使用 outer coordinate 0，勝出模型的全量 Refit 用 T10 seed，固定 Mean／IRT 用 Baseline seed。`t10-final-tuning-v1` 保存 `assignments.json`、各選定表格模型候選紀錄、模型清單與勝出設定，分數標記 `tuning_only`。時間與進度獨立於確定性的 final tuning 指紋。固定模型可單獨選取。

| Manual Approval 欄位 | 契約 |
|---|---|
| `schema_version` | `t10-manual-approval-v1` |
| `decision`, `reviewer`, `review_reference` | 人工提供 `approved`、非空審核人及非空審核紀錄參照。`approval_request()` 只回傳待核准欄位。 |
| `binding` | 綁定 `dataset`、`feature_raw_sha256`、`experiment`、`comparison`、`final_tuning_fingerprint`、`models`、`selections`。每筆表格模型勝出紀錄含實際欄序、超參數與 XGBoost 固定輪數。固定模型的 selection 為 `null`。 |

`adaptive_ml.delivery.refit.refit_approved_models(...)` 重核實際資料、比較／搜尋證據與核准 binding。預設讀取 FinalTuningRun 下的 `approval.json`（腳本），內部計算核准指紋；若傳入 `expected_approval_fingerprint` 則必須相符。核准使用 canonical JSON 指紋和明示信任，審核人身分由外部紀錄確認。Research Refit 使用合格當前 Real R1 並要求 purpose 與 Experiment 一致。Synthetic／Fixture 只可產出 Engineering Bundle。

核准後的 Refit 使用 `t8-approved-refit-v2`，透過原 `export_model_bundle` 輸出 `t8-engineering-bundle-v2`，Research v2 保留六模型 training configuration，以 `approval.binding.models` 與 manifest 模型清單記錄交付子集。保存核准證據、特徵欄序、原生或已擬合的前處理與固定輪數。發布前以相同案例比較原始與重載模型。T9 依 manifest 欄序投影，`t9-inference-v1` 請求／回應契約可用於兩版 Bundle。既有 `generate-inference-vectors.py` 針對 v2 產出 `t9-cross-language-v2`，含每個表格模型的實際有序輸入，以及空歷史、三題 Sequential 與三題 Frozen-prefix 的機率及適用的 θ／SE。v1 Bundle 與 v1 vectors 保持原格式。

## T5 共用 outer folds

`adaptive-ml split` 以同一目錄的 `features.jsonl`、`feature_schema.json`、`feature_report.json` 為輸入。讀取時核對逐題鍵、幼兒及場次識別、欄位和型別、來源、題庫版本、列數、人數、場次數、標籤與正式資格統計，並重算 schema 與資料集指紋。`real` 額外比對當前驗證政策及可信的題庫／出題表版本和指紋。逐題特徵、真值及觀測沿用 T4。

| 產物 | 契約 |
|---|---|
| `child_folds.jsonl` | 每個 `child_id` 唯一一筆，欄位 `child_id`、`test_fold`，依 `child_id` 升序。 |
| `response_folds.jsonl` | `(session_id, seq_num)` 唯一，欄位 `session_id`、`seq_num`、`child_id`、`test_fold`，依幼兒、場次、數字題序升序。每列 `test_fold` 和幼兒對照一致。 |
| `split_report.json` | `split_configuration` 保存模式、折數、調整原因、演算法與套件版本。`input_provenance` 保存來源、T4 版本、正式資格和原檔／語意指紋。`dataset_summary` 保存總數和 assignment 筆數，`folds` 保存各折診斷，另有 `integrity_checks` 與 `fingerprints`。 |

`formal` 預設五折，至少需要五位幼兒。`smoke` 接受 2–5 折，實際折數取請求值和幼兒數的較小值，至少兩折。兩種模式的 `test_fold` 均從 0 起算。一折的 train 集合由所有 `test_fold` 與該折不同的列組成。`formal_protocol` 表示採用正式五折規格，`formal_research_eligible` 與 `formal_round1_eligible_sessions` 表示原資料資格，fixture 與 synthetic 的正式資格為 false／0。

新建 `split_configuration.algorithm` 為 `adaptive_ml.data.group_kfold.PortableGroupKFold-v1`。分組依幼兒筆數降序，同筆數時依 `child_id` 降序；每次放入當前筆數最少的折，同量取較小 fold ID。Inner 與 Final Tuning 的 assignments 同樣保存 `algorithm`。舊 `sklearn.model_selection.GroupKFold` 分組可依原 assignments、配置及指紋重載；新的演算法身分會產生新的 split 指紋。

每折保存 train/test 幼兒、場次、列數、正誤數與答對率、關卡及題型分布。關卡 1–5 和六個題型保留零計數，歷史資料觀察到第六關也記錄。月齡統計以逐題列為權重，提供月齡計數及最小值、最大值和平均值。單類和缺關警示保存在 `warnings`。彙總報告省略幼兒或場次識別，逐筆對照留在 Git 忽略的資料目錄。

```python
from adaptive_ml.data.split import load_splits

split = load_splits("run/features", "run/folds")
train_records, test_records, train_children, test_children = split.get_fold(0)
```

`build_splits(input_dir, *, mode="formal", n_splits=5, current_metadata=None)` 在記憶體產生 `SplitResult`。`load_splits(input_dir, folds_dir, *, current_metadata=None)` 回傳相同介面的結果，核對對照鍵、各折互斥、完整 out-of-fold 覆蓋與語意指紋。`load_feature_dataset(input_dir, *, current_metadata=None)` 也可單獨核對並讀入 T4 產物。Python API 的 `current_metadata` 可由呼叫端提供可信的 `(bank_path, plans_path)`，預設使用 repo 文件。六個模型由 `load_splits` 共用 outer folds，需 fit 的前處理、調參及校準皆限制在該折 training data。

## T6 訓練產物

| 路徑 | `t6-artifacts-v1` 契約 |
|---|---|
| `training_config.json` | 解析後的 `t6-config-v5`（歷史產物保留 v4），含 purpose、已選模型的固定排序、budget、master seed、seed policy、共用政策、六模型固定設定及重載容差對照。 |
| `training_report.json` | `run` 保存用途、預算、請求和完成模型、折數、完成狀態、config 指紋及比較資格。 `inputs` 保存來源、資料資格、場數、T4/T5 身分及原檔雜湊。 `environment` 保存實測 Python、套件、OS、CPU、Git revision 及 thread 環境變數。 `models` 保存欄位、設定、警示、路徑及筆數。 `folds` 保存各折計數、標籤分布、seed、耗時及 fit 診斷。 `integrity` 保存 OOF、隔離、跨模型對齊及重載檢查。 |
| `manifest.json` | 記錄 `test_only`、資料集與 split 指紋、設定指紋、各模型逐折 identity、各 OOF 語意指紋、run 語意指紋和產物 SHA-256。 |
| `<model_id>/fold_<fold_id>/fold_manifest.json` | 保存 schema version、模型和折 ID、資料集和 split 綁定、訓練 identity、輸入契約及 feature set、固定欄序和欄數、seed、train/test 幼兒與作答數、設定、實作版本及所需套件版本、codec 格式、run-relative 路徑、模型原檔 SHA-256 及診斷。結構化輸入可使用 `null` 欄序與欄數。 |
| `<model_id>/fold_<fold_id>/<model-artifact>` | Mean 保存 `parameters.json`（`per-level-mean-json-v1`），LR／RF 保存完整 `pipeline.joblib`（`sklearn-pipeline-joblib-v1`），兩版 XGBoost 保存最終重訓的原生 `model.json`（`xgboost-json-v1`）。IRT 保存 `parameters.json`（`per-level-irt-json-v1`）。Checkpoint A 注入測試使用 `test_model.json`（`test-probability-json-v1`）。 |
| `<model_id>/oof_predictions.jsonl` | 每個 model 各一份，逐題保存 `model_id`、`fold_id`、`session_id`、`seq_num`、`child_id`、`y_true`、`p_predicted`。IRT 在同列的 `diagnostics` 物件中保存 `theta_before` 和 `se_before`。 |

OOF 例（測試替身）如下。

```json
{"model_id":"test_static","fold_id":0,"session_id":"example-session","seq_num":4,"child_id":"EXMPLE","y_true":1,"p_predicted":0.72}
```

Run-level 鍵為 `(model_id, session_id, seq_num)`。每個請求模型的 `(session_id, seq_num)` 必須完整匹配 T5 的 test assignment，並與 T4 的 child、標籤一致。T7 可用這組鍵連接題型、關卡及其他 T4 欄位。`y_true` 為整數 0 或 1，`p_predicted` 為有限數字且可等於 0 或 1。IRT 的答前能力為有限數字，SE 非負，每場首題為 (0,1)。跨模型對齊沿用共同鍵、fold、child 和標籤。報告保存彙總人數，逐筆 OOF 留在受控資料目錄。

T6 報告的 `input_artifact_raw_sha256` 保留本次載入的 T4 三檔及 T5 三檔原始 SHA-256。`t5_build_time_feature_raw_sha256` 保留 T5 建立當時的 T4 三檔 SHA-256。透過語意驗證的換行或列序變更可讓這兩組 T4 雜湊不同。

Mean 的參數文件 `t6-per-level-mean-v1` 保存「1」至「5」各關的筆數、答對數、機率、全域後備機率、缺關清單及平滑政策。訓練診斷另記各關答錯數及套用平滑的關卡。LR／RF 逐折保存欄名、類別計數、補值統計、整欄缺失名稱、實際參數及警示。LR 另記 scaler 的 mean、scale、迭代數與收斂狀態。RF 另記樹數、fold seed 及深度摘要。診斷以字串 `"NaN"` 記錄 imputer 使用的缺值標記。

XGBoost 的 `training_diagnostics` 保存內切幼兒與作答數、兩側標籤計數、`inner_split_fingerprint` 與涵蓋檢查、驗證輪數上限、patience、最佳輪次、log loss、實際探索輪數、是否提早停止、固定輪數原因、所選輪數及完整重訓的幼兒數、作答數與 booster 輪數。跳過探索時，最佳輪次及 log loss 為 `null`，探索輪數為 0。外折計數、欄序、模型與折識別及套件版號沿用既有欄位。報告每折另記 `reload_verified`、`reload_max_abs_probability_difference` 與 `reload_absolute_tolerance`。

IRT 讀取已驗證的 Round 1 T4 列，按幼兒分組做校準，按同場的數字題序重播。候選題使用場次身分、題序、正式難度 1–5 和該題選項數 3、6 或 9。歷史另外包含先前作答的布林標籤。參數 schema `t6-per-level-irt-v1` 保存模型 ID、五個關卡字串鍵及有限 b、固定 profile、解析後設定指紋與 `fit_diagnostics_ref`。同折 manifest 的 `training_diagnostics` 保存各關類別計數、目標分解、收斂、最終梯度、難度順序、Hessian 與 `b_local_sd`、警示、重播及場次重置計數。重載驗證重做整折重播，報告另記 `theta_reload_max_abs_difference` 與 `se_reload_max_abs_difference`。同樣使用 `atol=1e-12, rtol=0`。含 IRT 的 run 另有 `irt_sequential_integrity`。既有 `comparison_complete` 只在研究用途完成時為 true。

```python
from adaptive_ml.models.artifacts import load_fold_model
from adaptive_ml.models.config import load_training_config
from adaptive_ml.models.inputs import project_matrix, positive_class_probabilities
from adaptive_ml.models.train import run_training
```

- `load_training_config(path, *, purpose, models=None)` 回傳 `TrainingConfig`，其中 `models` 可指定設定檔中的非重複子集。`project_matrix(records, feature_set)` 依 T4 欄序產生 NumPy float64 並保留缺值為 NaN。`positive_class_probabilities(classes, matrix, expected_rows)` 核對正類索引、形狀、筆數及範圍。
- `run_training(features_dir, folds_dir, config, out)` 驗證共享輸入並發布一個新的目錄，回傳 run 摘要。Registry 的 factory 取得已解析設定與 fold seed。Fit 收到 `TrainingInputs(values, targets, groups, fold_id)`，可回傳 JSON 診斷及 `warnings` 字串陣列。Predict 收到已投影的答前資料。Runner 完成推論後才由同一批 test rows 配對標籤。
- `load_fold_model(run_dir, model_id, fold_id, *, expected_dataset, expected_split)` 使用可信的 dataset/split 指紋、registry codec、版本、路徑與 SHA-256 驗證折模型，呼叫端需確認本機模型來源可信。發布前以重載模型重算 held-out 預測並與 OOF 逐筆比對。

## T7 評估產物

`run_evaluation(features_dir, folds_dir, training_dir, config, out)` 接受固定工程 profile、已綁定的 T4／T5 和 `t6-artifacts-v1` 目錄，回傳所請求模式的完成摘要。模型子集僅影響輸出與比較範圍。所有宣告模型仍須有完整 OOF、fold model 及合法 metadata。

每列包含 `schema_version="t7-artifacts-v1"`、`scenario="sequential"`、`k=null` 和 `scope`／`scope_id`。Pooled 與 fold summary 的 `scope_id=null`，fold 使用從 0 起算的整數，level 使用 1–5，child 與 session 使用既有匿名字串 ID。所有列保存非負整數 `row_count`、`child_count`、`session_count`、`positive_count`、`negative_count`。Fold summary 的分母是該模型的 pooled support，另存有效／未定義折數。所有數值為有限 JSON numbers。無法定義的指標和差值為 JSON `null`，並有具體 `reason`，如 `empty_subset`、`single_class`、`constant_logit`、`complete_separation`、`quasi_complete_separation` 或 `insufficient_defined_folds`。各欄為必填。

| 檔名 | 主鍵（以下各鍵之前皆有 scenario、k、scope、scope_id） | 其餘欄位與語意 |
| --- | --- | --- |
| `sequential_metrics.jsonl` | `model_id, metric, statistic` | `statistic` 為 `point`、`mean` 或 `sample_sd`。 `value` 為 float 或 null，`reason` 為 string 或 null。 `valid_fold_count`、`undefined_fold_count` 僅在折摘要為整數，其他 scope 為 null。 |
| `paired_comparisons.jsonl` | `left_model_id, right_model_id, metric` | `left_value`、`right_value`、`delta` 為 float 或 null，`delta=left_value-right_value`。 `direction` 為 `higher`、`lower` 或 `ideal`。 `ideal_value` 為 0、1 或 null。 `reason`、`left_reason`、`right_reason` 記錄未定義的來源或為 null。 |
| `calibration_bins.jsonl` | `model_id, bin_id` | `bin_id` 從 0 依機率由低至高排列，邊界為 float。保存 `lower_bound`、`upper_bound`、`interval_closure`、箱內 `count`、`child_count`、`positive_count`、`mean_predicted_probability`、`observed_positive_rate`、`requested_bin_count`、`actual_bin_count`、`boundary_policy`。首箱為 `[]`，後續為 `(]`。空 scope 有 0 個有效箱。整箱加權可重建 ECE。 |
| `probability_histogram.jsonl` | `model_id, bin_id` | 固定十個等寬箱，`bin_id=0..9`。 `lower_bound`、`upper_bound`、`interval_closure`、箱內 `count`、`requested_bin_count`、`actual_bin_count` 及 `boundary_policy`。前九箱為 `[)`，末箱為 `[]`，包含機率 1。零計數箱保留。 |
| `entity_summaries.jsonl` | `model_id` | `scope=child` 或 `session`。 `child_id` 記錄所屬幼兒，`row_count` 為實際作答數，`session_count` 為實際場數。 `brier_sum`、`log_loss_sum` 為有限浮點加總，`correct_prediction_count` 為整數。此表可重組 additive loss 的分子與分母，留在受控的評估目錄。 |

Reliability 表的 `child_count` 與 `positive_count` 為箱內分母。其 `row_count` 及 `session_count`／`negative_count` 來自整個 scope。所有 JSONL 採主鍵升冪及 canonical JSON。 `manifest.json` 保存 schema、逐表主鍵、列數、canonical 語意指紋，以及每個輸出檔的 raw SHA-256。 `evaluation_config.json` 保存實際解析後的模型集合與政策。 `evaluation_report.json` 保存 scope 或六模型覆蓋狀態、來源及正式評估資格、未請求配對、undefined 計數及 XGBoost 各折 seed、內切 diagnostic、fallback 與選輪。 `status=completed` 表示此次 sequential request 完成。

### Cold-start 評估

`--mode cold-start` 發布下列兩張表，`--mode both` 同時發布 Sequential 表。兩表沿用 `t7-artifacts-v1`、canonical JSONL 與 manifest 雜湊，固定 `scenario="cold-start"`、`k=0/3/5`。

| 檔名 | 主鍵 | 其餘欄位與語意 |
| --- | --- | --- |
| `cold_start_predictions.jsonl` | `scenario, k, model_id, session_id, seq_num` | `seq_num=6..10`。每個模型與 k 完整涵蓋相同的 held-out keys，`fold_id`、`child_id`、`level`、`y_true` 對應 T4／T5；`p_predicted` 為有限的 [0,1] 機率。IRT 的 `theta_before`、`se_before` 為固定前綴的 EAP 結果，k=0 為 (0,1)；其他模型兩欄為 null。逐題表留在受控評估目錄。 |
| `cold_start_metrics.jsonl` | `scenario, k, scope, scope_id, model_id, metric, statistic` | 欄位同 Sequential 指標表。每個 k 各有 pooled、fold、level、fold_summary 及 `scope=seq`（`scope_id=6..10`）。逐題序 ECE 使用至多五個等頻箱，其餘 scope 沿用 Sequential 的箱數與規則。 |

報告的 `cold_start` 記錄前綴長度、目標題序、逐 k 共同分母、預測總列數、共同覆蓋及通過跨 k 檢查的靜態模型。`evaluated_oof_count` 計入的仍是 Sequential 預測，Cold-start 列數另記於 `cold_start.prediction_count`。

### Bootstrap 與離線報告

各模式都發布 `bootstrap_intervals.jsonl`。含 Sequential 的模式也發布 `calibration_intervals.jsonl`。兩表採 `t7-artifacts-v1`、canonical JSONL、主鍵排序及語意指紋。區間欄位為 `ci_lower`、`ci_upper`、`replicate_count`、`valid_replicates`、`undefined_replicates`、`ci_reason`。有效次數為 0 時，兩端為 null，`ci_reason=no_defined_replicates`。原始點估計未定義時另以 `reason` 記錄。

| 檔名 | 主鍵（以下各鍵之前皆有 scenario、k、scope、scope_id、model_id） | 其餘欄位與語意 |
| --- | --- | --- |
| `bootstrap_intervals.jsonl` | `comparison, reference_model_id, reference_k, metric` | 僅 `scope=pooled`。`comparison` 為 `model_metric`、`model_pair` 或 `prefix_pair`。點估計與兩側在 `point_estimate`、`left_value`、`right_value`。差值為左減右。單模型列的參考欄及 `right_value` 為 null。跨 k 比較的 `k` 為較長前綴，`reference_k` 為較短前綴，兩側 `model_id` 相同。模型配對沿用既定方向，Cold-start 的 `reference_k=k`。每列保存完整的樣本分母、指標方向及理想值。 |
| `calibration_intervals.jsonl` | `bin_id` | 原 `calibration_bins.jsonl` 的所有列及欄位，加上固定原箱的 `observed_positive_rate` 區間。某次重抽後箱內無觀察值時，該次為未定義。 |

`evaluation_report.json` 的 `bootstrap` 保存抽樣政策與兩表列數。`presentation` 保存報表版本及入口。`report/index.html` 以相對路徑載入 `tables/*.csv` 和 `figures/*.svg`。CSV 以原精度輸出彙總欄位，null 使用空白，HTML 對應顯示 NA。`report/` 只用 canonical 彙總資料及已驗證的實驗中繼資料，不含 `child_id`、`session_id`、個別作答及本機來源路徑。`manifest.json` 為所有發布檔保存 raw SHA-256。

## T8 Checkpoint A 工程重訓

`delivery.refit.refit_models(features_dir, config, *, xgboost_rounds=None)` 讀取三份 T4 特徵產物及完整十題的 Round 1 場次，使用已驗證的 Engineering `TrainingConfig` 指定模型及預算。XGBoost 輪數對照的鍵必須等於此次配置的 XGBoost 模型集合。輪數須為 1 至 profile `max_rounds` 的整數。各模型以 `master_seed` 建立新實例。

記憶體結果包含 `t8-refit-v1` 配置、T6 配置及重訓配置各自的指紋、T4 來源與版本身分、三個輸入檔的 SHA-256、人場題數與標籤統計。各模型回傳已 fit 的實例、診斷、實作版號與套件版號。本機 T4 目錄路徑只在記憶體中供輸出位置檢查。

## T8 Checkpoint B Engineering Bundle

`delivery.bundle.export_model_bundle(result, out, *, bank)` 接受可信的 `refit_models` 結果與相同版本及指紋的題庫 JSON 物件，回傳已發布的 manifest。目的地須為 T4 目錄之外的新路徑。匯出先寫同檔案系統的暫存目錄，再以原子、不覆寫的重新命名發布。

| 檔案 | 內容 |
|---|---|
| `manifest.json` | `t8-engineering-bundle-v1`，`status=complete`、`purpose=engineering`、`intended_use=local_python_inference`、`formal_research_eligible=false`。包含 T4 來源、題庫／計畫／特徵資料集與 schema 身分、T4 三檔 SHA-256、T6 與 refit 配置指紋、Python 版本及以模型 ID 索引的 codec、實作／套件版本、輸入契約、前處理與檔案路徑。 |
| `feature_schema.json` | 經 T4 指紋核對的 Feature Schema。各模型的實際欄序、維度及缺值處理以 manifest 的模型項目為準。 |
| `refit_config.json` | Checkpoint A 的實際全量重訓配置。外層 `seed` 與 `xgboost_rounds` 記錄重訓時使用的值。內層 T6 配置供來源及模型參數綁定。 |
| `training_summary.json` | 幼兒數、場次數、作答數及正誤合計。 |
| `inference_examples.json` | 以綁定題庫建立的虛構 `empty_history` 及 `three_response_prefix`。欄位對應 T4 的 profile、history、candidate 物件。 |
| `models/<model_id>/` | Logistic Regression／Random Forest 的 `pipeline.joblib` 內含 fitted 前處理。兩款 XGBoost 的 `model.json` 保存 native missing split directions。Mean／IRT 使用 `parameters.json`，IRT 包含五關參數與 EAP profile。各模型的 `summary_path` 指向合計診斷。IRT 沿用 codec 內的 `fold_manifest.json#training_diagnostics` 相對引用，該檔承載全量重訓診斷。 |

`artifact_raw_sha256` 以相對 POSIX 路徑綁定每個發布檔案，manifest 本身由 `bundle_fingerprint` 綁定。計算指紋時，取 manifest 移除 `bundle_fingerprint`、`model_version` 後的 canonical JSON 做 SHA-256。整個 Bundle 的 `model_version` 為 `t8-eng-<bundle_fingerprint>`，多模型 Bundle 以 `models` 下的 model ID 指定候選模型。選取子集時只發布指定模型的模型檔與診斷。

v1 來源限 Synthetic／Fixture，Bundle 只保存合計統計及虛構示例，不含來源路徑、逐筆訓練特徵或實際的幼兒／場次身分。SHA-256 用於完整性核對。包含 joblib 的產物僅適用於可信本機載入。TypeScript 部署格式待確認。

### v3：真實資料選參、混合資料重訓的 LR 交付

`t8-engineering-bundle-v3` 使用 `t8-augmented-refit-v1` 配置。`tuning_provenance` 與 `approval.binding` 綁定真實幼兒調參資料；`target_binding`、manifest 的 `input_provenance` 與 `input_raw_sha256` 綁定混合重訓資料。`cohort` 保存真實／模擬場次數及保留的真實特徵指紋。匯出前逐筆核對真實作答與答前特徵，並確認新增模擬個案的幼兒代碼互斥。Bundle 使用 `purpose=engineering`、`formal_research_eligible=false`，只包含 Logistic Regression。

遊戲檔 `game-logistic-regression-v1` 由已重載的模型匯出：`model_version`、`bank_version`、`ordered_feature_names`、`imputer_statistics`、`scaler_mean`、`scaler_scale`、`coefficients`、`intercept`、`positive_class=1` 與 `parameters`。各欄依序補值、標準化，再計算線性分數與 sigmoid；相同版本的 `t9-cross-language-v2` 向量核對特徵順序及候選題預測。當前交付詳見 [Final Model Handoff](FINAL_MODEL_HANDOFF.md)。

## T8 Checkpoint C Bundle 驗證與重載

`delivery.reload.validate_model_bundle(path, *, expected_model_version, bank, trusted_local=True)` 回傳驗證後的 manifest，驗證階段不呼叫模型 codec。`delivery.reload.load_model_bundle` 使用相同參數完成驗證後，依 model ID 回傳已擬合的 T6 模型物件。兩者支援六模型及合法的非空模型子集。

呼叫端須從可信匯出紀錄取得預期的 `model_version`，並確認 Bundle 位於載入期間穩定的可信本機目錄。逐檔 SHA-256 與 manifest 指紋用於完整性及版本綁定，本機信任由呼叫端確認。驗證要求完整的檔案清單、固定相對路徑、相符的題庫及特徵契約、與用途相符的配置與來源（工程使用 Synthetic／Fixture，研究交付限合格 Real v2），以及精確相符的 Python 實作／版本和各模型依賴版本。符號連結、Windows reparse points、路徑逸出與額外檔案皆拒絕。

重載直接使用 fitted 模型及其前處理，無須讀取 T4 原始產物。測試使用兩種歷史情境比對存檔前後機率，並比對 sklearn fitted 前處理及 IRT 五關參數、p、θ、SE。重載比對的 `rtol=0`，兩款 XGBoost 的 `atol=1e-7`，其他模型及 IRT 診斷的 `atol=1e-12`。IRT Python／TypeScript 契約比對使用絕對誤差小於 `1e-6`。

## T8 Checkpoint D CLI 與驗收產物

`adaptive-ml refit` 先在新 Bundle 的暫存目錄完成完整性檢查、模型重載及 Prediction Parity，再原子發布，沿用 `t8-engineering-bundle-v1`。成功的 stdout JSON 含 `model_version`、`models`、`purpose=engineering`、`formal_research_eligible=false` 與 `prediction_parity=passed`。Parity 使用 Bundle 的兩個虛構情境，含 IRT 五關的 p、θ、SE。驗證失敗時結束碼為 2 且不發布 Bundle。

`validate-bundle` 核對完整性與環境，`reload-bundle` 另重建 fitted 模型。兩者依賴外部匯出紀錄的預期版本和明示的本機信任，成功時輸出 `status=passed`、`model_version`、`models`。這兩個指令只讀取 Bundle。

Synthetic run 的 `engineering-bundle-<budget>/` 為可供 T9 重用的工程輸入，版本另記在 `logs/Refit-<budget>.log` 與 `report.txt`。`engineering-bundle-repeat-<budget>/` 供逐檔重現性比對，可與其他中間產物在成功後清理。主 Bundle、報告、日誌及驗收證據保留。

## T9 Checkpoint A 推論契約

`t9-inference-v1` 每次對一個 Bundle 內的模型、同一場次與目前題序的一組候選題建立推論輸入。`InferenceContract(path, expected_model_version=…, bank=…, trusted_local=True)` 沿用 T8 的唯讀 preflight，從可信匯出紀錄取得預期版本，核對逐檔雜湊、執行環境、Bundle 來源與用途、題庫版本及題庫指紋。契約保留已驗證的題庫快照。合格 Real v2 回應沿用 Bundle 驗證後的用途與資格。

| `InferenceRequest` 欄位 | 型別與驗證 |
|---|---|
| `model_id` | Bundle manifest 中的模型 ID。 |
| `child_profile` | `age_month` 為 24–96 整數，`context` 含非空的匿名 `child_id`、`session_id`、綁定的 `bank_version`，以及合法的 `(round, condition)` 組合 `(1, R1)`、`(2, A)` 或 `(2, B)`。 |
| `response_history` | 按題序排列的 `HistoryResponse`。每筆含相同 `context`、`question_id`、`seq_num`、題內合法的 `selected_option_id`、有限非負的 `response_time`（秒）及非負安全整數 `audio_replays`（最大 2⁵³−1）。同場題目各出現一次，題序自 1 起連續。 |
| `candidate_question_ids` | 非空且不重複的題庫 `item_id` 序列，與歷史題目互斥。歷史與候選皆限第 1–5 關。 |
| `seq_num` | 整數 1–10，整批候選共用此原場次題序。歷史題序須早於此值。 |
| `mode` | 預設 `sequential`，歷史必須完整覆蓋 Q1 至上一題。`frozen_prefix` 可使用更短的連續前綴，含空前綴，並保留候選原題序。 |

Python 的歷史與候選序列使用 tuple，跨語言資料形狀使用 array。`prepare(request)` 從題庫補上題型、關卡及實際格數，以選項 ID 和正解推導歷史 `is_correct`，產生 T4 的 `PriorResponse` 和同一位置的 `CandidateQuestion`。候選只傳題號，輸入無候選正誤、RT 或重播次數。跨場、不同幼兒、不同題庫或條件、當題／未來作答及不合法題目會使整批輸入拋出 `ValueError`。

輸出 `InferenceResult` 含 `schema_version`、`model_id`、Bundle 的 `model_version`、`seq_num`、`purpose`、`formal_research_eligible`（Engineering 為 false，Research v2 為 true）、`predictions` 與 `irt`。每筆 `predictions` 含 `question_id` 和有限的 `p_correct`（0–1），順序及數量對應候選。共用 `model_version` 適用於整批。IRT 的 `irt` 含共用的有限 `theta_before` 與有限非負 `se_before`，其他模型的 `irt` 為 `null`。空歷史的既有 IRT prior 為 θ=0、SE=1。

## T9 Checkpoint B Python 推論

`adaptive_ml.delivery.inference.InferencePredictor(path, expected_model_version=…, bank=…, trusted_local=True)` 在初始化時驗證並載入 Bundle，支援六種模型及 Bundle 中合法的模型子集。`predict(request: InferenceRequest) -> InferenceResult` 每次只採用該請求攜帶的歷史，沿用已載入模型與題庫快照。

分關平均與表格模型沿用 T4 `build_one` 和 T6 模型輸入投影。表格缺值由 T6 投影轉成 NaN，再由已擬合的 sklearn pipeline 或 XGBoost 原生缺值路徑處理。IRT 將同場答前作答投影為 IRT observations，每批共用一次 EAP，再以凍結的分關難度及各題選項數計算機率。

## T9 Checkpoint D CLI 與驗收產物

`adaptive-ml predict --input <bundle> --expected-model-version <version> --trusted-local --request <file|->` 讀取一個 JSON 請求，`-` 代表 stdin。欄位同 `InferenceRequest`，歷史與候選用 JSON array，省略 `mode` 時採 `sequential`。重複鍵、未知欄位及非法 JSON 常數會被拒絕。`--bank` 預設指向 repo 當前題庫。成功輸出一筆 JSON `InferenceResult` 到 stdout，退出碼為 0。Bundle 或請求拒絕時 stderr 會有 `adaptive-ml:` 訊息，退出碼為 2，stdout 留空。

Synthetic 驗收依 budget 使用 `engineering-bundle-<budget>/`，並從 `logs/Refit-<budget>.log` 取得獨立版本。主向量為 `inference-vectors-<budget>.json`，重建比對用 `inference-repeat-<budget>/vectors.json`。`logs/Verify-Inference-<budget>.log` 記錄 CLI 重播、向量雜湊與拒絕檢查。Cleanup 保留主 Bundle、主向量、既有正式證據與 `evidence/inference.txt`，清除列入白名單的重建目錄。`logs/Verify-Retained-Inference-<budget>.log` 記錄移除中間產物後的雜湊核對及獨立 IRT 重播。`-ReuseBundleRun` 使用可信本機驗收目錄中的既有 Bundle 與匯出紀錄，將 T9 結果寫入新的 run。
