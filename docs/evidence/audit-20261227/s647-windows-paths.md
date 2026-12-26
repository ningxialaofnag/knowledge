# S-647 · Windows 跨盘符路径收口（代码层，2026-12-27 01:10）

## 已修

Windows 上 C: 程序、D: 知识根会让 `os.path.relpath` 抛 `ValueError`。本轮逐项核对
生产代码里未捕获的 `relpath` / `commonpath` 调用，对可能跨盘符且仅用于展示/台账
兼容的 6 个文件补兜底（不改变路径边界拒绝语义）：

| 文件 | 位置 | 跨盘符行为 |
|---|---|---|
| `conv_sync.py` | `status()` 的 `state_file` | 回退绝对路径，状态接口不再 500 |
| `model_manager.py` | `_seed_deepseek()` 的 `apiKeyRef`、`list_providers()` 的 `configFile` | 回退绝对路径，模型设置页不再因展示路径崩溃 |
| `night_worker.py` | `prune_failed_set()` 的 compiled 比对 | 保留绝对路径，退出失败名单清理不因跨盘符中断 |
| `bulk_ingest.py` | `rel_of()` 的 docroots 外部路径兜底 | 保留绝对路径，不把入库流程打崩 |
| `fast_compile.py` | `apply_one()` 的图谱 source path 兜底 | 保留绝对路径，编译单篇不因跨盘符中断 |
| `wb_files_sync.py` | 详细模式打印 `INDEX` | 改走 `config.to_rel()`，跨盘符显示绝对路径 |

已确认 `config.to_rel()`、`doc_pipeline`、`insights`、`upload_handler._rel_to_base`、`app.py`、
`kb-next/src/kb_core/knowledge/docupload.py` 的同类调用已有 `ValueError` 兜底；目录边界判断
（`workdir._under`、`dirsync._under`、`storage_root._overlap`、`config_manager`、`organizer`）
原本已捕获 `ValueError` 并拒绝越界，不放宽。

## 先红后绿

新增 `kb-next/tests/product/test_windows_paths_s647.py`，用会让 `os.path.relpath` 抛
`ValueError` 的替身模拟 C:/D: 跨盘符：

```text
# 旧代码（HEAD 6e06b2e01，测试拷入临时 worktree）
4 failed in 0.15s
# 修后
....  [100%]
4 passed in 0.09s
```

旧日志 `s647-before.log`；全量门禁（含 S-646 2 条与本轮 4 条）：
`1516 passed, 21 warnings` + `180 passed, 7 warnings`，`kb-check-s647` 71s / 0.82GB / rc=0，
原始日志 `full-check-s647.log`。`git diff --check` 无输出；6 个改动文件 `py_compile` rc=0。

## 仍未关闭（仍归 A-10 / Windows 实机）

- Windows 安装包/桌面壳/服务注册与真机启动、升级仍未做；本轮不宣称 Windows 可用。
- `upload_handler.kick_compile()` 的 `/bin/bash` 自动编译触发（S-653）未改；
  Windows 需要 `sys.executable` + Python worker/应用内线程，属于 A-10 专项。
- `deploy/self_update.py::_restart_cmd()` 仍按 POSIX 的 `bash` 重启脚本组织，Windows
  updater 入口要随安装器一起设计；不能用一段猜测的 PowerShell 冒充已验收。
- QA 提到的 `native.py` `allowed_root + '/'` 检查用的是 Box 虚拟 POSIX 路径
  （`/workspace/...`），不是宿主机 Windows 路径；`selected_files.py` 已有
  `windows_export_script()` 分支（SDK 另有 `windows_workspace_operations` 测试）。
  这两处均未在 Windows 真机跑过，继续随 A-10 验证。
