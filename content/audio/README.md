# 題目 MP3 放置處

目前 16 個 MP3 為使用者提供的新版語音，對應題庫版本 `prototype-0.3.2`，請勿沿用舊版指令。

不重複的朗讀稿與預期路徑見 [../tts-scripts.tsv](../tts-scripts.tsv)。文字唯一來源為 [../question_bank.json](../question_bank.json) 的 `prompt_text`；每種文字只需生成一次，`audio_paths` 若列有多個路徑（以 `; ` 分隔），複製同一音檔到各路徑即可。

把 MP3 放在這個目錄，依清單命名。全部補齊後，從專案根目錄執行 `npm run validate:audio --prefix web`。沒有音檔時，選項會鎖定，不能進行正式施測。
