# m1-v2 作答驗證政策

適用於本機 `adaptive-ml ingest` 與 `validate`。版本見 [版本保存規範](VERSION_MANAGEMENT.md)，本次交付見 [調參報告](FINAL_TUNING_REPORT.md)。

## m1-v1 與 m1-v2

一般 CLI 使用 m1-v2，新增 knowledge、logic，題庫和作答共用正式題型集合。practice 限 0 關單選項，練習作答整場隔離。正解依所選選項 ID 與 correct_option_id 回算。

CLI 只載入一份題庫。其他版本記 unknown_bank_version 並整場隔離，缺版號走必填檢查。m1-v2 僅以已載入版本做跨場月齡與重複 R1 待覆核，當前版本內即使另有錯誤仍參與。相同 session_id 的去重及衝突檢查維持全輸入範圍。Python 的 ValidationPolicy("m1-v1") 保留原四題型和全輸入跨場覆核。其他完整性規則沿用，報告標註實際政策。

## 規則表讀法

「必填」包括缺鍵與顯式 null。整數使用 Python `type(x) is int`，因此 bool 和 1.0 不通過。有限數接受 finite float 或絕對值小於 10 的 308 次方的整數，排除 bool。epoch 為 0 至 2 的 53 次方減 1 的整數毫秒。非空字串經 strip 檢查，查表仍使用原字串。

SM 表示缺鍵／null 為 `missing_session_field`、其他非法值為 `invalid_session_field`；RM 對應 `missing_response_field` 與 `invalid_response_field`。Q1–Q4 是依欄位是否適用決定的四條規則。warning 與 structural 均可與同場的 error 並存。

位置前綴 I、V、L 分別是 [ingest.py](../../ml/src/adaptive_ml/data/ingest.py)、[validate.py](../../ml/src/adaptive_ml/data/validate.py)、[cli.py](../../ml/src/adaptive_ml/cli.py) 在 T1–T3 commit `05d6b02` 的行號。測試欄的簡稱依 [ingestion 測試](../../ml/tests/test_ingest.py)、[validation 測試](../../ml/tests/test_validate.py)、[生成器與異常測試](../../ml/tests/test_synthetic.py)、[CLI 測試](../../ml/tests/test_cli.py) 與[相容性 regression](../../ml/tests/test_policy_compatibility.py) 的測試情境標示；「正常」表示只有合法路徑覆蓋。

| Rule ID | Scope | Field | Validation Condition | Issue Code | Severity | Disposition | Exclusion Scope | Code Location | Test Coverage |
|---|---|---|---|---|---|---|---|---|---|
| D01 | Dataset | source_kind | 每次 ingest 明示 fixture、synthetic 或 real；多批 validate 必須同種類 | 無 | 例外 | 終止命令 | 整批無發布 | I104、V105 | CLI（來源綁定）；混批未專測 |
| D02 | Dataset | 來源 sidecar | 明示或同名 manifest 的來源與 input_sha256 必須吻合；多個輸入不可共用 --manifest 或 --session-id | 無 | 例外 | 終止命令 | 整批無發布 | I114、L29 | CLI |
| D03 | Dataset | JSON | 讀 utf-8-sig，不能解析即 failed input；非有限 number token 保留標記，數值欄由 T3 拒收 | invalid_json | error | quarantine；input_failed | 失敗輸入 | I39、I131 | 壞輸入、欄位 |
| D04 | Dataset | envelope | auto 要求 root、single、sessions 三者唯一命中；明示格式仍要求外層 object、root sessions 為 object | ambiguous_format、invalid_envelope | error | quarantine；input_failed | 失敗輸入 | I77、I145 | 壞輸入、結構 |
| D05 | Dataset | root | 無場次或有額外 root 欄位，各記診斷；空批可產出空 cleaned | empty_sessions、unknown_root_field | warning | retain | 無 | I157、V160 | 壞輸入；額外欄位未專測 |
| D06 | Session／Response | 額外欄位 | 未知欄保留在 metadata 或 raw_response 與 presence，僅已知欄進入平展欄位 | unknown_session_field、unknown_response_field | warning | retain | 無 | I189、I233、V160 | 未專測 |
| D07 | Dataset／Session | JSON 重名鍵 | 保留首值與衝突證據；可定位者隔離該場，無法定位的非 children 重鍵傳給該批所有場 | duplicate_json_key | error | quarantine | 整場 | I39、I244、V160 | 重鍵 |
| D08 | Child | children 子樹重鍵 | root 格式下 children 子樹重鍵，停用該批 child map 核對 | duplicate_json_key、children_check_unavailable | warning | retain | 無 | V168 | 未專測 |
| D09 | Dataset | raw 檔案 | 依 summary 分批切 rows 與 sessions，總列數須吻合；此步僅核對數量 | 無 | 例外 | 終止命令 | 整批無發布 | L75 | CLI 正常，錯量未專測 |
| D10 | Dataset | bank registry | 設定檔須為唯一鍵 JSON object；每個版本為非空字串、registry key 等於 snapshot 版本，重複版號即錯 | 無 | 例外 | 終止命令 | 整批無發布 | I68、V94、V105 | 版本、重版 bank |
| D11 | Dataset | items | 非空 list，每項為 object，item_id 為非空字串且版內唯一 | 無 | 例外 | 終止命令 | 整批無發布 | V50 | 生成正常，壞設定未專測 |
| D12 | Dataset | options／正解 | 非空 list，每個 option 為 object，option_id 非空且題內唯一；n_options 為整數且等於長度，正解是選項之一 | 無 | 例外 | 終止命令 | 整批無發布 | V60 | 生成正常，壞設定未專測 |
| D13 | Dataset | level／type／anchor | 練習題為 0/practice/1 選項；正式題 level 為整數 1–6、color/size/shape/hybrid/knowledge/logic、3/6/9 選項；is_anchor 為 bool | 無 | 例外 | 終止命令 | 整批無發布 | V71 | 生成、六關 |
| D14 | Dataset | plans registry | plans 可省略；每份有唯一非空 bank_version，對應已載入的 bank | 無 | 例外 | 終止命令 | 整批無發布 | V115、L124 | 混版、重版 plans |
| D15 | Dataset | round1 plans | 非空 list；每份 10 個不同的版內題號且 levels 集合恰為 1–5；存為 tuple 集合，整份清單的排列不影響 membership | 無 | 例外 | 終止命令 | 整批無發布 | V81 | plans membership、六關 |
| D16 | Dataset | 政策與輸出 | 長 RT 門檻須為正有限數；輸出目錄須全新；讀寫、設定錯誤終止命令 | 無 | 例外 | 終止命令 | 整批無發布 | V26、L129 | CLI 部分 |
| C01 | Child | children root | root 明示 children 卻非 object 記 invalid_children；無可用 map（含 single/subtree）記 unavailable | invalid_children、children_check_unavailable | warning | retain | 無 | I157、V179 | 結構、Fixture 部分 |
| C02 | Child | 節點與 created_at | key 全字串符合 [A-Z2-9]{6}，節點為 object，created_at 為 epoch；任一失敗對該節點報一次 | invalid_child_node | warning | retain | 無 | V10、V184 | 生成正常，非法節點未專測 |
| C03 | Child | 外鍵 | 只在 map 可用且 session child_id 已符合六碼時查節點；缺節點僅警告 | missing_child_node | warning | retain | 無 | V190 | 混版 |
| C04 | Child | 未引用節點 | 仍驗節點合法性；合法但未被引用不影響任何場次，無專用 issue | 無 | — | 正常處理 | 無 | V184 | 混版 |
| C05 | Child | 同 ID 不同月齡 | 同一合法 ID 非 alias 場次的整數月齡多於一種，所有相關場次待覆核 | child_age_conflict | pending | review | 整場待覆核 | V219 | 身分時序 |
| C06 | Child | 多場 R1 | 同一合法 ID 有多個非 alias R1，每個相關 R1 待覆核 | multiple_round1_sessions | pending | review | 整場待覆核 | V219 | 身分時序 |
| C07 | Child | 報表分母 | children.read 及各 status 是由 sessions 引用的合法格式 ID 集合；同 ID 可分屬不同 status | 無 | — | 正常處理 | 無 | V414 | 混版部分 |
| S01 | Session | payload | 每個場次節點須為 object | invalid_session | error | quarantine | 整場 | I176 | 壞輸入 |
| S02 | Session | session_id | 取外鍵或 single 的 --session-id，須非空；僅 single fixture 可生成 canonical payload 指紋 ID；不限制 32-hex | missing_session_id | error | quarantine | 整場 | I177 | 交付鍵、Fixture |
| S03 | Session | 內外 ID | 若有內嵌 session_id 須與交付鍵相同；--session-id 僅能用於 single（參數誤用為設定錯） | session_id_conflict | error | quarantine | 整場 | I152、I183 | 交付鍵 |
| S04 | Session | child_id | 必填非空字串且 fullmatch [A-Z2-9]{6} | SM | error | quarantine | 整場 | V247 | 混版、壞 metadata |
| S05 | Session | age_month | 必填整數 24–96（含端點） | SM | error | quarantine | 整場 | V247 | 壞 metadata；端點未專測 |
| S06 | Session | age_month UI | 在 24–96 內但不在 36–71 的整數月齡只警告 | age_outside_ui_range | warning | retain | 無 | V261 | 未專測 |
| S07 | Session | round、condition | 必填；round 為整數 1/2，condition 為字串 R1/A/B | SM | error | quarantine | 整場 | V247 | Fixture、R2 |
| S08 | Session | round × condition | 合法組合僅 (1,R1)、(2,A)、(2,B) | round_condition_mismatch | error | quarantine | 整場 | V257 | R2 正常；錯配未專測 |
| S09 | Session | order_in_round2 | R2 必填整數 1 或 2；R1 缺鍵或 null | Q1–Q4 | 依 Q1–Q4 | 依 Q1–Q4 | 整場或無 | V264 | 結構缺值、R2 |
| S10 | Session | bank_version | 必填非空字串；無 semver 限制 | SM | error | quarantine | 整場 | V247 | 壞 metadata |
| S11 | Session | bank_version lookup | 非空字串在已載入 bank 中找不到 | unknown_bank_version | error | quarantine | 整場 | V277 | 混版、Fixture |
| S12 | Session | model_version | B 必填非空字串；R1/A 缺鍵或 null；不比對模型檔 | Q1–Q4 | 依 Q1–Q4 | 依 Q1–Q4 | 整場或無 | V266 | 結構缺值、R2 |
| S13 | Session | app_version、device | 兩欄各自必填非空字串，無版號白名單或 UA 篩選 | SM | error | quarantine | 整場 | V247 | Fixture 正常 |
| S14 | Session | started_at、ended_at | 兩欄各自必填 epoch | SM | error | quarantine | 整場 | V247 | Fixture 正常 |
| S15 | Session | 起訖 | 兩者皆合法且 ended_at < started_at | session_time_reversed | pending | review | 整場待覆核 | V274 | 逆序起訖未專測 |
| S16 | Session | uploaded_at 缺值 | single fixture 且無 outer_key 時，缺鍵／null 合理 | fixture_upload_missing | structural | keep_missing | 無 | V267 | 結構缺值 |
| S17 | Session | uploaded_at 缺值 | 其餘來源缺鍵／null 只警告 | missing_uploaded_at | warning | retain | 無 | V267 | 交付鍵 |
| S18 | Session | uploaded_at 有值 | 必須為 epoch；允許 server 時間早於裝置 ended_at | invalid_uploaded_at | error | quarantine | 整場 | V267 | 時鐘邊界 |
| S19 | Session | responses | 必須為 object 或 array，缺鍵／null／非法容器報錯 | invalid_responses | error | quarantine | 整場 | I196 | 結構正常 |
| Q1 | Session／Response | 條件必填 | 條件成立但缺鍵或 null | missing_required_field | error | quarantine | 整場 | V317 | 缺 B 欄 |
| Q2 | Session／Response | 條件必填 | 條件成立且非 null，但型別或值域不符 | invalid_conditional_field | error | quarantine | 整場 | V317 | R2 正常，非法值未專測 |
| Q3 | Session／Response | 不適用 | 條件不成立但有非 null 值，包括 0 | unexpected_conditional_field | error | quarantine | 整場 | V317 | 欄位 |
| Q4 | Session／Response | 不適用 | 條件不成立且缺鍵或 null，presence 可區別兩者 | structural_missing | structural | keep_missing | 無 | V317 | 結構缺值 |
| R01 | Response | seq_num | 必填整數 1–10 | RM | error | quarantine | 整場 | V328 | 欄位、缺題 |
| R02 | Response | question_id | 必填非空字串；有匹配 bank 時必須找到同版 item | RM、unknown_question_id | error | quarantine | 整場 | V328、V370 | 異常、混版 |
| R03 | Response | practice | 匹配 item 為 level 0，練習題不可進正式場 | practice_response | error | quarantine | 整場 | V377 | 未專測 |
| R04 | Response | question_difficulty | 必填整數 0–6；通過基本檢查後須等於 bank level | RM、question_metadata_mismatch | error | quarantine | 整場 | V328、V383 | 欄位 |
| R05 | Response | question_type | 必填 color/size/shape/hybrid/knowledge/logic/practice；須等於該題題型 | RM、question_metadata_mismatch | error | quarantine | 整場 | V328、V383 | 欄位 |
| R06 | Response | n_options | 必填整數 1/3/6/9；須等於該題選項數 | RM、question_metadata_mismatch | error | quarantine | 整場 | V328、V383 | 欄位 |
| R07 | Response | selected_option | 必填非負整數；有 bank 時 index 必須在 [0,n_options) 內 | RM、selected_option_out_of_range | error | quarantine | 整場 | V328、V386 | 異常 |
| R08 | Response | selected_option_id | 必填非空字串，須等於 bank.options[index].option_id | RM、selected_option_id_mismatch | error | quarantine | 整場 | V328、V391 | 欄位 |
| R09 | Response | is_correct | 必填嚴格 bool；用 bank 的 index 對應 ID 比對正解，與原 label 不同則隔離；原值保留 | RM、correctness_mismatch | error | quarantine | 整場 | V328、V394 | 版本、異常、混版 |
| R10 | Response | response_time | 必填有限數且 ≥0；0、0.099、0.1 秒合法。負數、bool、NaN、Infinity 均不合法 | missing_response_field、invalid_response_time | error | quarantine | 整場 | V35、V328 | 欄位、時鐘邊界 |
| R11 | Response | 長 RT | 大於 --long-rt-seconds（預設 60 秒）才警告，等於門檻合法 | long_response_time | warning | retain | 無 | V367 | 異常、時鐘邊界 |
| R12 | Response | audio_replays | 必填非負整數，無額外上限 | RM | error | quarantine | 整場 | V328 | 欄位、異常 |
| R13 | Response | presented_at | 必填 epoch | RM | error | quarantine | 整場 | V328 | 欄位 |
| R14 | Response | theta_before、theta_after | 各欄 B 必填有限數，範圍 [-8,8]；A/R1 不適用 | Q1–Q4 | 依 Q1–Q4 | 依 Q1–Q4 | 整場或無 | V349 | R2、缺 B 欄 |
| R15 | Response | se_before、se_after | 各欄 B 必填有限數 ≥0；A/R1 不適用 | Q1–Q4 | 依 Q1–Q4 | 依 Q1–Q4 | 整場或無 | V349 | R2、缺 B 欄 |
| R16 | Response | p_predicted | B 必填有限數 [0,1]；A/R1 不適用 | Q1–Q4 | 依 Q1–Q4 | 依 Q1–Q4 | 整場或無 | V349 | R2、缺 B 欄 |
| R17 | Response | 猜測下限 | 有對應 item 且為 B 時，若 0 ≤ p < 1/item.n_options 則錯 | prediction_below_guessing_floor | error | quarantine | 整場 | V379 | R2 |
| X01 | Response | array offset | 首格 null 且長度 11，或首格 null 且後續無零基序號證據，略過占位並保留一基 index；其餘採零基 | 無 | — | 正常處理 | 無 | I198 | 結構、缺題、混版 |
| X02 | Response | slot | 期望 key 缺少或值 null 記 missing；非 object 記 unreadable；該位置無輸出 row，其餘保留原 key | missing_response、invalid_response | error | quarantine | 整場 | I217 | 缺題、異常 |
| X03 | Response | key 與 seq | 合法 seq 對應 object 字串 seq，一基 array index=seq，零基 index=seq−1 | response_key_mismatch | error | quarantine | 整場 | V363 | 結構、混版 |
| X04 | Session | 完整性 | 可讀 rows 恰為十筆且整數序號集合恰為 1–10 | incomplete_session | error | quarantine | 整場 | V281 | 缺題、異常 |
| X05 | Session／Response | 重複 seq | 重複的整數 seq 在場次記一次，各重複列也各記一次 | duplicate_seq_num | error | quarantine | 整場 | V281 | 欄位 |
| X06 | Session | 重複題號 | 在可依整數 seq 排序的列中，非空題號重複即待覆核 | duplicate_question_id | pending | review | 整場待覆核 | V303 | 未專測 |
| X07 | Response | 呈題時序 | 合法 epoch 依 seq 嚴格遞增，且在合法裝置起訖閉區間內；違反則整場待覆核 | presented_at_out_of_order | pending | review | 整場待覆核 | V291 | 身分時序 |
| X08 | Session | 答題結果 | 10 筆 label 全為 False 只警告；全對場正常保留 | all_incorrect | warning | retain | 無 | V306 | 異常、時鐘邊界 |
| X09 | Session | R1 plan | 10 個可 enrichment 的條目且有對應版本 plans，按 seq 的題序不屬於任何 plan 時只警告；無該版 plans 略過 | round1_plan_mismatch | warning | retain | 無 | V308 | Plan、plans membership |
| X10 | Session | R1 level coverage | 同樣完整 enrichment 的 R1 未涵蓋 1–5 時只警告；不需提供 plans | round1_level_coverage | warning | retain | 無 | V312 | 缺關未專測 |
| X11 | Dataset | 同一 session_id | canonical payload hash 相同且無歧義，保留第一份；其餘記 alias | duplicate_session | warning | deduplicated | 後續副本 | V198 | 去重 |
| X12 | Dataset | 同鍵衝突 | 同 ID 多份而 hash 相異，或其中已有 duplicate_json_key／session_id_conflict，全部隔離 | conflicting_session_id | error | quarantine | 整場 | V198 | 去重、重鍵 |
| N01 | Session | R2 跨場 | Not Implemented：A/B 成對、order 互補、跨場題目重疊；同場重題仍走 X06 | 無 | — | 未實作 | 無 | V219、V303 | 不適用 |
| N02 | Session／Response | 題目與模型 | Not Implemented：場內強制 anchor、A 固定表驗證、B 選題重算、θ/SE/p 重算或遞推、部署 bank 指紋核對 | 無 | — | 未實作 | 無 | V308、V397 | 不適用 |
| N03 | Dataset | 行為或身分篩選 | Not Implemented：依高低答對率、極短 RT、裝置或月齡推定研究身分；來源由交付端確認 | 無 | — | 未實作 | 無 | V420 | 時鐘邊界、R2 |

## 執行順序與整場隔離

CLI 讀取 ingestion summary、raw rows 與 session index，重組同來源批次，載入 bank/plans 並驗 registry。T3 依 path 歸戶作答、收集 ingest issues、檢查 child 節點與外鍵，先處理跨批同鍵衝突及 alias。其餘場次依序檢查 metadata、條件欄、版本、十題完整性、每列欄位與 bank、呈題時序與 R1 題序。查無 bank 或 item 時跳過依賴題庫的比對，保留已發現的問題。最後檢查同 child 的月齡與重複 R1，再決定處置。

```python
if alias:
    status = "deduplicated"
elif has_error:
    status = "rejected"
elif has_pending:
    status = "pending"
else:
    status = "valid"

row_status = status
if status == "rejected" and response_key not in direct_error_keys:
    row_status = "quarantined_with_session"

eligible_round1 = status == "valid" and type(round_value) is int and round_value == 1 and condition == "R1"
eligible_formal_round1 = eligible_round1 and source_kind == "real"
```

只有 valid 場次的 rows 進 cleaned。其餘實際存在的 rows 進 rejects，保留原值與定位；缺題不補作答。warning_records 計 warning 和 pending issues，reason_codes 收 error 與 pending。structural_missing 依每場每欄或每題每欄計數，含已檢查的 rejected 場次。輸出 null 時可從 presence 欄位還原原先有無該鍵。

| 場次 | status | eligible_round1 | eligible_formal_round1 |
|---|---|---|---|
| Real R1 通過 | valid | true | true |
| Synthetic R1 通過 | valid | true | false |
| Fixture R1 通過 | valid | true | false |
| Real R2 A 通過 | valid | false | false |
| Real R2 B 通過 | valid | false | false |
| Real R1 錯誤 | rejected | false | false |
| Real R1 待覆核 | pending | false | false |
| Real R1 副本 | deduplicated | false | false |

每個 session 與其 rows 共用上述旗標，quality report 對 session 旗標加總。命令成功而所有場次被隔離時，cleaned 可為空。輸入解析失敗可發布診斷並回傳 1；設定或檔案例外通常回傳 2，正式結果目錄不發布。

## 正式實驗交接

本政策的 valid／eligible 標記只說明已納入場次。Research Config 仍須通過 T4/T5 及正式切分。保留授權原始匯出、清理摘要及完整 run 於受控空間。

本批 Round 1 讀取 39 場，22 場符合當前版，17 場以 unknown_bank_version 隔離。混合快照另以 synthetic 驗證，70 場皆有效，39 場有 round1_plan_mismatch 警示。Round 2 診斷另依 [離線指南](../game/LR_DIAGNOSTICS.md) 拆分與查核。
