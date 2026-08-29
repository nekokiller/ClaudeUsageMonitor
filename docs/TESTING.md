# Claude Usage Monitor 測試指南

> 最後更新：2026-08-29  
> 適用平台：Windows 10/11、PowerShell、Python 3.9+

## 1. 測試目的

本文件說明如何驗證 Claude Usage Monitor 的安裝、設定、帳號用量查詢、視窗操作、錯誤處理、批次啟動及 PyInstaller 打包功能。

目前專案尚未建立自動化測試，因此主要採用以下測試方式：

1. Python 環境與套件檢查
2. 真實 Claude Code 帳號整合測試
3. 桌面介面手動測試
4. 錯誤情境測試
5. BAT 啟動測試
6. EXE 打包與可攜性測試
7. Git 工作目錄潔淨度檢查

由於用量查詢使用未公開文件化的端點，單純的單元測試無法完全確認功能，仍需要使用有效的 Claude Code 登入憑證進行整合測試。

## 2. 測試前安全注意事項

Claude Code 的 `.credentials.json` 包含 OAuth 憑證，測試期間請遵守以下原則：

- 只使用 `Test-Path` 確認憑證檔是否存在。
- 不要使用 `Get-Content` 顯示 `.credentials.json`。
- 不要將 `.credentials.json` 複製到 repository。
- 不要將憑證或未經遮蔽的除錯記錄貼到 issue、聊天室或公開網站。
- 不要直接修改真實的 `.credentials.json` 來模擬憑證失效。

目前程式在更新 OAuth 權杖時，可能將回應本文的前 300 個字元寫入 `widget_debug.log`。該內容可能包含權杖資訊，因此分享 log 前必須移除或遮蔽敏感內容。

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

## 4. 確認 Claude Code 登入狀態

確認預設帳號的憑證檔存在：

```powershell
Test-Path "$env:USERPROFILE\.claude\.credentials.json"
```

確認第二個帳號的憑證檔存在：

```powershell
Test-Path "$env:USERPROFILE\.claude-account2\.credentials.json"
```

兩個命令的預期結果均為：

```text
True
```

如果預設帳號尚未登入：

```powershell
Remove-Item Env:CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue
claude
```

進入 Claude Code 後執行：

```text
/login
```

如果第二個帳號尚未登入：

```powershell
$env:CLAUDE_CONFIG_DIR = "$env:USERPROFILE\.claude-account2"
claude
```

進入 Claude Code 後同樣執行 `/login`。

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
      "label": "帳號A",
      "config_dir": "%USERPROFILE%\\.claude"
    },
    {
      "label": "帳號B",
      "config_dir": "%USERPROFILE%\\.claude-account2"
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
- 顯示設定檔中的兩個帳號標籤。
- 查詢完成後顯示 5 小時及 7 天用量百分比。
- 顯示對應的重置倒數時間。
- 用量長條圖與百分比一致。
- 沒有額外的錯誤對話框。

首次查詢需要等待網路請求完成，因此畫面可能短暫顯示 `--%` 或載入狀態。

## 7. 功能測試案例

### TC-01：雙帳號用量查詢

**操作步驟：**

1. 使用有效的兩組 Claude Code 憑證啟動程式。
2. 等待首次查詢完成。
3. 查看兩個帳號的顯示內容。
4. 如可行，與 Claude 官方介面中的用量數值交叉確認。

**通過條件：**

- 兩個帳號都顯示資料。
- 5 小時與 7 天百分比不是 `--%`。
- 百分比介於 0 至 100 之間。
- 重置倒數格式合理。
- 兩個帳號不會互相覆蓋資料。

### TC-02：立即重新整理

**操作步驟：**

1. 在小工具上按滑鼠右鍵。
2. 選擇「立即重新整理」。
3. 等待查詢完成。

**通過條件：**

- 程式不會停止回應或關閉。
- 重新整理後仍能顯示兩個帳號資料。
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

但目前程式的限流狀態清除邏輯仍有已知問題，詳見「已知限制與風險」。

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

不要分享未經遮蔽的 `widget_debug.log`，因為 OAuth 更新回應可能包含敏感權杖資訊。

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

### 注意事項

目前 `run_widget.bat` 會從 `PATH` 尋找 Python。如果只在 `.venv` 中安裝 `requests`，但直接從檔案總管雙擊 BAT，可能會使用系統 Python，而不是 `.venv`。

因此應分別測試：

1. 從已啟用 `.venv` 的 PowerShell 執行 BAT。
2. 從檔案總管直接雙擊 BAT。

若只有第一種方式成功，代表 BAT 的 Python 選擇邏輯仍需改善。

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
- 兩個帳號都能正常查詢。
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

- Python 環境與相依套件載入成功。
- 兩組 Claude Code 憑證均可被找到。
- 兩個帳號都能取得 5 小時與 7 天用量。
- 百分比、長條圖及重置倒數顯示合理。
- 手動重新整理可正常運作。
- 視窗可拖曳，且位置能跨啟動保存。
- 錯誤路徑及網路中斷時顯示明確訊息。
- `run_widget.bat` 能在預期 Python 環境中啟動程式。
- PyInstaller EXE 能正常執行並使用 EXE 同目錄設定。
- 測試與建置產物均未污染 Git 工作目錄。

## 14. 已知限制與風險

### 14.1 限流後可能無法自動恢復

目前遇到 HTTP 429 後，程式會設定 `rate_limited` 與 `backoff_seconds`，但後續 `_fetch_all()` 會因以下條件直接跳過該帳號：

```python
if state.backoff_seconds and state.status == "rate_limited":
    continue
```

目前沒有清除狀態或重新發送請求的步驟，因此可能一直停留在限流狀態，而不是自動重試。正式使用前建議修正並補上對應測試。

### 14.2 除錯記錄可能包含敏感資訊

目前 OAuth 更新程式碼會記錄回應本文前 300 個字元。建議改成只記錄 HTTP 狀態碼，不記錄回應本文。

### 14.3 BAT 不會自動優先使用 `.venv`

直接雙擊 `run_widget.bat` 時，腳本會從系統 `PATH` 尋找 `pythonw.exe` 或 `python.exe`，可能不會使用 repository 內的 `.venv`。建議後續調整成：

1. 優先使用 `.venv\Scripts\pythonw.exe`。
2. 找不到虛擬環境時才使用系統 Python。

### 14.4 遠端端點未公開文件化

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

[ ] 環境檢查
[ ] 帳號 A 憑證檢查
[ ] 帳號 B 憑證檢查
[ ] 雙帳號用量查詢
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