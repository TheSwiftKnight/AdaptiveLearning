# 最終 LR 模型：遊戲串接交接

模型使用 C=0.1、class_weight=null，以新版 22 位真實幼兒與 48 個模擬個案，共 700 筆作答訓練。題庫為 `prototype-0.5.0`。

成果 at：`data/report/real/final-lr-delivery-20261212-01/`。壓縮檔為同目錄的 `final-lr-handoff-portable-split.zip`。

## 給遊戲整合負責人的檔案

| 檔案 | 用途 |
|---|---|
| `game-lr.json` | 遊戲載入的 LR 參數，包含全部前處理 |
| `vectors.json` | 空歷史、已答三題、固定前三題歷史三種情境，各五題預測 |
| `replay-game-lr.mjs` | 用 Node.js 比對 JSON 模型與 Python 參考數字 |
| `question_bank.json` | 與模型配對的題庫 |
| `delivery-receipt.json` | 完整模型版本、訓練數量、檔案 SHA-256 與比對結果 |
| `bundle/` | Python 參考模型，使用 v3 Bundle 格式 |
| `ml/` | 支援 v3 Bundle 的 Python 原始碼與套件設定 |
| `handoff-manifest.json` | 交接套件逐檔 SHA-256 |

## 在 JavaScript 計算答對機率

按照 `game-lr.json` 的 `ordered_feature_names` 建立同順序陣列。每個候選題各建一列；同一輪候選題共用相同的月齡及先前作答歷史。

| 特徵 | 如何建立 |
|---|---|
| `age_month` | 幼兒月齡 |
| `question_difficulty` | 候選題在題庫的 `level` |
| `n_options` | 候選題選項數，本版正式題為 9 |
| `seq_num` | 正在選的正式題序，1–10 |
| `type_color`、`type_shape`、`type_size`、`type_hybrid`、`type_knowledge`、`type_logic` | 與候選題 `question_type` 相同的欄位設 1，其餘設 0 |
| `history_count` | 同場已完成的正式題數；第一題為 0 |
| `historical_accuracy` | 同場先前作答的答對比例；第一題為 null |
| `recent_accuracy` | 同場最近三題的答對比例；已有一至兩題時用目前全部；第一題為 null |
| `historical_mean_response_time` | 同場先前作答的平均反應時間，單位秒；第一題為 null |
| `historical_mean_audio_replays` | 同場先前作答的平均語音重播次數；第一題為 null |

歷史從該場第一道正式題開始累積。第零關練習及另一場的作答分開處理。選下一題時，使用目前已完成作答的歷史。

對每一欄 i，依序計算：

1. 值為 null 時，以 `imputer_statistics[i]` 補值。
2. 標準化：`x[i] = (value[i] - scaler_mean[i]) / scaler_scale[i]`。
3. 線性分數：`z = intercept + Σ coefficients[i] * x[i]`。
4. 答對機率：`p = 1 / (1 + exp(-z))`。參考 JS 使用正負分支，讓極端 z 也可穩定計算。

陣列長度為 15。`0` 表示有效數值，`null` 表示待補值。遊戲記錄結果時使用 JSON 中完整的 `model_version`。

## 執行跨語言數值比對

在解壓目錄執行：

```bash
node replay-game-lr.mjs game-lr.json vectors.json
```

本次結果：15 筆全數相符，最大機率差 0。另以全部 700 筆訓練特徵執行 JavaScript 比對，最大差 2.22e-16。檢查容差為 1e-12。向量檔的 `inputs_by_model.logistic_regression` 提供特徵陣列，`expected_by_model.logistic_regression.predictions` 提供對應機率；`request` 提供月齡、歷史與候選題，可用來驗證遊戲自己的特徵建立流程。

## Python 參考推論

使用 Bundle 中記錄的 Python 與套件版本。本次為 Python 3.13.7、numpy 2.4.6、scipy 1.17.1、scikit-learn 1.8.0、joblib 1.6.0。套件原始碼隨交接檔提供；在已備妥相同依賴的環境中，從解壓目錄執行 `python -m pip install --no-deps ./ml`，再執行下例。

```python
import json
from adaptive_ml.delivery.inference import InferencePredictor
from adaptive_ml.delivery.inference_contract import read_inference_request

bank = json.load(open("question_bank.json"))
model = json.load(open("game-lr.json"))
vectors = json.load(open("vectors.json"))
predictor = InferencePredictor(
    "bundle", expected_model_version=model["model_version"], bank=bank, trusted_local=True,
)
request = {**vectors["cases"]["empty_history"]["request"], "model_id": "logistic_regression"}
result = predictor.predict(read_inference_request(json.dumps(request)))
print(result)
```

## 遊戲整合驗收

2026-12-12 前端接線已依使用者於比較後確認，預設採凍結 LR、最接近 92% 目標答對率選題，取代 mock IRT。遊戲不輸出 mock θ／SE；模型、題庫完整性驗證、測試檢查畫面及下載證據重算方式見 [遊戲整合與驗收指南](../game/LR_INTEGRATION.md)。最新本機驗收與實機待辦記於 [現行進度](DEVELOPMENT_PROGRESS.md)。下方清單為交付驗收範圍。

- 三組向量的特徵陣列、候選題順序及機率與遊戲實作相符。
- 第一道題可用空歷史預測；作答後可更新歷史並選下一題。
- 同場已答題目及 Round 2 另一場已使用的題目依現有規則排除。
- 完整跑完十題，核對遊戲記錄的模型版本、每題預測及上傳資料。

模型匯出、重新訓練及跨語言數值比對已完成。整包檔案以 `handoff-manifest.json` 記錄 SHA-256。遊戲接線與瀏覽器驗收由整合端完成，實際平板十題操作仍需驗收；詳見上述指南與現行進度。

完整回歸為 737 通過、0 失敗、16 項平台測試待補跑；分組修復與驗收結果見 [調參報告](FINAL_TUNING_REPORT.md#測試結果)。

## Windows 平台補測

在具備專案 Python 依賴與 PowerShell 的 Windows 電腦，從 repo 根目錄執行：

```powershell
python -m pytest ml/tests -q -ra
```

確認 `test_cleanup.py` 的 15 項測試與 `test_failed_input_diagnostics_publish_after_transient_windows_lock` 均執行通過。它們分別驗證檔案清理保護及 Windows 鎖檔後的診斷輸出。
