# 題庫與出題表的版本保存

重新驗證一次研究交付時，先確認它使用的部署 commit，再取出該版的 `content/question_bank.json` 與 `web/src/setup/question-plans.json`。同一個 `bank_version` 應永遠對應相同的題庫內容。各版本可接受的欄位與範圍詳見 [m1-v1 規則表](VALIDATION_POLICY.md)。

## 選取版本與辨識內容

- `validate --bank` 至少給一份，可重複指定不同版本。版本由 JSON 的非空字串動態讀取，沒有寫死 `prototype-0.3.3`、semver 排序或最高／最低版號。先用 session 的完整版本字串找到 registry，再依 question_id 查題。同名題可在不同版使用不同選項與正解。缺相符版本整場隔離。
- `--plans` 可省略，亦可為不同 bank 重複指定。每份與已載入的 `bank_version` 綁定；同一版只能載入一份 bank 與一份 plans。重複提供同版 bank（即使內容相同）或同版 plans 均為設定錯。沒有該版 plans 時，略過 R1 序列 membership 檢查；提供時，不相符的完整 R1 場次只警告。
- quality report 的 `bank_fingerprints` 是 canonical JSON 的 SHA-256。演算法為解析 JSON、排序 object keys、使用緊密分隔符、ASCII escaping、UTF-8，再雜湊。array 順序保留；原檔空白不影響結果。來源 `source_sha256` 及 `read_config` 回傳的檔案雜湊直接使用原始 bytes，重新排版便可能改變。T2 CLI manifest 記錄 bank/plans 原檔雜湊；T3 report 的 `plan_versions` 僅列版本。
- Session 只有 bank 版號，session index 的 payload hash 涵蓋整場作答。舊資料沒有部署時的 bank fingerprint。若同版遭覆寫，部分選項、題型或標籤矛盾可能被發現；未曝光題、音檔、圖形或未影響答案的改動可能完全無法從作答還原。驗證成功僅證明和本次載入的快照相容。

## 更新時要改哪些地方

| 變動 | m1-v1 的邊界 | 交付方式 |
|---|---|---|
| 題目、選項順序、正解、難度、anchor、圖形或語音刺激 | 題目 ID、選項 ID、正解、anchor 與各題 metadata 從 bank 讀取 | 在既有欄位與允許值內，升 bank 版號、保存並傳入新 JSON 即可；同步 plans 的引用與版號。歷史資料保留舊 bank。 |
| 題型、選項數 | 正式題型固定 color/shape/size/hybrid，3/6/9 選項；練習為 practice、1 選項。各題數量由 JSON 決定，Python 未固定各關選項數 | 新增 enum 或允許集合以外的選項數，須更新 Python、相關資料契約與 regression；前端 build validator 另有各關限制。 |
| 關卡 | 正式 bank item 允許 level 1–6；R1 plan 的關卡集合必須**恰為 1–5**。完整 R1 場次的覆蓋缺關只警告 | 歷史 `prototype-0.2.0` 的 bank 可載入，其 140 份六關 R1 plans 無法直接載入。若正式支援六關排法，需協調 plan validator 與場次覆蓋規則。 |
| 排法、assignment | R1 份數動態；每份 10 個不同題號。Python 比對集合中的題序，前端依外層索引分派；T3 未驗 R2 A/B 配對 | 即使僅重排外層 list，仍應保存部署 revision 與 plans fingerprint。只改 plan 內容且符合契約，Python 無須更動。 |
| 場長、資料欄位、單位或條件必填 | 場長與 seq 固定 10／1–10；未知 response 欄保留並警告，未自動參與驗證或平展 | 改場長、欄位語意或需要處理新欄時，更新資料契約、前端型別、Rules、ML reader／validator 與測試。 |
| App、模型或 ML 政策 | app 與 B 的 model version 允許非空字串；model 必填與猜測下限仍受政策限制 | 純 UI 更新升 app；模型參數或推論設定更新升 model；清理判定變更升 validation policy。影響刺激或測量方式時同步記錄其契約。 |

## 正式部署快照

採用 Git commit／release tag 配合部署紀錄。每次保存完整 commit SHA、對應 release tag（若使用）、bank/app/model version（model 視條件適用）、bank 與 plans 的檔案路徑及兩份 fingerprint。指紋須註明使用 canonical JSON 或原檔 bytes；建議記 bank canonical SHA-256 與兩份原檔 SHA-256，以便和 T3 report 及交付檔案核對。圖片、SVG 呈現程式、語音及其他刺激素材一併由該 commit 定位。保存部署 revision 亦可辨識僅 plans 改動的釋出。

重驗時從指定 commit 讀取兩份快照，核對指紋後傳給現有 CLI，將結果寫到新目錄。Git 快照可同時保留刺激與前端，維護成本低；顯式版本化 JSON 檔案則方便頻繁多版驗證，但需額外同步 current、歷史副本及素材。本專案目前採前者，歷史版的技術驗證結果與正式納入範圍分別記錄於[最終驗收](DEVELOPMENT_PROGRESS.md#m11-最終驗收)。
