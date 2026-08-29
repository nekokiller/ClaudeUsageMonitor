# Claude Usage Monitor 測試指南

> 最後更新：2026-08-29  
> 適用平台：Windows 10/11、PowerShell、Python 3.9+

## 1. 測試目的

本文件說明如何驗證 Claude Usage Monitor 的安裝、設定、帳號用量查詢、視窗操作、錯誤處理、批次啟動及 PyInstaller 打包功能。

測試方式分成自動化與手動兩層：

1. 離線煙霧測試（自動化，不需網路與憑證，見第 3.1 節）
2. Python 環境與套件檢查
3. 真實 Claude Code 帳號整合測試
4. 桌面介面手動測試
5. 錯誤情境測試
6. BAT 啟動測試
7. EXE 打包與可攜性測試
8. Git 工作目錄潔淨度檢查

離線煙霧測試涵蓋設定檔讀寫、時間格式化、以及 `update_account()` 的所有分支（成功、401 換發、429 限流、HTTP 錯誤、網路例外），可以在改完程式後立刻跑。但由於用量查詢使用未公開文件化的端點，煙霧測試無法確認真實回應的欄位與單位是否仍然正確，仍需要使用有效的 Claude Code 登入憑證進行整合測試。

## 2. 測試前安全注意事項

Claude Code 的 `.credentials.json` 包含 OAuth 憑證，測試期間請遵守以下原則：

- 只使用 `Test-Path` 確認憑證檔是否存在。
- 不要使用 `Get-Content` 顯示 `.credentials.json`。
- 不要將 `.credentials.json` 複製到 repository。
- 不要將憑證或未經遮蔽的除錯記錄貼到 issue、聊天室或公開網站。
- 不要直接修改真實的 `.credentials.json` 來模擬憑證失效。

程式在更新 OAuth 權杖時只會記錄 HTTP 狀態碼，不會把回應本文寫入 `widget_debug.log`，
所以 log 不含權杖。用量查詢失敗時仍會記下回應本文前 300 字（錯誤訊息），分享前建議先看過。

## 3. 建立測試環境

開啟 PowerShell，切換至 repository 根目錄：

```powershell
cd C:\GIT\ClaudeUsageMonitor
```

建立虛擬環境：

```powershell
py -3 -m venv .venv
```

安裝相依套件：

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
```

確認 `requests` 與 Tkinter 可以載入：

```powershell
.\.venv\Scripts\python.exe -c "import requests, tkinter; print('環境檢查通過')"
```

預期輸出：

```text
環境檢查通過
```

如果出現找不到 Tkinter 的錯誤，請確認使用的是 Python 官方 Windows 安裝程式，並安裝包含 Tcl/Tk 的完整版本。

### 3.1 離線煙霧測試

`tests\test_widget_offline.py` 是一組不碰網路、不讀真實 `.credentials.json`、
也不開任何視窗的自動化測試。所有 HTTP 呼叫都被替身攔截，只要有真實請求送出，
測試就會直接失敗。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

預期結果：

```text
Ran 34 tests in 0.3s

OK
```

這組測試只用標準函式庫，連 `requests` 與 `pytest` 都不需要（找不到 `requests`
時會自動改用內建替身），所以也可以直接用系統 Python 執行：

```powershell
py -3 -m unittest discover -s tests -v
```

**任何時候修改 `src\widget.py` 之後，都應該先跑過這組測試再進行後面的手動測試。**
測試使用暫存目錄存放設定與記錄，不會污染 repository 根目錄的 `config.json`
或 `widget_debug.log`。

## 4. 確認 Claude Code 登入狀態

確認 `config.json` 裡每個帳號的憑證檔都存在：

```powershell
".claude-account1", ".claude-account2", ".claude-account3" | ForEach-Object {
    "{0}: {1}" -f $_, (Test-Path "$env:USERPROFILE\$_\.credentials.json")
}
```

每一行的預期結果均為 `True`。清單請依你實際設定的帳號調整。

哪個帳號尚未登入，就用該帳號的資料夾登入一次：

```powershell
$env:CLAUDE_CONFIG_DIR = "$env:USERPROFILE\.claude-account1"
claude
```

進入 Claude Code 後執行：

```text
/login
```

其餘帳號重複同樣步驟，只要把 `CLAUDE_CONFIG_DIR` 換成對應的資料夾即可。

## 5. 建立測試設定

如果根目錄尚無 `config.json`，從範例建立：

```powershell
if (-not (Test-Path .\config.json)) {
    Copy-Item .\config.example.json .\config.json
}
```

編輯設定：

```powershell
notepad .\config.json
```

確認帳號路徑與實際登入位置一致：

```json
{
  "accounts": [
    {
      "label": "",
      "config_dir": "%USERPROFILE%\\.claude-account1"
    },
    {
      "label": "",
      "config_dir": "%USERPROFILE%\\.claude-account2"
    },
    {
      "label": "",
      "config_dir": "%USERPROFILE%\\.claude-account3"
    }
  ],
  "refresh_interval_seconds": 180,
  "window": {
    "x": null,
    "y": null
  }
}
```

測試期間可以將 `refresh_interval_seconds` 設定為 `60`，以縮短等待時間。不要設定低於 60 秒，以免增加觸發限流的風險；程式也會將實際更新間隔限制在至少 60 秒。

## 6. 原始碼啟動測試

第一次測試建議直接使用虛擬環境中的 Python，而不是雙擊 BAT。這樣若啟動失敗，可以在 PowerShell 中看到錯誤訊息。

```powershell
.\.venv\Scripts\python.exe .\src\widget.py
```

### 預期結果

- 螢幕右上角出現深色小工具。
- 顯示設定檔中每個帳號的名稱。`label` 留空時應顯示該帳號的 email 與方案別
  （例如 `someone@example.com · pro`）；填了 `label` 則顯示填入的字串。
- 查詢完成後顯示 5 小時及 7 天用量百分比。
- 顯示對應的重置倒數時間。
- 用量長條圖與百分比一致。
- 沒有額外的錯誤對話框。

首次查詢需要等待網路請求完成，因此畫面可能短暫顯示 `--%` 或載入狀態。

## 7. 功能測試案例

### TC-01：多帳號用量查詢

**操作步驟：**

1. 使用有效的 Claude Code 憑證啟動程式（`config.json` 裡列幾個帳號就準備幾組）。
2. 等待首次查詢完成。
3. 查看每個帳號的顯示內容。
4. 如可行，與 Claude 官方介面中的用量數值交叉確認。

**通過條件：**

- 面板的列數等於 `config.json` 中的帳號數。
- 每個帳號都顯示資料。
- 每個帳號的名稱不同，且能對應到正確的 email。
- 5 小時與 7 天百分比不是 `--%`。
- 百分比介於 0 至 100 之間。
- 重置倒數格式合理。
- 帳號之間不會互相覆蓋資料。

### TC-02：立即重新整理

**操作步驟：**

1. 在小工具上按滑鼠右鍵。
2. 選擇「立即重新整理」。
3. 等待查詢完成。

**通過條件：**

- 程式不會停止回應或關閉。
- 重新整理後仍能顯示所有帳號的資料。
- 不會產生重複視窗。

請勿快速連續點擊，以免同時產生多個請求或觸發限流。

### TC-03：視窗拖曳

**操作步驟：**

1. 按住小工具並拖曳至另一個位置。
2. 放開滑鼠。

**通過條件：**

- 視窗可順暢移動。
- 拖曳期間不會異常閃爍或關閉。
- 放開後 `config.json` 中的 `window.x` 與 `window.y` 已更新。

可以用以下命令檢查設定：

```powershell
Get-Content .\config.json
```

### TC-04：視窗位置保存

**操作步驟：**

1. 將視窗拖曳到容易辨識的位置。
2. 使用右鍵選單結束程式。
3. 再次啟動程式。

**通過條件：**

- 程式重新啟動後出現在上一次的位置。
- 視窗沒有出現在螢幕可視範圍之外。

### TC-05：正常結束

**操作步驟：**

1. 在小工具上按滑鼠右鍵。
2. 選擇「結束程式」。

**通過條件：**

- 視窗正常關閉。
- 沒有錯誤對話框。
- 視窗位置已寫入 `config.json`。
- 程式關閉後沒有持續進行網路請求。

### TC-06：自動更新

**操作步驟：**

1. 將 `refresh_interval_seconds` 設定為 `60`。
2. 啟動程式。
3. 保持程式執行至少 2 至 3 分鐘。
4. 監看 `widget_debug.log` 的時間戳記或畫面更新情況。

**通過條件：**

- 程式約每 60 秒重新查詢。
- 長時間執行時介面仍能操作。
- 不會因背景執行緒而使 UI 停止回應。

## 8. 錯誤情境測試

### TC-07：憑證路徑不存在

不要修改真實憑證檔，只需暫時修改其中一個帳號的 `config_dir`：

```json
{
  "label": "錯誤路徑測試",
  "config_dir": "C:\\nonexistent-claude-config"
}
```

重新啟動程式。

**預期結果：**

```text
找不到憑證檔，請先用這個帳號登入 Claude Code
```

另一個路徑正確的帳號仍應正常顯示。測試完成後恢復原始設定。

### TC-08：網路中斷

**操作步驟：**

1. 啟動程式並確認原本可以正常查詢。
2. 暫時中斷網路連線。
3. 選擇「立即重新整理」。

**預期結果：**

```text
網路連線失敗
```

恢復網路後再次重新整理或重新啟動程式，應能恢復正常查詢。

### TC-09：登入權杖失效

不建議修改真實 `.credentials.json` 來強制製造此情境。如果在正常使用中遇到失效憑證，預期顯示：

```text
登入權杖已失效，請重新登入這個帳號
```

重新執行對應帳號的 Claude Code `/login` 後，再次啟動或重新整理小工具。

### TC-10：HTTP 查詢失敗

若遠端端點回傳非 200、401、403 或 429 的狀態碼，畫面預期顯示：

```text
查詢失敗 (HTTP 狀態碼)
```

同時應在 `widget_debug.log` 中留下簡要錯誤資訊。

### TC-11：限流

請勿刻意使用高頻請求製造 HTTP 429。若正常測試期間遇到限流，畫面預期顯示：

```text
被限流，稍後自動重試
```

退避時間（首次 5 分鐘，之後倍增，上限 30 分鐘）到期後，該帳號會在下一次
更新時自動重試；其他帳號不受影響，仍照原本的間隔更新。這段恢復邏輯已由
離線煙霧測試的 `TestRateLimitRecovery` 涵蓋。

## 9. 除錯記錄檢查

查看最近 50 行：

```powershell
Get-Content .\widget_debug.log -Tail 50
```

持續監看：

```powershell
Get-Content .\widget_debug.log -Wait
```

測試時應確認：

- 啟動事件有被記錄。
- 查詢失敗時有足夠資訊判斷 HTTP 狀態或例外類型。
- 程式不會因 log 無法寫入而停止運作。

OAuth 更新現在只記錄 HTTP 狀態碼（`refresh status=200`），不再寫入回應本文，
因此 log 不會含有權杖。不過用量查詢失敗時仍會記錄回應本文的前 300 字，分享前
還是建議快速看過一遍。

## 10. `run_widget.bat` 啟動測試

先在已啟用虛擬環境的 PowerShell 中執行：

```powershell
.\.venv\Scripts\Activate.ps1
.\run_widget.bat
```

### 通過條件

- 小工具正常出現。
- 使用 `pythonw.exe` 時沒有持續顯示命令列視窗。
- 找不到 `pythonw.exe` 時能退回使用 `python.exe`。
- 程式能載入 `src\widget.py`。

### Python 選擇順序

`run_widget.bat` 依下列順序挑選直譯器，找到第一個就用：

1. `.venv\Scripts\pythonw.exe`
2. `.venv\Scripts\python.exe`
3. `PATH` 上的 `pythonw`
4. `PATH` 上的 `python`

四個都找不到時會印出安裝指引並停住，而不是靜靜地什麼都沒發生。

### 注意事項

因為 `.venv` 優先，**從檔案總管直接雙擊 BAT 也會用到虛擬環境**，不需要先
在 PowerShell 裡 activate。兩種啟動方式都應測試：

1. 從檔案總管直接雙擊 BAT（預期使用 `.venv`）。
2. 把 `.venv` 暫時改名，再雙擊一次（預期退回系統 Python；若系統 Python
   沒裝 `requests`，widget 會在啟動時就結束，這代表退回邏輯有生效）。

驗證實際用到哪一支直譯器，可在程式執行時查詢：

```powershell
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Select-Object ProcessId, CommandLine
```

## 11. PyInstaller EXE 測試

先啟用虛擬環境：

```powershell
.\.venv\Scripts\Activate.ps1
```

執行建置腳本：

```powershell
.\scripts\build_exe.bat
```

完成後應產生：

```text
dist\ClaudeUsageWidget.exe
```

啟動 EXE：

```powershell
.\dist\ClaudeUsageWidget.exe
```

首次啟動後，應在 `dist` 目錄內建立：

```text
dist\config.json
dist\widget_debug.log
```

編輯 `dist\config.json` 後重新執行 EXE。

### 通過條件

- EXE 可正常啟動。
- 不需要從 repository 根目錄執行。
- 設定與 log 均建立在 EXE 同一目錄。
- 所有帳號都能正常查詢。
- 視窗位置能保存。
- 複製 `dist` 內容到沒有安裝 Python 的 Windows 測試機後仍可執行。

未簽章的 EXE 可能觸發 Windows Defender 或 SmartScreen 警告，這不一定代表建置失敗。

## 12. Git 潔淨度測試

完成所有測試後執行：

```powershell
git status --short
```

以下執行時或建置產物不應出現在 Git 狀態中：

- `.venv/`
- `config.json`
- `widget_debug.log`
- `build/`
- `dist/`
- `*.spec`
- `__pycache__/`

如果測試前工作目錄是乾淨的，測試後也應維持乾淨。

## 13. 驗收標準

以下條件全部成立時，可視為本次測試通過：

- 離線煙霧測試全數通過。
- Python 環境與相依套件載入成功。
- 設定檔中每個帳號的 Claude Code 憑證均可被找到。
- 每個帳號都能取得 5 小時與 7 天用量。
- 百分比、長條圖及重置倒數顯示合理。
- 手動重新整理可正常運作。
- 視窗可拖曳，且位置能跨啟動保存。
- 錯誤路徑及網路中斷時顯示明確訊息。
- `run_widget.bat` 能在預期 Python 環境中啟動程式。
- PyInstaller EXE 能正常執行並使用 EXE 同目錄設定。
- 測試與建置產物均未污染 Git 工作目錄。

## 14. 已知限制與風險

> 已修正：限流後無法自動恢復（改用 `retry_after_ts` 判斷是否跳過，退避到期即重試）、
> 除錯記錄寫入 OAuth 回應本文（改為只記錄狀態碼）、`run_widget.bat` 不會優先使用
> `.venv`（改為依序尋找 `.venv` 與系統 Python）、面板寬度被鎖死導致倒數文字被切掉
> （改為依內容自動撐開並夾在螢幕內）、同名 label 互相覆蓋（UI 元件改用列索引對應）。
> 除了版面之外都有對應的離線煙霧測試。

> 已驗證：`utilization` 的單位確實是 0~100 的百分比（2026-08-29 以雙帳號實測，
> 面板數值與官方用量頁面一致），程式直接當百分比使用是正確的。這件事離線測試
> 無法涵蓋，端點格式若變動仍須靠 TC-01 的交叉比對才會發現。

### 14.1 遠端端點未公開文件化

用量端點與回應欄位可能在未通知的情況下改變。即使本地程式沒有修改，也可能因遠端介面變更而測試失敗。

## 15. 測試紀錄範本

可使用以下格式保存每次測試結果：

```text
測試日期：YYYY-MM-DD
測試人員：
作業系統：
Python 版本：
Claude Code 版本：
Commit：

[ ] 離線煙霧測試
[ ] 環境檢查
[ ] 各帳號憑證檢查
[ ] 多帳號用量查詢
[ ] 手動重新整理
[ ] 自動更新
[ ] 視窗拖曳
[ ] 視窗位置保存
[ ] 正常結束
[ ] 錯誤路徑處理
[ ] 網路錯誤處理
[ ] BAT 啟動
[ ] EXE 建置與執行
[ ] Git 潔淨度

結果：通過／失敗
備註：
```