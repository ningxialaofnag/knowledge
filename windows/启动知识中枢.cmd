@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0.."
if not exist "runtime\venv\Scripts\python.exe" (
  echo 还没有安装，请先双击 windows\安装知识中枢.cmd。
  pause
  exit /b 1
)
"runtime\venv\Scripts\python.exe" windows\kbctl.py start
if errorlevel 1 (
  echo 启动失败，请看上面的日志。
  pause
  exit /b 1
)
set "KB_PORT=%KB_HTTP_PORT%"
if "%KB_PORT%"=="" set "KB_PORT=8765"
start "" "http://127.0.0.1:%KB_PORT%/"
endlocal
