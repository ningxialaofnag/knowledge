@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "KB_UNINSTALL=%~dp0uninstall.py"
cd /d "%TEMP%"
if exist "%~dp0..\runtime\venv\Scripts\python.exe" (
  "%~dp0..\runtime\venv\Scripts\python.exe" "%KB_UNINSTALL%" %*
) else (
  py -3.12 "%KB_UNINSTALL%" %*
)
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%
