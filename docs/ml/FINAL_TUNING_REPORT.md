# Logistic Regression 調參與最終模型

## 結果

最終採用 **Logistic Regression，C=0.1、class_weight=null**。先用 22 位真實幼兒的作答選出設定，再用 22 位真實幼兒與 48 個模擬資料共 700 筆，重新學習最後的係數。模型已匯出為 Python Bundle 與遊戲可讀的 JSON。

| 項目 | 設定與結果 |
|---|---|
| 題庫 | prototype-0.5.0，九宮格正式題 |
| 調參資料 | 22 位真實幼兒、220 筆作答，200 對、20 錯 |
| 最後訓練資料 | 22 real + 48 synthetic、700 筆，650 對、50 錯 |
| C | **0.1** |
| class_weight | **null，依原始作答分布訓練** |
| LR 設定 | L2 正則化、lbfgs、含截距、max_iter=1000、tol=1e-4 |
| 特徵 | 10 個基本特徵，加 5 個同場先前作答特徵，共 15 欄 |
| 前處理 | 以訓練資料中位數補值，再以訓練資料平均值與標準差標準化 |
| 搜尋規模 | 8 組設定，每組訓練 4 次，共 32 次，全部完成且收斂 |
| 隨機種子 | 42 |
| 最後模型訓練 | 全部 700 筆重新擬合補值、標準化與 LR |

C 控制對係數大小的限制，C 越小限制越強。本次 C=0.1 的 Brier 與 Log Loss 都是八組設定中最低，因此採用這組設定。

### Round 1 六模型比較

以下為 [r1-01](../../data/report/real/r1-01/experiment/experiment/comparison/) 外折逐題預測的彙總。22 位幼兒共 220 筆，五個共用 outer folds，四個 inner folds，seed 42。Nested CV 完成 1,600 次內折訓練及 30 次外折重訓。每關平均與 IRT 使用固定設定。

| 模型 | Baseline Brier | Tuned Brier | Tuned − Baseline 的 95% CI |
|---|---:|---:|---:|
| Per-level Mean | 0.080852 | 0.080852 | [0, 0] |
| Per-level IRT | 0.077630 | 0.077630 | [0, 0] |
| Logistic Regression | 0.084585 | 0.078193 | [−0.018016, 0.000630] |
| Random Forest | 0.080717 | 0.080320 | [−0.001927, 0.001331] |
| Static XGBoost | 0.079454 | 0.081654 | [−0.004133, 0.009073] |
| Optimized XGBoost | 0.081100 | 0.085459 | [−0.000704, 0.011067] |

從 `experiment/experiment/comparison/` 的 `paired_comparisons.csv` 和 `paired_bootstrap_intervals.csv` 取 sequential、pooled、brier_score。區間以幼兒為單位重抽 1,000 次，條件於既有 OOF。LR 的區間含零。0.077801 是全資料調參值。Round 2 結果以待加入的期末報告為準。

## 調參方法與八組結果

把幼兒分成四組，輪流用三組訓練、一組驗證；訓練組各自計算補值與標準化參數，驗證組用這些參數預測。

下表為四組驗證預測合併後的八組參數比較。Brier 與 Log Loss 越低越好。最後一欄呈現四組 Brier 的樣本標準差。數值已與 [LR 搜尋紀錄](../../data/report/real/r1-01/final-tuning/final/logistic_regression.jsonl) 核對。

| C | class_weight | Brier ↓ | Log Loss ↓ | 四組 Brier 標準差 |
|---:|---|---:|---:|---:|
| **0.1** | **null** | **0.077801** | **0.275245** | 0.036546 |
| 1 | null | 0.079256 | 0.284240 | 0.036546 |
| 0.01 | null | 0.081516 | 0.296838 | 0.040266 |
| 10 | null | 0.081534 | 0.302443 | 0.038588 |
| 0.1 | balanced | 0.185768 | 0.552817 | 0.078015 |
| 1 | balanced | 0.191848 | 0.614666 | 0.094820 |
| 10 | balanced | 0.197523 | 0.671227 | 0.093411 |
| 0.01 | balanced | 0.201677 | 0.591660 | 0.036603 |

每組驗證幼兒依序為 6、6、5、5 位。balanced 會提高少數錯答樣本的權重，本次四組 balanced 設定的機率誤差都較高；因此最後採用 null。

## 資料整理與模型檢查

| 檢查 | 結果 |
|---|---|
| 題庫版本 | 選用新版 22 real + 48 synthetic |
| 匿名代碼 | 15 個 synthetic child ID 重新編碼，對照保存在資料處理目錄 |
| 場次與作答 | 70 場、700 筆 |
| 真實作答保留 | 22 位真實幼兒的作答與特徵逐筆比對相同 |
| 模擬題序 | 39 場的題目組合與預定 R1 題組不同，驗證器記錄為題序警示；各題的題庫資料與答案通過驗證 |
| 原六模型重新載入 | 60 個折模型與保存的預測相符，最大機率差 2.22e-16 |
| 最後模型重新訓練 | 用相同 700 筆資料及核定設定重新訓練，補值、標準化、係數、截距與原模型相符，預測最大差 0 |
| 最後模型 JSON 比對 | 700 筆預測與 sklearn 相符，最大差 2.22e-16 |
| JavaScript 比對 | 15 筆參考向量最大差 0；另以全部 700 筆特徵比對，最大差 2.22e-16 |

交付包 `approval.json` 綁定初次 macOS 調參（Brier 0.078423、Log Loss 0.278735）。修復同筆數幼兒的分派順序後，`verification-summary.json` 記錄 Brier 0.077801，與原 Windows 結果一致。三者均選出 C=0.1、class_weight=null，凍結模型及原核准紀錄沿用原版。

## 測試結果
本次交付驗證通過 Bundle 重載及遊戲 JSON 逐欄核對。15 筆向量預測最大差 0，700 筆 sklearn 與 JSON 機率最大差 2.22e-16。以下另列歷史驗收。

另外以 140 個模擬個案完成六模型 Full 訓練、**1,630／1,630 次 Nested CV 訓練**及模型重載，並完成完整逐題與固定前三題／前五題歷史的比較，產出 168 筆配對信賴區間。新分組重現原本 140 人驗收的幼兒分派；分組檔另外記錄新的實作版本。

另於 Windows 補跑 15 項清理防護及 1 項暫時鎖檔測試，16 項皆通過。詳見 [進度](DEVELOPMENT_PROGRESS.md)。


## 交付檔案與使用方式

`final-lr-handoff.zip` 已核對並將必要檔案放在受控目錄 `data/report/real/final-lr-delivery-20261212-01/`。歷史 `r1-01/delivery/` 保存 v2 交付。

| 檔案 | 用途 |
|---|---|
| game-lr.json | 遊戲使用的特徵順序、補值、標準化、係數與截距 |
| vectors.json | 三種歷史長度情境，共 15 筆 Python 參考預測 |
| bundle/ | 可重新載入的完整 Python 模型，格式 t8-engineering-bundle-v3 |
| delivery-receipt.json | 模型版本、兩批資料數量及數值比對結果 |
| approval.json | 本次對話確認的最終設定 |

v3 Bundle 分別記錄 22 位的調參證據及 70 個案的訓練資料，並核對原始真實資料完整保留。程式中的 engineering 標記表示這份模型的訓練包含模擬資料。Round 2 新幼兒將提供實際使用時的預測表現。

[最終模型交接說明](FINAL_MODEL_HANDOFF.md) 列出重載方式。歷史 `r1-01`、v3 核准及跨平台核對各有不同調參指紋。v3 核准與 receipt 一致。混合資料的逐筆特徵、schema 和資料指紋均相符，本機重建的 `feature_report.json` 原始雜湊有差異，因此僅確認上述資料及推論一致性。

本次 Python 環境：3.13.7；numpy 2.4.6、scipy 1.17.1、scikit-learn 1.8.0、joblib 1.6.0、xgboost 3.2.0。
