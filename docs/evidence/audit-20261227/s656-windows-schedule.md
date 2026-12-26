# S-656 · Windows 无上传信号的夜间自动编译（2.0.48 代码层）

日期：2026-12-27 01:35–01:37（Asia/Shanghai）。基线：2.0.47 / `14b8b48cb`。

## 现象与根因

- 2.0.47 的 S-653 让 Windows 上传触发的 `.compile_kick` 可以由 Python worker 消费；
  但 `app.py::_compile_kick_loop()` 只在 marker 存在时调用 `windows_compile_kick_once()`。
- Windows 没有 `night_run.sh`/cron；如果已有积压、夜间没有新上传，信号不会产生，
  自动编译不会启动。

## 修法

- 新增 `upload_handler.windows_compile_tick()`：app 的编译信号线程在 Windows 每轮调用；
  已有 `.compile_kick` 时仍消费；无信号时仅在 `_windows_compile_mode() == 'night'`
  且 `night_state.json` 不存在或其 `backlog > 0` 时写 `night-schedule` 信号并运行
  `windows_compile_kick_once()`。
- 夜间开关关闭、白天窗口、`backlog=0` 均不自动创建信号；上传信号优先；worker、
  批次大小、状态未前进保留信号等沿用 S-653。
- POSIX 分支保持原逻辑（仅 marker 存在且 night_run 未运行时拉 bash）。

## 测试

- `kb-next/tests/product/test_windows_night_schedule_s656.py` 4 条：
  1. 夜间无 marker、无 night_state：自动创建信号并运行 `sys.executable night_worker.py 25 60`，完成清信号；
  2. `backlog=0` 不启动；白天返回 False；
  3. 关闭开关且无上传信号时不自启；
  4. 已有 `.compile_kick` 时优先消费（`windows_compile_kick_once`）。
- 旧代码临时 worktree `/private/tmp/kb-s656-before`（HEAD `14b8b48cb`）执行：**4 failed**
  （`s656-before.log`）。
- 修后 4 passed；连同 S-646/S-647/S-649–S-654 相邻 Windows 回归 21 passed。
- 全量 `kb-next/scripts/check.sh` 等价命令：**1525 passed, 21 warnings** +
  **180 passed, 7 warnings**；66.3s+2.1s / 0.81GB / rc=0（`full-check-s656.log`）。
- `py_compile` app.py/upload_handler.py 通过。

## 边界

- 仍为代码层与模拟验证；没有 Windows 机器/安装包/壳/安装器，不宣称 Windows 可用。
- 无上传时用 `night_state.json` 判断积压；Windows `self_update._restart_cmd()` 重启入口、
  Box Windows 路径及真机验收仍未做（A-10）。
