# A-10：2.0.67 Windows 发布 ZIP 的干净解压/安装拒绝实测（无 AVX 环境）

2026-12-27 13:46–13:48 CST；Windows 11 ARM64 + x64 模拟层（Python 3.12.10 AMD64，无 AVX）。

- 输入是发布目录中的 `知识中枢-2.0.67-Windows-x64.zip`（54,181,133 B，SHA-256
  `321f4863d4dc73bfaa5f6a9763f772bb5198f770c53edd9326d5d775b73323bf`），复制到 VM
  本地后用 `Expand-Archive` 解压到 `C:\Users\kevin\kb67-fresh-test\src`；
  解压耗时 49.8s，`APP=...\知识中枢-2.0.67`，`SETUP_EXISTS=True`，
  `docs/evidence` 不存在（与 2.0.67 的 S-704 修复一致）。
- 在同一隔离用户目录，执行 `py -3.12 windows\setup.py --root ...\root --yes --no-start --no-autostart`。
  结果是**按设计的明确拒绝**：退出码 1，输出
  “安装失败：当前 Windows 环境的处理器（ARM64）不提供 AVX，PaddlePaddle/PaddleOCR 无法加载，
  扫描件 OCR 不可用。这常见于 Windows ARM64 上运行 x64 Python 的模拟层；请改用支持 AVX
  的 Windows x64，或暂不使用扫描件 OCR。”
  `ROOT_CREATED=False`、`RUNTIME_CREATED=False`（未留下假安装）。
- 这说明当前公开包在无 AVX 的 ARM64 模拟层上不会误装/半装；**没有**把这一环境写成“Windows
  已通过安装”。真正的 x86-64/Windows 10/AVX 干净安装仍未验收，A-10 不关闭。
- 原始输出：`a10-windows-fresh-install-refusal.txt`、`a10-windows-fresh-install-refusal-rc.txt`；
  驱动脚本 `scripts/a10_fresh_install.ps1`（测试临时目录已清理，未动原安装和知识根）。
