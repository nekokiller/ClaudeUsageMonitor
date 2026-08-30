# Claude Usage Widget（多帳號額度小工具）

常駐在螢幕角落、同時顯示多個 Claude Pro/Max 帳號「5 小時」與「7 天」
用量百分比的小工具。帳號數量不限，設定檔裡列幾個就顯示幾列。原理跟 [OpenUsage](https://github.com/robinebers/openusage)
一樣：讀取 Claude Code CLI 登入後留在本機的 OAuth 憑證，呼叫 Anthropic
內部的用量查詢端點。**這不是官方功能**，是社群（ccusage、claude-usage
等開源專案）逆向工程整理出來的方式，Anthropic 隨時可能調整格式，
到時候可能需要跟著修正程式。它只會讀取用量資訊，不會動到你的對話內容。

## 事前準備

### 1. 安裝 Claude Code CLI

需要 Node.js（18 以上）。有的話直接：

```
npm install -g @anthropic-ai/claude-code
```

### 2. 分別登入每個帳號

Claude Code 預設把登入憑證存在 `%USERPROFILE%\.claude\.credentials.json`，
但**每個帳號都應該用專屬資料夾**，透過環境變數 `CLAUDE_CONFIG_DIR` 指定，
不要讓這個工具去讀預設的 `.claude`。原因有兩個：

- 你平常直接打 `claude` 時會在預設資料夾裡切換帳號，那裡的憑證屬於誰並不固定。
- 這個工具在 token 快過期時會把換發後的新 token **寫回**憑證檔，指向共用資料夾
  等於跟 Claude Code 自己搶著寫同一個檔案。

**每個帳號各開一個 cmd 視窗**，把結尾的數字換掉就是下一個帳號：

```
set CLAUDE_CONFIG_DIR=%USERPROFILE%\.claude-account1
claude
```

跑起來後輸入 `/login`，用第一個帳號完成瀏覽器登入流程。資料夾不存在沒關係，
Claude Code 會自己建。

第二個帳號另開一個視窗：

```
set CLAUDE_CONFIG_DIR=%USERPROFILE%\.claude-account2
claude
```

一樣 `/login`。要監看幾個帳號就重複幾次（`.claude-account3`、`.claude-account4`
⋯⋯），資料夾名稱可以自己取，只要跟 `config.json` 裡填的一致就行。

> 用 PowerShell 的話，設定環境變數的寫法是
> `$env:CLAUDE_CONFIG_DIR = "$env:USERPROFILE\.claude-account1"`。
> 環境變數只在該視窗有效，關掉就沒了，不會影響你平常的 `claude`。

> 之後只要這些憑證還有效，這個小工具就能一直讀到最新額度，不需要
> 你手動切換帳號或開網頁。憑證過期時，工具會自動用 refresh token 換
> 新的；如果連 refresh 都失敗，畫面上會顯示「請重新登入」，屆時照上面
> 的方式重新登入一次對應帳號即可。

### 3. 安裝 Python

到 [python.org](https://www.python.org/downloads/) 下載安裝 Python
3.9 以上版本，安裝時記得勾選 **Add python.exe to PATH**。

安裝完後開 cmd：

```
pip install -r requirements.txt
```

## 設定 config.json

第一次啟動程式時，會依照 `config.example.json` 的格式在專案根目錄自動建立
`config.json`。打開 `config.json`，把 `config_dir` 改成你實際使用的路徑
（跟上面登入時用的資料夾要一致）：

```json
{
  "accounts": [
    { "label": "", "config_dir": "%USERPROFILE%\\.claude-account1" },
    { "label": "", "config_dir": "%USERPROFILE%\\.claude-account2" },
    { "label": "", "config_dir": "%USERPROFILE%\\.claude-account3" }
  ],
  "active_config_dir": null,
  "refresh_interval_seconds": 180,
  "collapsed": false
}
```

- `accounts`：**要監看幾個帳號就列幾筆**，面板會依數量自動增減列數，
  用不到的直接把那一筆刪掉。改動這裡需要重新啟動小工具才會生效
  （面板的列是啟動時建好的）。

- `label`：顯示在小工具上的名稱。**留空的話會自動用該帳號的 email 與方案別**，
  例如 `someone@example.com · pro`；email 讀自該資料夾的 `.claude.json`，
  方案別讀自 `.credentials.json`，都是登入後就留在本機的資料，不會額外呼叫 API。
  想自己取名字（例如「公司」「私人」）就直接填進去，填了就以你填的為準。
- `active_config_dir`：判斷「目前使用中」要看哪個設定資料夾，預設 `null`
  表示自動判斷，通常不用改（見下面的「目前使用中的帳號」）。
- `refresh_interval_seconds`：多久查詢一次，預設 180 秒（3 分鐘）。
  不建議調到 60 秒以下，太頻繁容易被 Anthropic 限流。注意這是「每個帳號」
  各查一次，帳號越多同一輪的請求數越多。
- `collapsed`：面板現在是不是收合狀態。這一欄是程式自己維護的（點標題收合
  或展開時就會寫回來），下次啟動會沿用，通常不用手動改。

> 面板上顯示 email，但 `widget_debug.log` 只會記錄設定資料夾的名稱
> （例如 `.claude-account1`），所以 log 可以直接貼給別人看而不會洩漏 email。

## 執行

雙擊 `run_widget.bat`，螢幕右上角會出現一個深色小面板，依序顯示每個帳號的
用量長條圖跟重置倒數。

- **拖曳**：直接按住面板拖到你想要的位置，放開後會自動記住，下次啟動
  會出現在同一個位置。
- **收合／展開**：**點一下標題列**（「Claude 額度」那一行）就會把面板收成
  只剩標題那一小條，不會再擋到底下的其他視窗；再點一下（收合狀態下點面板
  任何地方都可以）就展開回來。收合期間標題會變成「Claude 額度 22%」，
  也就是**目前使用中那個帳號**的 5 小時用量，顏色跟長條圖同一套
  （綠 / 黃 / 紅）；使用中的帳號不在監看清單裡、或還沒查到資料時顯示 `--%`。
  背景查詢在收合期間照常進行，展開時看到的就是最新數字。收合狀態會記進
  `config.json`，關掉再開會維持原樣。
- **右鍵選單**：可以「收起面板 / 展開面板」、「立即重新整理」或「結束程式」。
- **「● 使用中」標籤**：標在你目前切換到的那個帳號上，該帳號的名稱同時會
  變成藍色，詳見下一節。
- `run_widget.bat` 會依序找 `.venv\Scripts\pythonw.exe`、
  `.venv\Scripts\python.exe`、`PATH` 上的 `pythonw`、`PATH` 上的 `python`，
  所以如果你在專案根目錄建了 `.venv`，雙擊 BAT 也會用到它。
- 如果只找得到 `python.exe`（少數精簡安裝會缺 `pythonw.exe`），會多一個
  黑色視窗開著，不影響功能。

## 目前使用中的帳號

你平常直接打 `claude`（沒有另外設 `CLAUDE_CONFIG_DIR`）時，用的是預設資料夾
`%USERPROFILE%\.claude`，而它的帳號資訊放在**家目錄底下的
`%USERPROFILE%\.claude.json`**，不是 `%USERPROFILE%\.claude\.claude.json`。
小工具會讀出那裡的 `oauthAccount`，跟每個監看帳號的 `oauthAccount` 比對，
在對得上的那一列標上「● 使用中」。

- 比對**優先看 `accountUuid`**，兩邊都沒有才退回比 email（不分大小寫）。
  兩者都判斷不出來時就不標 —— 寧可不標，也不要標錯。
- 每次更新（預設 3 分鐘）都會重讀一次，所以你中途在別的視窗 `/login` 換了
  帳號，面板會自己跟著換。整個判斷只讀本機檔案，不會多打任何 API。
- 如果目前使用的帳號**不在監看清單裡**，標題底下會出現一行灰字
  「目前使用中：xxx@xxx（未在監看清單）」，這樣就分得出來是「沒監看」
  而不是「偵測失敗」。

判斷「哪個資料夾算使用中」的優先序是：`config.json` 的 `active_config_dir`
→ 環境變數 `CLAUDE_CONFIG_DIR` → 預設的 `%USERPROFILE%\.claude`。只有一種
情況需要手動填 `active_config_dir`：你是從「已經設好 `CLAUDE_CONFIG_DIR` 的
視窗」啟動小工具的，這時環境變數會蓋過預設值，標示就會指到那個資料夾去。
填法：

```json
  "active_config_dir": "%USERPROFILE%\\.claude"
```

## 開機自動啟動（選用）

按 `Win + R`，輸入 `shell:startup` 開啟啟動資料夾，把 `run_widget.bat`
的捷徑丟進去即可。

## 打包成單一 exe（選用）

如果不想每台電腦都裝 Python，可以打包成獨立執行檔：

```
scripts\build_exe.bat
```

打包完成後，`dist\ClaudeUsageWidget.exe` 就是獨立執行檔。第一次啟動時會在
`dist` 資料夾內自動建立 `config.json`，再依需要修改帳號設定即可。

## 測試

改過程式之後，可以先跑一組不需要網路與憑證的離線測試：

```
python -m unittest discover -s tests -v
```

完整的測試流程（含真實帳號整合測試、EXE 打包驗證）請見
[`docs/TESTING.md`](docs/TESTING.md)。

## 疑難排解

- **面板顯示「找不到憑證檔」**：確認 `config.json` 裡的 `config_dir`
  跟你登入時設定的 `CLAUDE_CONFIG_DIR` 路徑一致。
- **面板顯示「請重新登入」**：那個帳號的憑證失效了，照上面步驟 2 用
  對應的 `CLAUDE_CONFIG_DIR` 重新登入一次。
- **沒有任何一列標「● 使用中」**：先看標題底下有沒有「目前使用中：⋯」那一行。
  有的話表示偵測正常，只是那個帳號沒被監看；沒有的話就是讀不到帳號資訊，
  確認你有用預設資料夾登入過，或照上面說明填 `active_config_dir`。
- **面板顯示「被限流，稍後自動重試」**：屬正常保護機制，工具會自動
  拉長更新間隔並重試，不用理它。
- 想除錯的話，同資料夾會有 `widget_debug.log`，記錄了每次請求的簡要
  結果（只記 HTTP 狀態碼，不含 token），有問題可以把內容貼給我，我再幫你
  調整程式。
- 這個工具用的端點跟欄位名稱是從社群公開資料整理出來的（不是官方文件），
  如果哪天 Anthropic 改了格式導致完全抓不到資料，把 `widget_debug.log`
  的內容或畫面上的錯誤訊息貼給我，我可以幫你更新程式碼。

## 文件命名規範

`docs/` 底下的文件分兩種：

- **常駐文件**：跟著程式一起維護、會反覆更新的，不加前綴也不加日期，例如
  `TESTING.md`。檔名必須穩定，否則每次更新都要跟著改連結，同一份文件的
  歷史也會被拆散在好幾個檔名底下。開頭寫一行「最後更新：年月日」。
- **一次性紀錄**：某個時間點做完就不再改的，用 `前綴-年月日-主題.md`，
  例如 `Eval-20260830-帳號切換.md`。日期是**建立日**（不是最後修改日），
  格式 `YYYYMMDD`，主題用中文。

| 前綴 | 用途 | 什麼時候寫 |
| --- | --- | --- |
| `Eval-` | 可行性、技術評估 | 動工前，回答「做不做得到、代價多少」 |
| `Plan-` | 實作計畫、設計方案 | 決定要做之後，回答「怎麼做、分幾步」 |
| `Feat-` | 功能設計與實作紀錄 | 做完之後，回答「這功能長怎樣、為什麼這樣設計」 |
| `Fix-` | 問題排查紀錄 | 出事之後，回答「為什麼壞、怎麼修的」 |
| `Test-` | 測試紀錄 | 實際跑完一輪測試，記錄當次的環境與結果 |

幾條配套規則：

- 一次性紀錄寫完就不改內容。結論被推翻的話另寫一份新的，舊的原樣留著當歷史；
  只是小幅補充的話，在檔案裡加一段「補充（年月日）」，不要動檔名上的日期。
- 測試「指引」是常駐文件（`TESTING.md`），測試「紀錄」才用 `Test-` 前綴，
  兩者不要混在一起。
- 兩類都套不上的（架構說明、設計決策⋯⋯）一律當常駐文件，不加前綴。
- 檔名有中文時，`git status` 預設會轉義成 `æ¨...`。這個 repo 已經
  設好 `git config core.quotepath false`，換一台機器 clone 後要再設一次。

## 分支命名規範

跟文件一樣，分支名稱也帶類型與日期：**`類型/類型-YYYYMMDD-英文主題`**。

- 第一層 `類型/` 是給工具看的：GitHub 的分支下拉、IDE、`git branch` 都會依
  斜線自動摺成群組，一眼看得出有哪幾類分支在進行。
- 斜線後面再重複一次類型，是為了讓分支名稱單獨出現在 commit 訊息、PR 標題、
  CI 記錄裡時，不必靠上下文也看得出類別。
- 日期是**開分支當天**，格式 `YYYYMMDD`，之後不管推了幾個 commit 都不更新。
- 主題用英文小寫，單字之間用 `-`，抓兩到四個字說清楚這條分支要做什麼；
  寫的是「要做的事」，不是檔名或函式名。

| 類型 | 用途 |
| --- | --- |
| `feat/` | 新功能 |
| `fix/` | 修 bug、修正錯誤行為 |
| `docs/` | 只動文件 |
| `refactor/` | 不改外部行為的重構 |
| `test/` | 只補測試 |
| `chore/` | 建置腳本、設定、相依套件等雜項 |

範例：

```
feat/feat-20260829-account-labels-from-profile
fix/fix-20260829-rate-limit-recovery-and-offline-tests
docs/docs-20260830-branch-naming
```

幾條配套規則：

- `main` 是唯一長駐分支，不套這套規範。
- 分支合併進 main 之後就刪掉（本機與 `origin` 都要刪）。日期是給「進行中的
  工作」用的，留著一堆已合併的舊分支，日期只會變成「這條放多久沒清」的提醒。
- 分支開出來就不改名。方向變了就開一條新的，讓日期與主題保持一致。

## 檔案說明

| 檔案 | 說明 |
| --- | --- |
| `src/widget.py` | 主程式 |
| `tests/test_widget_offline.py` | 離線煙霧測試（不需網路與憑證） |
| `config.example.json` | 可提交版本控制的設定範例 |
| `config.json` | 本機帳號與顯示設定；首次啟動時產生，不提交 Git |
| `requirements.txt` | Python 套件需求 |
| `run_widget.bat` | 雙擊啟動用 |
| `scripts/build_exe.bat` | 打包成獨立 exe 用（選用） |
| `.gitignore` | 排除執行時設定、記錄與建置產物 |
| `docs/TESTING.md` | 完整測試流程指引（常駐文件） |
| `docs/Eval-20260830-帳號切換.md` | 面板一鍵切換使用中帳號的可行性評估 |
