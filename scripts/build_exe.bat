@echo off
set "ROOT=%~dp0.."
cd /d "%ROOT%"
pip install pyinstaller requests
pyinstaller --onefile --noconsole --name ClaudeUsageWidget src\widget.py
echo.
echo 打包完成，執行檔在 dist\ClaudeUsageWidget.exe
echo 第一次啟動時會在 dist 資料夾內自動建立 config.json。
pause