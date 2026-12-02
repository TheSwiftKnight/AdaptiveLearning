# Adaptive ML · Milestone 1

從本機 Round 1 JSON 產生可追溯的逐題資料與品質報告。需要 Python 3.11+，執行期使用標準函式庫。從 repo root 安裝與執行測試。

```sh
python -m pip install -e "./ml[dev]"
python -m pytest -q ml
```

## Windows Troubleshooting

若 PowerShell 顯示 `WinError 5` 或 `PermissionError`，且錯誤路徑指向 `pytest-of-user` 或 `.pytest_cache`，請從 repo root 執行：

```powershell
$testDir = Join-Path $env:TEMP ("adaptive-ml-test-" + [guid]::NewGuid().ToString())
python -m pytest -v ml --basetemp "$testDir" -p no:cacheprovider
```

`--basetemp` 為每次執行指定新的暫存目錄，`-p no:cacheprovider` 停用 `.pytest_cache`。請以這次執行的測試摘要判定結果；若仍有案例失敗，請查閱該案例的 traceback。

## 實測版 Fixture

```sh
adaptive-ml ingest --source-kind fixture --input data/synthetic/round1_test_session.json --out data/processed/fixture/demo/raw
adaptive-ml validate --input data/processed/fixture/demo/raw --bank content/question_bank.json --plans web/src/setup/question-plans.json --out data/processed/fixture/demo/clean
```

預期 1 場、10 筆有效作答，2 筆答對。單場測試版 payload 缺 RTDB 外鍵時，使用 canonical payload 的 SHA-256 取得穩定的 `fixture-<sha256>` 場次鍵。移動檔案或重排 JSON object 鍵會保留同一場次鍵。

## 合成資料

```sh
adaptive-ml generate --children 30 --seed 42 --bank content/question_bank.json --plans web/src/setup/question-plans.json --all-anomalies --out data/synthetic/generated/demo
adaptive-ml ingest --source-kind synthetic --input data/synthetic/generated/demo/round1.json --out data/processed/synthetic/demo/raw
adaptive-ml validate --input data/processed/synthetic/demo/raw --bank content/question_bank.json --plans web/src/setup/question-plans.json --out data/processed/synthetic/demo/clean
adaptive-ml ingest --source-kind synthetic --input data/synthetic/generated/demo/anomalies/missing-response.json --out data/processed/synthetic/missing-response/raw
adaptive-ml validate --input data/processed/synthetic/missing-response/raw --bank content/question_bank.json --plans web/src/setup/question-plans.json --out data/processed/synthetic/missing-response/clean
```

`generate` 依 seed 洗牌分配 Round 1 plans，超過 plan 數量會循環並記錄輪次。每位虛構幼兒完成十題。相同 Python 環境、seed、設定、題庫與出題表可重現 JSON 與 manifest。每個輸入配有同名 `.manifest.json` sidecar，記錄來源、輸入 SHA-256、seed、題庫版號、題庫與出題表雜湊、plan assignments 和生成設定。`ingest` 自動檢查 sidecar 或讀取明示的 `--manifest`。可用 `--anomaly NAME` 重複指定個別測例，或用 `--all-anomalies` 建立所有獨立測例；各測例 sidecar 記錄預期 issue code。合成資料與測試版資料限用工程驗證。

## 授權的本機正式匯出

```sh
adaptive-ml ingest --source-kind real --format root --input data/raw/round1.json --out data/processed/real/r1/raw
adaptive-ml validate --input data/processed/real/r1/raw --bank content/question_bank.json --plans web/src/setup/question-plans.json --out data/processed/real/r1/clean
```

`--format` 支援 `auto`（預設）、`single`、`root` 與 `sessions`。歧義或空節點可明示格式。作答容器可為 object、從索引 0 開始的 array，或索引 0 為 null 的 Firebase 1-based array。正式單場 payload 請用 `--session-id` 提供交付方確認的 RTDB 鍵。可重複指定 `--input` 核對同來源的多份 snapshot，或重複指定 `--bank` 與 `--plans` 提供不同版本。缺相應題庫的場次會被隔離。若要保留正式交付的來源聲明，可經 `--manifest` 帶入含 `source_kind` 與 `input_sha256` 的 JSON。

使用新的 `--out` 目錄。正式輸入存放 `data/raw/`，逐筆資料與驗收產物存放 `data/processed/`，合成批次存放 `data/synthetic/generated/`。這些目錄均由 Git 忽略。

## 輸出與對帳

正式交付的研究來源由團隊確認，操作者依交付範圍指定 `source_kind` 與題庫快照。讀取報告時，`children` 的分母是 session 引用的合法格式 Child ID 集合；root 節點合法性須另外核對。各欄位處置、跨版本重驗和已驗收的正式範圍分見 [m1-v1 規則表](../docs/ml/VALIDATION_POLICY.md)、[版本保存規範](../docs/ml/VERSION_MANAGEMENT.md) 與 [M1.1 最終驗收](../docs/ml/DEVELOPMENT_PROGRESS.md#m11-最終驗收)。

| 階段 | 檔案 | 內容 |
|---|---|---|
| ingest | `raw_responses.jsonl`、`session_index.jsonl`、`ingestion_summary.json` | 逐題原值、場次 metadata、檔案雜湊、原始鍵與 JSON path、欄位存在性、解析或缺題診斷 |
| validate | `cleaned.jsonl`、`rejects.jsonl`、`sessions.jsonl` | 有效列按場內 seq 排序與題庫 metadata；隔離列含直接錯誤、連帶隔離、待覆核和去重狀態 |
| validate | `issues.jsonl`、`warnings.jsonl`、`structural_missing.jsonl`、`quality_report.json` | 規則代碼、政策版本、原值及定位；分布與對帳計數 |

JSONL 每行一筆 JSON object，可用 `json.loads(line)` 讀取。正式分析用 `eligible_formal_round1`；`eligible_round1` 只表示場次通過 R1 技術條件。必填欄位、選項／標籤、版本或序號不符時隔離整場。相同場次鍵與 payload 的重複只保留一份；同鍵不同 payload 隔離。時間逆序、同一幼兒多場 R1 或月齡衝突列待覆核。RT 大於 60 秒（可用 `--long-rt-seconds` 改寫）、整場全錯及出題表差異列警告並保留有效資料。缺題保留缺題數與定位。結構性缺值以 null 保留，並可用 presence 欄辨識原來是否有鍵。

場次的 valid、rejected、pending、deduplicated 加總為讀入場次。已攤平列的 valid、rejected、quarantined_with_session、pending、deduplicated 加總為讀入列；missing 與 unreadable 另計。warnings 與結構性缺值可和上述狀態重疊。品質報告各分組的 `read` 為該組缺值率分母，`correct`／`incorrect` 只統計有效列。CLI 回傳 0 表示階段完成並產出報告，包含已被隔離的資料品質個案。無法解析整份輸入或 envelope 時仍寫診斷並回傳 1；參數、manifest、配置或 I/O 錯誤回傳 2。
