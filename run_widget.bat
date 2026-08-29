@echo off
setlocal
cd /d "%~dp0"

rem 優先使用 repo 內的虛擬環境，找不到才退回系統 PATH 上的 Python。
rem 每一組都先試 pythonw.exe（不會留下黑色命令列視窗），沒有才用 python.exe。
set "VENV=%~dp0.venv\Scripts"

if exist "%VENV%\pythonw.exe" (
    start "" "%VENV%\pythonw.exe" "%~dp0src\widget.py"
    goto :eof
)
if exist "%VENV%\python.exe" (
    start "" "%VENV%\python.exe" "%~dp0src\widget.py"
    goto :eof
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0src\widget.py"
    goto :eof
)
where python >nul 2>nul
if %errorlevel%==0 (
    start "" python "%~dp0src\widget.py"
    goto :eof
)

rem 這段訊息會顯示在主控台，先切到 UTF-8 才不會變成亂碼
chcp 65001 >nul
echo 找不到可用的 Python。
echo 請安裝 Python 3.9 以上版本（安裝時記得勾選 Add python.exe to PATH），
echo 或在專案根目錄建立虛擬環境後再試一次：
echo     py -3 -m venv .venv
echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
pause
