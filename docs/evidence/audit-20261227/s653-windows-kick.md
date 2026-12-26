# S-653 · Windows 上传后的自动编译（2.0.47 代码层）

日期：2026-12-27 01:19–01:22（Asia/Shanghai）。基线：2.0.46 / `9b8c4253a`。

## 现象与根因

- `upload_handler.kick_compile()` 写 `.compile_kick` 后固定
  `subprocess.Popen(['/bin/bash', night_run.sh])`；Windows 没有 `/bin/bash`，
  `FileNotFoundError` 被 `except` 吞掉，编译永远不启动。
- 新版桌面壳上传只写 `.compile_kick`；`app.py::_compile_kick_loop()` 原来只在
  `os.name != 'nt'` 且 `KB_COMPILE_KICK_WATCH=1` 时启用，Windows 两者都不满足。

## 修法

- Windows：`kick_compile()` 写完信号即返回，不再尝试 bash。
- `app.py` 的编译信号线程在 Windows 自动启用；看到 `.compile_kick` 时调用
  `upload_handler.windows_compile_kick_once()`，用 `sys.executable` 直接运行
  `night_worker.py <doc_batch> <60>`，不经过 shell。
- 调度口径与既有实现对齐：`enable_night=true` 时只在设置窗口内跑；关闭时按上传信号
  补一小批（`RAG_COMPILE_MODE=day`、`RAG_DISABLE_OCR=1`、`KB_DAY_BATCH`/`KB_DAY_MINUTES`）。
- worker 成功且 `night_state.json` 的 `backlog` 为 0 才清信号；若状态文件未前进
  （另一个 worker 持锁）保留信号，下一轮再试，避免空转。POSIX 仍走原 `night_run.sh`。

## 测试

- `kb-next/tests/product/test_windows_compile_kick_s653.py` 5 条：
  1. Windows `kick_compile()` 只写信号、不调用 Popen/bash；
  2. `enable_night` / 时间窗口 → night / kick / wait；
  3. 模拟 Windows 时命令为 `sys.executable + night_worker.py + 25 + 60`，无 bash，完成清信号；
  4. 窗口外保留信号；关闭开关走 kick，批 12 / 6 分钟并带 day 环境；
  5. app 源码在 Windows 自动启用线程并调用 Python helper，POSIX bash 路径保留。
- 旧代码临时 worktree `git worktree add --detach /private/tmp/kb-s653-before HEAD`，
  拷贝新测试后执行：**5 failed**（`s653-before.log`）。
- 修后目标 5 passed；连同 S-646/S-647/S-649–S-654 相邻 Windows 回归共 17 passed。
- 全量 `kb-next/scripts/check.sh` 等价命令：**1521 passed, 21 warnings** +
  **180 passed, 7 warnings**；64s / 0.81GB / rc=0（`full-check-s653.log`）。

## 边界

- 仅代码层与模拟；没有 Windows 机器、没有 Windows 安装包/壳/安装器，不宣称 Windows 可用。
- 没有上传信号时（纯夜间窗口）Windows 尚无调度器；`self_update._restart_cmd()` 的
  Windows 重启入口与 Box Windows 路径仍未验收，继续归 A-10。
