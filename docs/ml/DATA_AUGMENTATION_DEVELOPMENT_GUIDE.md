# Synthetic Data Generation & Augmentation

## 1. 任務目標與開發守則

本次使用既有模擬快照重建混合資料。原開發計畫的 `generate_empirical.py` 與 `merge_datasets.py` 為提案。現行入口為 `data/generator.py` 與 `ml/scripts/prepare-final-cohort.py`。各步驟均從 repo 根目錄執行，使用新輸出目錄。

## 2. 工程測試資料（round1-v1）

從 repo root 執行 PowerShell，先依 `ml/README.md` 完成環境設定：

```powershell
New-Item -ItemType Directory -Force data/synthetic/generated | Out-Null
adaptive-ml generate --children 140 --seed 42 --out data/synthetic/generated/baseline-140
```

輸出目錄須尚不存在。輸出為 `round1.json`（RTDB root）及 `round1.manifest.json`。可用 `--bank`、`--plans` 指定題庫及計畫，預設為 `content/question_bank.json`、`web/src/setup/question-plans.json`；`--anomaly` / `--all-anomalies` 是異常測試用途，不是資料增強。

| 程式 | 責任 |
|---|---|
| `ml/src/adaptive_ml/cli.py` | generate CLI、輸出 snapshot 與 manifest |
| `ml/src/adaptive_ml/data/synthetic.py` | `generate()` 配置 plans、ID；`_simulate()` 模擬每名幼兒 |
| `ml/src/adaptive_ml/data/ingest.py` | 讀取 RTDB JSON 與來源、雜湊 |
| `ml/src/adaptive_ml/data/validate.py` | 驗證題庫、作答、完整場次 |
| `ml/tests/test_synthetic.py` | 原生成器測試 |

### 2.1 生成邏輯（round1-v1）

1. 使用 `Random(seed)` 洗牌現有 R1 plans，依序分配，超過 plan 數則循環。每名幼兒一場、十道正式題。
2. 月齡 age 在 36–71 均勻抽樣；ability = (age − 54)/12 + Normal(0, 0.8²)；speed = Uniform(1, 3)。能力及速度在同一場內共享。
3. 難度 level、猜測機率 c = 1/n_options，答對機率 p = c + (1−c)/(1+exp(0.55×(level−3)−ability))。抽 Bernoulli(p) 決定正誤，再從對應合法選項抽樣。
4. 重播次數 r = Bernoulli(0.17) + Bernoulli(0.04)。作答時間 RT = round(0.3 + speed × Uniform(0.55,1.65) + 2.2×r, 3)。
5. 以固定首次音檔 2200 ms、feedback 1800 ms 推進時間，輸出 children、sessions、responses（1–10）。

上述分布是人工設定的工程假設。用於流程驗證，與下方 SDV 生成流程分開。

## 3. Step 1 — 準備授權快照

依 [根 README](../../README.md#資料取得與重現) 確認授權，按 [ML README](../../ml/README.md#31-environment-setup) 安裝環境。使用 `data/real/round1.json` 與根目錄 `synthetic_data.json`。若已有本機 `provenance.csv`，可逐場核對 session_id、child_id 及來源。合併腳本只需兩份 JSON 及題庫、出題表。

```powershell
Get-FileHash data/real/round1.json,synthetic_data.json -Algorithm SHA256
```

| 快照 | SHA-256 |
|---|---|
| Round 1 | `78d3839c96712f7ec89fc475ac66756e31965e1ed203906cf5e5164f1ab5be2a` |
| Synthetic | `1d66a5c5792365a9eddb5a442c208783203fb9bad6efa6bf63e1b2c895c30d01` |

## 4. Step 2 — SDV 重新生成（選用）

重建交付資料請直接從 Step 3 開始。重新生成需另備 SDV、pandas。現有來源對照的 101 場分組指紋與 ID 生成順序均符合腳本。原始執行環境未保存，以下命令無法保證逐筆重現原快照。

```powershell
python -m pip install pandas sdv
python -m pip check
python -m pip show pandas sdv
python data/generator.py data/real/round1.json
```

現行腳本使用 GaussianCopulaSynthesizer、seed 42、ID seed 2026，按幼兒分組保留驗證及測試資料，生成 101 場。UUID 與時間戳會影響輸出。新目錄 `synthetic/REAL_<時間>/` 內含 `synthetic_round1_rtdb.json`、`provenance.csv`、`manifest.json`、`profile_report.csv`、`validation_metrics.csv` 及逐題資料。來源對照須與 JSON 一起受控保存。此流程的診斷分數與六模型外折評估分開解讀。

## 5. Step 3 — 重建混合資料

```powershell
$cohort = 'data/processed/reproduce-01'
python ml/scripts/prepare-final-cohort.py --real data/real/round1.json `
    --synthetic synthetic_data.json --out $cohort
if ($LASTEXITCODE -ne 0) { throw 'Cohort validation failed' }
Get-Content "$cohort/validation-summary.json"
Get-FileHash "$cohort/augmented.json" -Algorithm SHA256
```

腳本以題庫及 plans 驗證真實場次、選出同版模擬資料並檢查身分互斥。僅在新副本重編 15 個不合規的模擬 ID。核對 `augmented.manifest.json` 與 `provenance.json`。預期 22 real、48 synthetic、700 筆（650 對、50 錯），39 場題序警示，無拒收。混合 JSON SHA-256 為 `81d37c75b99b7d786a329b305be2f8620f738dd19618c9734d6852ab1190c15e`。

與 Git 保存的 [manifest](../../data/processed/final-cohort-v1/augmented.manifest.json) 及 [驗證摘要](../../data/processed/final-cohort-v1/validation-summary.json) 核對。這兩個檔案只記錄版本、雜湊、計數及驗證結果。混合資料與逐場對照保留在新 run。

## 6. Step 4 — 真實資料調參與混合重訓

先按 [實驗指南](EXPERIMENT_GUIDE.md) 完成 Step 1–3，或取得包含逐筆資料及分折的授權封存。以下以 `$run` 為含 `experiment-config.json` 與 `experiment/` 的完整目錄。Git 中的比較摘要可直接閱讀。稽核模式仍需完整證據。

```powershell
$experiment = "$run/experiment"
$config = "$run/experiment-config.json"
python ml/scripts/run-final-lr.py --experiment-run $experiment --config $config --audit-only
if ($LASTEXITCODE -ne 0) { throw 'Evidence audit failed' }
```

若已取得原 LR 專用調參封存，直接指定其目錄為 `$tuning`。需要重現搜尋時才執行以下指令，使用新目錄。預期 8 組設定、32 次 fits，輸出 `approval-request.json`。

```powershell
$tuning = "$run/lr-tuning"
python ml/scripts/run-final-lr.py --experiment-run $experiment --config $config --out $tuning
if ($LASTEXITCODE -ne 0) { throw 'LR tuning failed' }
```

核對 `final/manifest.json` 的 LR 設定、欄序、資料指紋與 [調參報告](FINAL_TUNING_REPORT.md)。遊戲版本的核准指紋以交付 receipt 為準。重新搜尋所得指紋若不同，視為新實驗，須另行核准。直接使用現有模型請依 [交接指南](FINAL_MODEL_HANDOFF.md) 重載。

僅在團隊已核准該次證據後，由審核人填入實際核准資訊。此命令會建立核准紀錄、執行 T1/T3/T4、重訓 LR 並匯出 v3。

```powershell
$reviewer = Read-Host '實際審核人'
$reference = Read-Host '核准紀錄'
python ml/scripts/deliver-final-lr.py --cohort $cohort --tuning-run $tuning `
    --source-features "$experiment/features" --reviewer $reviewer `
    --review-reference $reference --out "$run/lr-delivery"
if ($LASTEXITCODE -ne 0) { throw 'Delivery failed' }
```

## 7. Step 5 — 驗收與研究限制

確認 `delivery-receipt.json` 的資料數、模型版本、700 筆預測差及 15 筆 JS 重播結果。見 [模型交接](FINAL_MODEL_HANDOFF.md)。混合資料標記 synthetic／engineering，禁止用於獨立泛化評估。Round 2 僅供後續外部驗證。

## 8. 交付清單

Private repository 保留既有快照、程式、題庫、混合資料摘要、折模型、遊戲 JSON、向量與比較報告。既有逐筆資料與核准資訊的存取範圍須由團隊確認。混合資料與來源對照依授權保存。
