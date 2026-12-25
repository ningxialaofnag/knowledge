# W-67 开工卡 / S-578：归档自升级跳过悬空符号链接

- 时间：2026-12-26 06:40（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `53c82686`；版本 2.0.1；工作区干净。
- 依据：用户 06:10 让本机 2.0.0 走官方「系统更新」升级到 2.0.1 时实际失败，登记 **S-578（中，未修）**；用户随后指示「继续按当前任务和既定计划往下做，不要停、不要等用户确认」。W-66（S-579）已闭环，本项续排 W-67。
- 本轮只修 `deploy/self_update.py` 的归档升级程序文件清单（及其回归测试）：不改更新引擎协议、不发布、不运行真实升级、不改生产文件/数据/服务/端口/版本。S-578 修复随下个修订版发布。

## 现象与根因（已核实）

- 生产 2.0.0 → 2.0.1 走 `POST /api/update/apply`：下载 85.1MB 归档、pycheck 299 文件 OK、import app OK，随后替换程序文件阶段抛
  `FileNotFoundError: [Errno 2] No such file or directory: '~/Library/Application Support/知识中枢/docs/shots'`；`rollback_ok=true`（未改程序文件）。
- 根因：程序目录有悬空符号链接 `docs/shots -> ../shots`（安装 payload 不含 `shots/`，链接指向不存在的目录）。
  `deploy/self_update.py::_program_files()` 顶层会跳过符号链接（第 511 行 `os.path.islink(p)`），
  但进目录后 `os.walk` 的 `fns` 里会把悬空链接当文件收进清单（第 514–520 行只过滤 `__pycache__` 与 `.pyc`）；
  `_backup_program()`（第 544–549 行）对清单 `copy2(src, dst)` 时读悬空链接即抛 FileNotFoundError。
  `_extract_archive()`（第 420 行起）已会跳过归档里的符号链接，唯独备份/清单没有同样跳过。

## 最小修法（待实施）

- `deploy/self_update.py::_program_files()`：目录内文件同样只收普通文件——`os.path.islink(full)` 或 `not os.path.isfile(full)` 的一律跳过；`dns` 里也不进符号链接目录（与顶层一致）。这样 `_backup_program()` / `_restore_program()` 都只处理普通文件；悬空链接、有效链接都保持原位、不跟随、不复制。
- 不改 `_backup_program()` 的异常口径（真实 IO 错误仍要让升级失败并回滚）；不放松 `_extract_archive()` 的防穿越；不改 data/runtime 的任何逻辑。

## 验收/回归（先红后绿）

- 在 `tests/test_archive_update.py` 增设方法：基线安装目录里建 `docs/shots -> ../shots`（悬空链接），跑一次完整 archive 升级（假版本服务 + 本地 zip 归档），断言：
  - 修复前：worker 失败（rollback，版本仍 0.0.81，错误含 docs/shots FileNotFoundError）→ 先红；
  - 修复后：worker 返回 0、`config.py` 变为 0.0.82、`.kb-release.json` 写入、`docs/shots` 仍是悬空符号链接本身、data/runtime 哨兵不变。
- 跑 `./venv/bin/python tests/test_archive_update.py`（全部 archive 用例）与 `./venv/bin/python tests/test_self_update.py`（git 模式回归）→ 全绿；`python -m py_compile deploy/self_update.py tests/test_archive_update.py`；`./scripts/secret_scan.sh`；`git diff --check`。
- 不启停生产、不跑真实 `/api/update/apply`；只跑测试临时目录中的假安装与假版本服务。
