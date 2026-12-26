@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0.."
set "PYCMD="
py -3.12 -c "import sys" >nul 2>nul && set "PYCMD=py -3.12"
if not defined PYCMD (
  python -c "import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)" >nul 2>nul && set "PYCMD=python"
)
if not defined PYCMD (
  echo 需要 64 位 Python 3.12。请从 https://www.python.org/downloads/windows/ 安装后重试。
  pause
  exit /b 1
)
%PYCMD% windows\setup.py %*
set "RC=%errorlevel%"
if not "%RC%"=="0" (
  echo.
  echo 安装失败，退出码 %RC%。请保留上面的错误信息。
  pause
)
exit /b %RC%
