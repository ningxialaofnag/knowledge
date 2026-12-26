@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0.."
if not exist "runtime\venv\Scripts\python.exe" (
  echo 没有找到已安装的运行环境。
  pause
  exit /b 1
)
"runtime\venv\Scripts\python.exe" windows\kbctl.py stop
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%
