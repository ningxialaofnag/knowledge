# W-67 / S-578：归档自升级跳过悬空符号链接

- 时间：2026-12-26 06:40–06:43（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `53c82686`；版本 2.0.1（未升版本）。
- 依据：S-578（中，未修；2026-12-26 生产 2.0.0→2.0.1 走官方「系统更新」实拍失败）；用户指示「继续按当前任务和既定计划往下做，不要停、不要等用户确认」。W-66 已闭环，本项 W-67。开工卡见 [OPENING-CARD.md](OPENING-CARD.md)。
- 只改 `deploy/self_update.py`（`_program_files`）与 `tests/test_archive_update.py`（+1 回归）；不改更新协议、不改 `_extract_archive` 的防穿越规则、不改 data/runtime、不跑真实升级、不发布/不推送/不动 NAS/不动生产。

## 1. 现象与根因（基线 HEAD `53c82686`）

2.0.0→2.0.1 的官方归档升级：下载 85.1MB 归档、`pycheck` 299 文件 OK、`import app` OK 之后，在替换程序文件阶段抛：

```
[Errno 2] No such file or directory: '/Users/kevin/Library/Application Support/知识中枢/docs/shots'
```

`rollback_ok=true`（未改程序文件，生产仍 2.0.0）。根因：安装目录里有悬空符号链接 `docs/shots -> ../shots`（安装 payload 不含 `shots/`）。`deploy/self_update.py::_program_files()` 顶层会跳过符号链接（`if os.path.islink(p): continue`），但目录内 `os.walk` 的 `fns` 只过滤了 `__pycache__` 与 `.pyc`，把悬空链接当普通文件列入备份清单；`_backup_program()` 对其 `shutil.copy2(src, dst)` 即抛 FileNotFoundError。`_extract_archive()` 本来就会跳过归档里的符号链接，只有备份/清单口径不一致。

## 2. 修法（+9/−2 行）

`deploy/self_update.py::_program_files()` 目录内循环：

- `dns` 剪枝条件加 `and not os.path.islink(os.path.join(dp, d))`（不进入符号链接目录，与顶层 `os.path.islink(p)` 跳过一致）；
- `fns` 循环改为：`if fn.endswith('.pyc') or os.path.islink(full) or not os.path.isfile(full): continue`（悬空/有效符号链接、非普通文件都不进清单）；
- 其余（`_backup_program` / `_copy_program` / `_restore_program` / `_extract_archive` / 更新流程 / 数据目录保护）**未改**。

效果：悬空链接保持原位、不跟随、不复制；真实 IO 错误仍会让升级失败并回滚。

## 3. 先红后绿与证据

- [red-before.txt](red-before.txt)：在基线代码上跑新增回归 `test_archive_upgrade_ignores_dangling_symlink_in_program_tree` → **FAILED (failures=1)**，rc=1；worker 日志：预检通过后 `升级失败：[Errno 2] .../base/docs/shots`（与生产 S-578 同形）。
- [green-symlink.txt](green-symlink.txt)：修后同一回归 → `Ran 1 test ... OK`，rc=0。
- [full-update-tests.txt](full-update-tests.txt)：`tests/test_archive_update.py` → **7 tests OK**（原 6 + 新增 1）；`tests/test_self_update.py` → **3 tests OK**；两者 rc=0。
- [update-engine-tests.txt](update-engine-tests.txt)：`tests/test_update_engine.py` → **9 tests OK**，rc=0。
- `python3 -m py_compile deploy/self_update.py tests/test_archive_update.py` → OK；`git diff --check` → rc=0。
- 回归实际覆盖（临时目录假安装 + 本地假版本服务 + 本地 zip 归档；**未跑真实 `/api/update/apply`**）：基线目录建 `docs/shots -> ../shots` → worker 返回 0、`config.py` 变为 0.0.82、`.kb-release.json` 写入正确 commit、`docs/shots` 仍是悬空链接本身（`os.readlink` = `../shots`）、data/runtime 哨兵原样；另外原 6+3+9 个用例（含坏归档预检失败、启动失败回滚、prefetched tag 兜底等）全部保持通过。

## 4. 边界与遗留

- 未升版本（仍 2.0.1）、未打包/推送/发布；修复只在本地工作区并随本条提交进入 `sync-055`。生产 2.0.1 仍是发布时的代码（带 S-578），需要随下个修订版发布/升级后才生效；本轮未启停生产服务、未改生产配置/数据/版本、未访问 NAS。
- 未改 S-580（旧站 `model_manager.PRESETS` 旧清单，W-66 登记，未修）；未动 S-566 B / S-573 / S-561 等待用户决定项。
