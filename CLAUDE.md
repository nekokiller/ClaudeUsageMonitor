# CLAUDE.md

Claude Usage Widget：常駐 Windows 桌面的小工具，讀取 Claude Code 留在本機的
OAuth 憑證，呼叫 Anthropic 未公開文件化的用量端點，顯示多個訂閱帳號的
5 小時／7 天用量。主程式只有 `src/widget.py` 一支（tkinter，無框架）。

## 安全紅線

- 絕對不要輸出 `.credentials.json` 的內容（`cat`、`Get-Content`、貼進對話都不行）。
  只用 `Test-Path` 這類方式確認檔案存不存在。
- 不要把 access／refresh token 寫進 `widget_debug.log`、測試輸出或對話。
  log 只記 HTTP 狀態碼。
- 憑證檔與 `config.json` 不進版控（已列在 `.gitignore`）。

## 命名規範

細節見 README 的「文件命名規範」與「分支命名規範」，重點：

- **文件**：常駐文件不加前綴與日期（例如 `docs/TESTING.md`）；一次性紀錄用
  `前綴-YYYYMMDD-中文主題.md`，前綴為 `Eval`／`Plan`／`Feat`／`Fix`／`Test`。
- **分支**：`類型/類型-YYYYMMDD-english-topic`（雙前綴），類型為
  `feat`／`fix`／`docs`／`refactor`／`test`／`chore`。`main` 不套規範，
  分支合併後本機與 `origin` 都要刪。
- **Commit 訊息**：`類型: 中文摘要`，結尾只保留 `Co-Authored-By:` 一行，
  不要加 `Claude-Session:` 或其他 trailer。

## 開發

- 改完程式先跑離線測試（不需網路與憑證）：
  `python -m unittest discover -s tests -v`
- 完整測試流程（含真實帳號整合測試、EXE 打包）見 `docs/TESTING.md`。
- 未經指示不要 commit 或 push。

## 這個專案特有的坑

- 用量端點與回應欄位是社群逆向工程的成果，沒有官方文件，Anthropic 隨時可能改，
  改壞了要從 `widget_debug.log` 的狀態碼與錯誤訊息回推。
- 同一組憑證不要讓兩個程式同時 refresh：refresh token 會輪替，慢的那份會失效。
  這是每個帳號各用一個 `CLAUDE_CONFIG_DIR` 的原因。
- 沒設 `CLAUDE_CONFIG_DIR` 時，帳號身分在家目錄的 `~/.claude.json`，
  不是 `~/.claude/.claude.json`；有設才會在那個資料夾裡面。
