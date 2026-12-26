@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0.."
if not exist "runtime\venv\Scripts\python.exe" (
  echo 还没有安装，请先运行 windows\安装知识中枢.cmd。
  pause
  exit /b 1
)
"runtime\venv\Scripts\python.exe" windows\autostart.py %*
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%
