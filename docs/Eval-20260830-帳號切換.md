# 面板一鍵切換使用中帳號 —— 可行性評估

> 建立日期：2026-08-30  
> 狀態：**評估完成，尚未實作**（等使用者決定是否要做）  
> 適用平台：Windows（Linux 亦適用，macOS 不適用，理由見第 5 節）

## 1. 需求

目前要切換「`claude` 指令實際使用的訂閱帳號」，必須進 Claude Code 打 `/login`，
再到瀏覽器完成 OAuth 驗證。希望改成：在已經顯示三組帳號用量的面板上，
直接點一下就把使用中帳號換成其中一組。

## 2. 結論

**可行，而且不需要走瀏覽器 OAuth。**

`/login` 的最終產物就是兩個純文字檔，Windows 上沒有加密：

| 內容 | 預設帳號（未設 CLAUDE_CONFIG_DIR） | 分身資料夾 |
|---|---|---|
| OAuth 權杖 | `~/.claude/.credentials.json` | `~/.claude-accountN/.credentials.json` |
| 帳號身分（`oauthAccount`：accountUuid、emailAddress、組織） | `~/.claude.json`（在家目錄，**不在** `.claude` 裡） | `~/.claude-accountN/.claude.json` |

三個分身資料夾裡都已經有有效憑證（widget 每 3 分鐘就用它們換發權杖並查詢用量，
2026-08-30 實測三組皆 `status=ok`）。因此「切換帳號」等於兩個檔案動作：

1. 把 `~/.claude-accountN/.credentials.json` 的 `claudeAiOauth` 區塊寫進 `~/.claude/.credentials.json`
2. 把 `~/.claude-accountN/.claude.json` 的 `oauthAccount` 寫進 `~/.claude.json` 的同名 key

之後新開的 `claude` 就是那個帳號，全程不碰瀏覽器。

複製過去的 access token 就算已經過期也不影響 —— Claude Code 會用 refresh token
自動換新，這條路 `src/widget.py` 的 `refresh_access_token()` 每天都在跑，已經驗證過。

## 3. 風險與對策

### 3.1 refresh token 輪替造成互相踩踏（最需要設計的一點）

Anthropic 換發權杖時通常會輪替 refresh token。切換後同一組憑證會同時存在
`~/.claude/` 與 `~/.claude-accountN/` 兩份，誰先 refresh，另一份就可能作廢，
結果是面板顯示「請重新登入」。README 既有的「不要讓工具去讀預設 `.claude`」
警告，講的就是同一件事。

對策是明確指定「誰是那份憑證的主檔」，二擇一：

- 切換完成後，widget 對這個帳號改讀 `~/.claude/`。`config.json` 既有的
  `active_config_dir` 欄位剛好就是為這件事保留的。
- 或者每次 refresh 後，把新權杖回寫同步到對應的分身資料夾。

這是實作上真正要想清楚的部分，不是難題，但不能省略。

### 3.2 `~/.claude.json` 有 79 KB，塞滿專案歷史與設定

只能就地改 `oauthAccount` 這一個 key，**絕不能整檔覆蓋**；寫入要走
「暫存檔 → 原子改名 → 事先備份」。而且執行中的 Claude Code 也會寫這個檔，
切換動作最好在沒有 claude 在跑的時候做，至少要先備份
（家目錄已有 `.claude.json.backup`，但那是 Claude Code 自己的，不要依賴它）。

### 3.3 已經開著的 session 不會跟著換

權杖在啟動時就讀進記憶體。切換後既有的終端機／IDE 視窗仍是舊帳號，要重開才生效。
UI 上必須講清楚，否則會被誤認為切換失敗。

## 4. 尚未驗證的部分

唯一無法只靠讀檔確定的，是 Claude Code 有沒有在別處（例如 `~/.claude/cache`、
statsig 之類的目錄）另外快取帳號身分，導致改了上述兩個檔仍被蓋回去。

**建議的驗證實驗（約 10 分鐘）：**

1. 備份 `~/.claude.json` 與 `~/.claude/.credentials.json`
2. 手動把 account2 的 `claudeAiOauth` 與 `oauthAccount` 寫進預設位置
3. 開一個新的 cmd 視窗執行 `claude`，用 `/status` 確認顯示的帳號
4. 不論成敗都還原備份

成功的話，才值得往下動 UI。

## 5. 平台限制

這個做法依賴憑證以純文字存放。Windows 與 Linux 是 `.credentials.json`；
macOS 的憑證放在 Keychain，同一套程式搬過去不會動。

## 6. 工作量估計

| 項目 | 估計 |
|---|---|
| 切換邏輯（備份、原子寫入、憑證主檔同步） | 約 150 行 |
| UI（每列帳號一個切換鈕 + 確認提示 + 「請重開終端機」說明） | 約 50 行 |
| 離線測試（沿用 `tests/test_widget_offline.py` 的假檔案手法） | 約 80 行 |
| 合計 | 半天內可完成 |

## 7. 替代方案（風險更低但體驗不同）

不動預設資料夾，改成「在面板點帳號 → 開一個已設好 `CLAUDE_CONFIG_DIR` 的終端機」。
完全不需要搬憑證，沒有 3.1 的權杖競爭問題。代價是每個帳號有各自獨立的
history／projects／settings，而且既有終端機與 IDE 整合仍然使用預設帳號，
不算真的「切換使用中帳號」。
