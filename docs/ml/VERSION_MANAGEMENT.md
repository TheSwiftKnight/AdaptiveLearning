# 題庫與出題表的版本管理

## M3.1 題庫與模擬模型版本

題庫與出題表由 `prototype-0.4.2` 同步至 `prototype-0.5.0`，前端模擬模型由 `mock-v3-difficulty-redesign` 更新至 `mock-v4-nine-grid-bridge`。Mock 的五個難度值沿用前版，新版正式題一律為九格。v0.4.2 快照保存在 ML 測試 fixture，來源、用途與指紋見該目錄的 README。

新版本須用對應 metadata 重新生成合成資料或清理相符的實收資料，再重建特徵及分折、重新訓練並校準難度。相同 seed 可能在兩版產生相同 session ID，資料目錄及 artifact manifest 仍須依題庫和出題表綁定。新 metadata 使用既有型別、欄位和產物形狀，故當時沿用 `m1-v2`、`m2-v1`、`t6-config-v4`、`t6-artifacts-v1`、`t6-per-level-mean-v1` 及 `t6-per-level-irt-v1`。

後續 A1 已將現行訓練設定升為 `t6-config-v5`；v4 僅歷史工程重現，見 T6 節。

## T4 特徵版本與指紋

`m2-v1` 對應固定欄位定義、順序與歷史語意。更動已發布欄位的型別、順序、計算或維度時升 schema 版本，保留既有模型需要的順序與相容性。CLI 的特徵產物保存來源、驗證政策、題庫及出題表的 canonical 指紋。正式 `real` 只接受 `current` 模式與當前政策，並要求題庫及出題表同版同指紋。覆寫 metadata 可供 fixture 或 synthetic 使用，報告保留其原版本與來源。

`input_artifact_sha256` 是 T3 三份原檔的 SHA-256。`schema_fingerprint` 使用 T3 的 canonical JSON SHA-256。`feature_dataset_fingerprint` 以相同方法雜湊有序特徵列、標籤、觀測、schema 與 metadata identity，換行、輸入列序、來源路徑及執行時間不影響此指紋。`t3_input_sources` 保存原始輸入和可用的 manifest 指紋。

正式 pipeline 讀取 `content/question_bank.json` 與 `web/src/setup/question-plans.json`，以 JSON 中的完整 bank_version 為準。T1 原樣匯入所有版本。T3 使用 [m1-v2](VALIDATION_POLICY.md)，隔離非當前版本。重新施測只採用當前版本，舊資料與模型退出新版研究。日常升版只維護當前兩份 JSON，固定 regression fixture 附 Git 來源與指紋。

兩個命令都可明示 `--bank`、`--plans`。只給一個時另一個取 repo 預設，版號不合即終止。驗證可明示 `--no-plans` 略過出題表比對。CLI 每次只載入一份題庫，Python API 仍支援多版本 registry 並拒絕重複配置。替代配置輸出標記 `metadata_mode: override`，供技術驗證。

T3 report 保存 `bank_fingerprints` 與 `plan_fingerprints`，以版本為鍵記 canonical JSON SHA-256（排序 object keys、緊密分隔符、ASCII escaping、UTF-8、保留 array 順序）。T2 CLI manifest 的 bank/plans SHA-256、T1 的 source_sha256 與 manifest_sha256 沿用原始 bytes。T3 也保存來源與輸入指紋。每個階段只讀取實際使用的 metadata 檔一次。

同一版號應對應相同題庫。Session 只記版號，同版覆寫未曝光題、音檔或圖形可能無法由作答察覺。部署紀錄保存完整 commit SHA、app/bank/model 版號及兩份 metadata 指紋並註明雜湊種類。

## T5 切分版本與指紋

`split_report.json` 的 `input_artifact_sha256` 記錄建立時 T4 三份原檔的 bytes。Assignment fingerprints 使用相同的 canonical JSON SHA-256，內容分別是固定排序後的 child 或 response assignments。`split_fingerprint` 綁定兩份 assignment fingerprints、T4 schema 和 dataset 語意指紋、來源與 metadata 識別、requested/actual folds、模式、分組欄及 GroupKFold 設定與實際版本。換行、JSONL 行序、路徑、輸出目錄及時間不影響語意指紋。

`load_splits` 依 T4 語意指紋重新驗證資料及對照；標籤或觀測變動即使產生同樣的分組也需要新切分產物。同版號的正式題庫或出題表指紋變更時，切分及載入都拒收原 T4 產物。正式資料於 repo 讀取目前兩份文件以核對識別，題目 metadata 取 T4 記錄。

2026-12-12 新建分組的實作身分升為 `adaptive_ml.data.group_kfold.PortableGroupKFold-v1`，明定同筆數幼兒按匿名代碼降序、同量折按 fold ID 升序。140 人 seed 42 的幼兒與逐題 assignment fingerprints 維持原 Golden；當前題庫的新 split fingerprint 為 `afddb680c002846ee7397e5cf80dc3a18c2a948aedfb0b48ef058367b313cd13`，僅因配置中的演算法身分改變。驗收同時保留原演算法身分的 Golden 對照。舊分組可依已保存的 assignments 重載，新建 inner assignments 亦記錄實作身分。

`scikit-learn==1.8.0` 鎖定重現所使用的 splitter 版本，符合 Python 3.11+，支援明示 `shuffle=False` 和 `random_state=None`。已在 Python 3.13.2 驗證。後續若升級 scikit-learn，應檢查 assignment 差異並保留實際版本與新切分指紋。 [PyPI 套件資料](https://pypi.org/project/scikit-learn/1.8.0/) · [GroupKFold API](https://scikit-learn.org/1.8/modules/generated/sklearn.model_selection.GroupKFold.html)

## T6 設定與訓練產物版本

Checkpoint B 的 `t6-config-v2` 引入三種基準模型的固定參數與單一 `reload_atol`。Checkpoint C 的 `t6-config-v3` 加入兩版 XGBoost 的固定分組驗證、輪數與 estimator 設定，並將 `reload_atol` 改為模型 ID 對照及 default。Checkpoint D 升為 `t6-config-v4`，因為兩份設定都需具備固定 IRT profile。啟動新訓練時，v1–v3 會提示使用 repo 的 current full 或 smoke 設定，可再指定模型子集。Research 要求 master seed 42。未知欄位及 feature set override 遭拒，欄序和輸入由 registry 與 T4 決定。既有 `t6-artifacts-v1` 產物的設定仍參與原本的 identity 計算。

| 指紋 | 內容 |
|---|---|
| Configuration | 解析後的實際設定，含 purpose 和依 ID 排序的已請求模型。 |
| Model training identity | Dataset、split、模型、折 ID、輸入契約、配置、實作版本、相關套件版本、codec 格式與 fold seed。XGBoost 另納入內切指紋與所選輪數，IRT 另納入五個擬合難度與參數 schema 版號。 |
| XGBoost inner split | 固定排序的 inner train 與 validation 幼兒 ID、outer fold ID 和 fold seed。兩種 XGBoost 使用同一指紋。 |
| OOF | 依 model ID、session ID、數字題序排序的完整預測列。 |
| Run semantic | 設定與資料指紋、各模型逐折 identity、OOF 指紋與測試用途標記。 |
| Raw SHA-256 | 實際讀取的 T4/T5 bytes、實際輸出的設定、報告、OOF、折 manifest 及模型 bytes。Run manifest 保存輸出檔案的雜湊。 |

語意指紋沿用 UTF-8 canonical JSON，排序 object keys，使用固定分隔符號，拒絕 NaN。時間、絕對目錄、暫存路徑和模型執行順序不影響語意指紋。原檔 SHA-256 用於完整性檢查。Mean、LR、RF、IRT 的重載容差為 `atol=1e-12, rtol=0`，兩版 XGBoost 為 `atol=1e-7, rtol=0`。IRT 的 OOF 指紋包含答前能力診斷。模型 identity 綁定完整配置，因此相同 IRT 校準放在不同的模型集合中仍會有不同 identity。跨平台的模型位元檔可不同。

`t6-artifacts-v1` 的重載要求可信的 dataset 與 split 指紋、registry 對應格式、run 目錄內的合法相對路徑，以及相同的必要套件版本。LR／RF 另核對 pipeline 步驟、型別及 fitted 欄數。XGBoost 的 `t6-xgboost-v1` 實作依賴 `xgboost==3.2.0`，原生 JSON 另核對模型及折 ID、欄序、欄數、二元 logistic objective 及最終輪數。只從可信本機訓練產物載入模型。SHA-256 用於確認檔案內容與記錄相符。

M3.1 的 current default 為 `t6-config-v5`（ftol 1e-13），歷史工程重現使用 `t6-config-v4`（1e-12）。研究訓練只接受 v5，並沿用完整研究資格門檻。重載比對原始版本固定 profile、設定指紋及 fold 診斷。版本與 ftol 均參與設定、模型及 run identity；七項輸入指紋只依資料與切分計算。參數已含完整 profile，既有資料、特徵與產物 schema 足以表達兩版。

IRT 實作版號為 `t6-irt-v1`，參數 schema 為 `t6-per-level-irt-v1`。重載核對 NumPy 和 SciPy 版本、五個難度、固定 profile、設定指紋和同折 manifest 內的難度診斷。SciPy 為直接依賴 `>=1.15.3,<2`，本次沿用 1.15.3。

## T7 評估設定及產物版本

T7 的 `t7-config-v1` 依 purpose 使用 engineering 或 research protocol，沿用 sequential 指標政策，Full／Smoke profile 共用計算規則。解析後的設定納入實際模型集合、purpose、profile 與 mode。相同模型集合的輸入順序及預設選擇等同於明示全部已訓練模型。

`t7-artifacts-v1` 以 canonical JSON 對各表排序後的完整列計算語意指紋，再將表指紋納入 `t7-sequential-v1` run identity。身分另外綁定 bank、plans、T4 schema／dataset、T5 split、T6 resolved config／run／fold／OOF 身分、T7 resolved config 及 Python、NumPy、SciPy、scikit-learn 版本。原檔 SHA-256 另存於 manifest。輸出路徑、執行時間、絕對路徑與 report raw hash 均排除於語意身分。

Checkpoint C 沿用 `t7-config-v1` Full／Smoke 範本。CLI 指定模式後，`cold-start` 與 `both` 的 resolved config 綁定固定 k、目標題序及逐題序 ECE 箱數。兩種模式的 run identity 分別使用 `t7-cold-start-v1` 與 `t7-both-v1`，納入 Cold-start 預測及指標的語意指紋。原 Sequential 模式保留既有設定與身分格式。

Checkpoint D 沿用兩份 `t7-config-v1` 設定範本及 A–C 的既有 `t7-artifacts-v1` 表與主鍵。Resolved config 新增固定 `bootstrap_policy`，影響 resolved config 指紋。三種模式的 run identity 更新為 `t7-sequential-v2`、`t7-cold-start-v2`、`t7-both-v2`，新增 bootstrap 表的語意指紋。`t7-report-v1` 的 HTML、CSV、SVG 保存於 `report/`，其檔案 SHA-256 記在 manifest，run 語意身分由 canonical 資料、政策與輸入身分決定。重跑仍應逐位元組比對所有檔案。

接受符合各自 T6 版本契約的 v4 及 v5 工程產物。已發布的 T6 檔案保留原始 bytes，T4／T5 輸入核對 T6 訓練時保存的 SHA-256。歷史 v0.4.2 與現行 v0.5.0 各自綁定原 metadata、特徵與切分。

## 更新時要改哪些地方

| 變動 | m1-v2 的邊界 | 交付方式 |
|---|---|---|
| 題目、選項順序、正解、難度、anchor、圖形或語音刺激 | 題目 ID、選項 ID、正解、anchor 與各題 metadata 從 bank 讀取 | 在既有欄位與允許值內，升 bank 版號、保存並傳入新 JSON 即可；同步 plans 的引用與版號。 |
| 題型、選項數 | 正式題型固定 color/shape/size/hybrid/knowledge/logic（m1-v1 只含前四種），3/6/9 選項；練習為 practice、1 選項。各題數量由 JSON 決定，Python 未固定各關選項數 | 新增 enum 或允許集合以外的選項數，須更新 Python、相關資料契約與 regression；前端 build validator 另有各關限制。 |
| 關卡 | 正式 bank item 允許 level 1–6；R1 plan 的關卡集合必須**恰為 1–5**。完整 R1 場次的覆蓋缺關只警告 | 歷史 `prototype-0.2.0` 的 bank 可載入，其 140 份六關 R1 plans 無法直接載入。若正式支援六關排法，需協調 plan validator 與場次覆蓋規則。 |
| 排法、assignment | R1 份數動態；每份 10 個不同題號。Python 比對集合中的題序，前端依外層索引分派；T3 未驗 R2 A/B 配對 | 即使僅重排外層 list，仍應保存部署 revision 與 plans fingerprint。只改 plan 內容且符合契約，Python 無須更動。 |
| 場長、資料欄位、單位或條件必填 | 場長與 seq 固定 10／1–10；未知 response 欄保留並警告，未自動參與驗證或平展 | 改場長、欄位語意或需要處理新欄時，更新資料契約、前端型別、Rules、ML reader／validator 與測試。 |
| App、模型或 ML 政策 | app 與 B 的 model version 允許非空字串；model 必填與猜測下限仍受政策限制 | 純 UI 更新升 app；模型參數或推論設定更新升 model；清理判定變更升 validation policy。影響刺激或測量方式時同步記錄其契約。 |

## T10 及 Bundle 交付版本

`t10-experiment-v1`接受 engineering / research；Config 指紋不授予資料資格。`t8-engineering-bundle-v2` 及 `t8-eng-` 為歷史格式識別，實際用途依已驗 manifest 的 purpose 與資格欄位判斷。每次正式 run 保留原 Config、證據及 receipt；不可自行改寫已綁定檔案。交付時一併提供配對題庫、完整 Bundle、vectors 與可信版本紀錄。跨電腦續跑限制見 Experiment Guide。
本次遊戲使用 `game-logistic-regression-v1`，對應 `t8-engineering-bundle-v3` 與 `t9-cross-language-v2`。以 `web/tests/fixtures/final-lr/delivery-receipt.json` 核對版本與原始 bytes，以 `vectors.json` 核對 m2-v1 欄序和題庫指紋。現行題庫與 plans 均為 prototype-0.5.0。歷史外折的 sklearn 分組保留原始指紋，新分組另行記錄。
