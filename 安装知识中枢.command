#!/bin/bash
# 双击这个文件 = 运行安装器。会打开「终端」窗口，全程有中文提示。
# 如果 macOS 提示「无法验证开发者」：右键点这个文件 → 打开 → 再点「打开」。
cd "$(dirname "$0")" || exit 1
./mac/install.sh
status=$?
echo
if [ $status -eq 0 ]; then
  echo "安装完成。可以双击「启动知识中枢.command」，或运行 ./mac/kbctl start"
else
  echo "安装没有成功（退出码 $status）。上面的红字就是原因，也可以运行 ./mac/install.sh --check 复查。"
fi
echo
echo "按回车关闭这个窗口…"
read -r _
