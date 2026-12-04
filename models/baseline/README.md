# Rule-based Baseline：預測幼兒是否會答對

給定「幼兒資訊」與「一題或一份題目集」，預測這位幼兒對**每一題**是否會答對。平台可以把候選題目整份丟進來，依輸出決定下一題要出哪一題。

---

## 1. 功能總覽

| 功能 | 說明 |
|---|---|
| 批次預測 | 輸入一位幼兒加一題／多題，輸出每題「是否會答對」 |
| 資料檢驗（選用） | 用真實作答 CSV 評估這組參數準不準（Log Loss、Brier、AUC 等） |

---

## 2. 環境需求

- Python 3.8+
- 核心預測：**不需要安裝任何套件**
- 只有使用 `--eval`（資料檢驗）時才需要：`pandas`、`numpy`、`scikit-learn`

```bash
pip install pandas numpy scikit-learn   # 僅 --eval 需要
```

---

## 3. 快速開始

專案內附範例輸入 `input.json`：

```bash
python baseline.py --input input.json --output out.json
```

輸出：

```json
[
  {"question_id": "L1_color_01",  "predicted_correct": true,  "p_correct": 0.8445},
  {"question_id": "L2_size_03",   "predicted_correct": true,  "p_correct": 0.6021},
  {"question_id": "L4_shape_05",  "predicted_correct": false, "p_correct": 0.2592},
  {"question_id": "L5_hybrid_02", "predicted_correct": false, "p_correct": 0.172}
]
```

（範例中的幼兒為 42 個月大、正要作答第 3 題。）

---

## 4. 輸入格式

輸入是一份 JSON，包含 `child` 與 `questions` 兩個欄位：

```json
{
  "child": {"child_id": "C001", "age_month": 42, "seq_num": 3},
  "questions": [
    {"question_id": "L1_color_01", "question_type": "color", "question_difficulty": 1, "n_options": 3},
    {"question_id": "L2_size_03",  "question_type": "size",  "question_difficulty": 2}
  ]
}
```

`questions` 可以是**陣列**（題目集），也可以是**單一物件**（單題）。

### 4.1 `child`（幼兒資訊）

| 欄位 | 必填 | 型別 | 說明 |
|---|---|---|---|
| `age_month` | ✅ | number | 月齡（以月為單位）。專案對象為 3～5 歲，約 36～71 個月 |
| `seq_num` | ❌ | int | 孩子**即將作答的是這個 session 的第幾題**，預設 `1` |
| `child_id` | ❌ | string | 匿名 ID，僅供識別，**不參與計算** |

### 4.2 `questions[]`（題目）

| 欄位 | 必填 | 型別 | 說明 |
|---|---|---|---|
| `question_id` | ✅ | string | 題目代號，會原樣出現在輸出中 |
| `question_type` | ✅ | string | 技能類別：`color`、`shape`、`size`、`hybrid`（其他值會報錯） |
| `question_difficulty` | ✅ | number | 題庫難度（Level 0～5） |
| `n_options` | ❌ | int | 孩子可點選的選項數。**沒給時依難度推導**（見下表） |
| `seq_num` | ❌ | int | 這一題自己的題號；有給就覆蓋 `child.seq_num` |

### 4.3 選項數的推導規則

沒有提供 `n_options` 時，依題庫 Level 對應：

| `question_difficulty` | 對應題庫 | 選項數 |
|---|---|---|
| 0 | 操作教學（第零關） | 1 |
| 1 | Level 1 | 3 |
| 2 | Level 2 | 6 |
| 3 | Level 3 | 3 |
| 4 | Level 4 | 9 |
| 5 | Level 5 | 9 |

難度不在 0～5 之間時，必須明確提供 `n_options`，否則會報錯。若題庫日後有調整，建議每題都直接帶上 `n_options`，不要依賴推導。

### 4.4 關於 `seq_num` 的用法

題目集通常是「下一題的候選清單」，所以所有題目共用 `child.seq_num`（孩子即將作答的題號）。只有在你想為不同題目指定不同題號時，才需要在題目內單獨帶 `seq_num`。

---

## 5. 輸出格式

輸出是一個陣列，順序與輸入的 `questions` 相同：

```json
[
  {"question_id": "L1_color_01", "predicted_correct": true,  "p_correct": 0.8445},
  {"question_id": "L4_shape_05", "predicted_correct": false, "p_correct": 0.2592}
]
```

| 欄位 | 型別 | 說明 |
|---|---|---|
| `question_id` | string | 與輸入相同 |
| `predicted_correct` | bool | `P(答對) ≥ threshold` 時為 `true`（預設門檻 0.5） |
| `p_correct` | float | 預測答對機率（四捨五入到小數 4 位）。 |

---

## 6. 使用方式

### 6.1 命令列

```bash
# 結果印到畫面
python baseline.py --input input.json

# 結果寫入檔案
python baseline.py --input input.json --output out.json

# 調整門檻
python baseline.py --input input.json --threshold 0.6
```

| 參數 | 說明 |
|---|---|
| `--input PATH` | 輸入 JSON 檔；`-` 代表從 stdin 讀入 |
| `--output PATH` | 輸出 JSON 檔（預設印到 stdout） |
| `--threshold X` | 判定門檻，`P(答對) ≥ X` 視為會答對，預設 `0.5` |
| `--eval CSV` | 改用資料檢驗模式（見第 8 節） |
| `--split_file PATH` | 搭配 `--eval`，只評估 `child_split.json` 內的 test 幼兒 |

---

### 各輸入特徵對預測的影響

| 特徵 | 變大時，P(答對) | 說明 |
|---|---|---|
| `age_month` | ↑ | 月齡越大，能力越高 |
| `question_difficulty` | ↓ | 難度越高越不容易答對 |
| `question_type` | 依類型 | 預設 hybrid 最難、shape 次之、size 中等、color 最容易 |
| `n_options` | ↓（真的會的部分不變） | 選項越少，盲猜的下限越高；9 選 1 的下限約 11%，3 選 1 約 33% |
| `seq_num` | ↓（輕微） | 疲勞效應，影響很小 |

---

## 7. 參數與調整

所有參數都是**先驗假設**，放在 `baseline.py` 最上方的 `DEFAULT_PARAMS`。

| 參數 | 預設值 | 意義 |
|---|---|---|
| `age_center_month` | 54 | 能力為 0 的月齡（4.5 歲） |
| `age_scale_month` | 12 | 每差幾個月，能力差 1 單位 |
| `difficulty_center` | 2.5 | 中間難度 |
| `difficulty_step` | 0.7 | 難度每升一級，門檻上升多少 |
| `skill_offset` | color −0.4、size 0.0、shape 0.3、hybrid 0.6 | 各技能的難易偏移，越大越難 |
| `base_shift` | 0.8 | 整體校正，越大整體越容易 |
| `fatigue_per_item` | 0.03 | 每多一題的疲勞扣分 |
| `slip` | 0.03 | 會做也可能手滑，「真的會」的機率上限為 1 − slip |

---

## 8. 用真實資料檢驗（選用）

Round 1 資料收集完後，可用 `--eval` 檢查這組參數預測得準不準：

```bash
python baseline.py --eval responses.csv
python baseline.py --eval responses.csv --split_file child_split.json   # 只看 test 幼兒
```

### CSV 欄位

| 欄位 | 必填 | 說明 |
|---|---|---|
| `child_id` | ✅（搭配 `--split_file` 時） | 幼兒 ID |
| `age_month` | ✅ | 月齡 |
| `question_type` | ✅ | color / shape / size / hybrid |
| `question_difficulty` | ✅ | 難度 |
| `seq_num` | ✅ | 該 session 第幾題 |
| `is_correct` | ✅ | 實際是否答對（0/1 或 bool），評估用的標籤 |
| `n_options` | ❌ | 沒有或空白時依難度推導 |
| `round`、`is_test_data` | ❌ | 若存在，只使用 `round == 1` 且非測試資料的列 |

欄位名稱必須與上表完全一致，不接受其他命名。

### 輸出指標

| 指標 | 說明 |
|---|---|
| `n` | 評估的作答筆數 |
| `accuracy_at_0.5` | 以 0.5 為門檻的二元預測準確率 |
| `log_loss`、`brier` | 機率預測的品質，越小越好 |
| `roc_auc` | 排序能力，越接近 1 越好 |
| `mean_pred`、`mean_true` | 平均預測機率與實際正確率，兩者差距大代表整體偏高或偏低 |

---