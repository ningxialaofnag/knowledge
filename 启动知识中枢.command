#!/bin/bash
# 双击这个文件 = 启动服务并打开浏览器。关窗口不影响服务（后台运行）。
cd "$(dirname "$0")" || exit 1
if ! ./mac/install.sh --check >/dev/null 2>&1; then
  echo "运行环境还不完整，先双击「安装知识中枢.command」装完再来。"
  echo
  ./mac/install.sh --check
  echo
  echo "按回车关闭…"; read -r _
  exit 1
fi
./mac/kbctl start
open "http://127.0.0.1:8765/"
echo
echo "服务已在后台运行。要停：./mac/kbctl stop"
echo "按回车关闭这个窗口…"
read -r _
