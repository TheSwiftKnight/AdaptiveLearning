# ML 稽核：現行風險與歷史索引

> `archive/` 不納入 Git；本文提及的本機快照僅供歷史追溯，其他組員不必取得。需要歷史版本時可查 Git history。現行開發與驗收不依賴 archive。

原 2026-12-02 audit（`8661ce2`）及 M1.2、M3.1、T7 後續稽核均完整封存於 歷史稽核（選用本機參考：`archive/2026-12-05/snapshot/docs/ml/AUDIT_REPORT.md`）。原 SOURCE/VERIFIED/UNKNOWN 與行號只適用當時快照。現行工程進度查 [Development Progress](DEVELOPMENT_PROGRESS.md)。本頁為文件整理，未重新稽核部署或程式。

## 尚需核實

- 正式部署 commit、Rules、收案範圍、當前題庫真實 export、資料品質、重做及跨裝置同人異碼；完成者才上傳，存在退出選擇偏差。
- 匿名 ID 只能作群組代理，不能證明同人唯一；children/session 獨立寫入，Rules 僅檢部分欄位。成功上傳不等於正式研究合格。依 [Validation Policy](VALIDATION_POLICY.md) 查實際離線規則。
- 關卡、題序、anchor、題型相依；類別稀少及各折缺類需揭露分母與未定義指標。能力 SE 條件於固定 b；不代表獨立效度。Round 2 B 的適性曝光不可直接與 A 混合。
- T1–T10 與 Research Gate 簡化已通過工程驗收；正式實收資料、模型選擇、部署及 TypeScript 整合仍待完成。舊版 35 場屬歷史驗收。

## 相容性與信任邊界

- v0.5.0 九格正式題、三 anchor；v0.4.2 依固定快照獨立回歸，不混用 dataset/split/model。數值收斂 A1 已解決 v5 外折 3 問題；詳見歷史進度。
- 平台 rule-based predictor 與六個研究比較模型獨立；舊 XGBoost baseline 僅歷史參考。前端 mock IRT 非正式校準參數。
- T7 即使選模型子集仍驗整份 T6 run；SHA-256/語意指紋核對完整性，但若 manifest 與產物一同替換，無外部信任錨點不能認證來源。只載入可信本機模型。
- 歷史 audit 的 MISSING/PARTIAL 是當時狀態，不得用於判定現行 T1–T6 是否完成。具體差異查原始快照；當前契約見 [Data Schema](DATA_SCHEMA.md)、[Version Management](VERSION_MANAGEMENT.md)。
