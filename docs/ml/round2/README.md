# Round 2 分析與目標機率選定

| 檔案 | 說明 |
|---|---|
| `bootstrap_ci.py` | 以 `round2_data.json` 與 `models/game-lr.json` 重算 Round 2 指標及 95% CI |
| `bootstrap_ci.json` | 上述腳本的輸出 |
| `threshold-sweep.csv` | 不同目標機率的離線選題模擬 |
| `browser-play/target-*.json` | 目標 0.80、0.90、0.92、0.95 的瀏覽器測試摘要 |

## 重現 Round 2 指標

從 repo 根目錄執行，需要 `numpy` 與 `scikit-learn`：

```powershell
python docs/ml/round2/bootstrap_ci.py
```

CI 以幼兒為單位重抽樣 2,000 次（percentile bootstrap，seed 0），模型不重新訓練。腳本會確認 30 位幼兒都完成兩個條件，且重算的條件 B 機率與遊戲紀錄一致。

## 目標機率

- `threshold-sweep.csv` 每列是一次選題：`target` 為目標機率，`level`、`p` 為選中題目的難度與預測機率，`min`、`max` 為當時所有候選題預測機率的最小與最大值。`min > target` 或 `max < target` 表示所有候選題都在目標同一側。
- 瀏覽器測試由腳本自動操作，使用 60 個月的月齡設定，每個目標各測試全對、全錯、前五題對後五題錯三種作答模式。這些是測試場次，不含幼兒資料。
- 0.80、0.90、0.92 於 2026-12-12 測試。0.95 為 2026-12-27 額外補充的測試，結果與先前趨勢一致：目標機率越高，選到的 Level 5 題目越少。

| Level 5 題數（共 10 題） | 0.80 | 0.90 | 0.92 | 0.95 |
|---|---:|---:|---:|---:|
| 全對 | 9 | 7 | 5 | 2 |
| 全錯 | 9 | 5 | 3 | 1 |
| 前五題對後五題錯 | 9 | 6 | 5 | 2 |
