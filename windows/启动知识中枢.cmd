@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0.."
if not exist "runtime\venv\Scripts\pythonw.exe" (
  echo 还没有安装，请先双击 windows\安装知识中枢.cmd。
  pause
  exit /b 1
)
start "" "runtime\venv\Scripts\pythonw.exe" "windows\kbshell.py" %*
endlocal
