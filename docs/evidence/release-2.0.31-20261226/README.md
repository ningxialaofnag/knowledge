# 2.0.31：知识存储根目录整体迁移（S-625 / A-19）

日期：2026-12-26。本版在「设置 → 资料目录 → 知识存储根目录」加入整体迁移入口：把整个知识根搬到新的空文件夹/移动硬盘，旧根保留不删。发布与本机升级结果见文末（发布后回填）。

## 功能

- **预检**：选目标后显示当前根文件数/总字节/将改写的配置文件数、目标磁盘剩余空间、是否足够；目标不是空文件夹、在当前根/程序目录内、不是目录、上一级目录不存在（移动盘没挂上）都直接拒绝，**不创建**缺失的挂载点。
- **迁移顺序**：用户确认后拉起独立后台进程（不是常驻服务）。先 `mac/kbctl quiesce` 停掉旧站、API、新智能体、网关以及 `kbctl ingest` 拉起的后台提取；再完整复制所有普通文件；逐文件 SHA-256 校验并检查源目录在复制期间没有变化；只改已知配置/状态文件里的旧根路径；原子写应用指针；`kbctl start` 重启；最后通过新进程 `/api/storage/status` 确认新根真的在用。
- **根内完整性**：复制原件库、整理库、外部采集、对话记录、系统数据（索引/配置/数据库/更新备份）、收件箱、导出、日志；不复制根标记（在新根重建）、`日志/kb.sock` 和进程 `.pid` 文件；符号链接保留，指向旧根的绝对链接改到新根。旧根一个文件不删。
- **路径改写范围**：`知识库位置.txt`、`系统数据/*.json`、`系统数据/config/*.json|txt`、`系统数据/wps_sync/*.json`、`系统数据/product/config.yaml|yml|json`、`系统数据/update/job.json`。只替换路径边界上的旧根前缀；不碰知识正文、整理副本、索引二进制、历史迁移清单。
- **失败恢复**：复制/校验失败不改指针，并尝试恢复旧根服务；指针切换后新根首次启动失败时，先停掉半启动的新服务、切回旧根指针、恢复旧根服务，状态标 `rolled_back`；迁移进程消失时状态标 `interrupted`，旧根仍可用。
- **防并发/防误启动**：`mac/kbctl` 在迁移任务进程存活时拒绝外部 `start/restart/ingest`；迁移进程自己放行后立刻 `unset` 环境变量，不让服务子进程继承；进程退出后闸门自动失效。
- **界面**：卡片新增按钮、弹窗/浏览/检查、确认框、进度与失败提示；服务停止期间页面显示等待并自动重连，完成后刷新根路径。当前只在 macOS 桌面版提供（需要 `mac/kbctl`）。

## 工程验证

| 项目 | 结果 | 证据 |
|---|---|---|
| 整体迁移核心 | `tests/test_storage_relocate.py` **37/0**：空目标/当前根内/缺挂载父目录拒绝；完整复制、旧根与正文/历史清单不动、配置 JSON/YAML/清单路径改写、符号链接、pid/套接字跳过、旧指针不一致拒绝；任务成功、新根启动失败回退、复制失败保留旧根三种路径 | `tests-test_storage_relocate.log` |
| 隔离端到端 | `tests/test_storage_relocate_e2e.py` **11/0**：真实 HTTP 路由 → 独立进程 → 停最小服务/复制/切指针/重启 → 同一路径重连；最终 `/api/storage/status` 报新根、配置已改写、旧根完整，旧/新进程 PID 不同 | `tests-test_storage_relocate_e2e.log` |
| kbctl 闸门与停写 | `tests/test_storage_relocate_kbctl.py` **3/0**：迁移中外部 `start` 返回 3；放行命令不被挡；`quiesce` 停掉后台提取并清理 pid | `tests-test_storage_relocate_kbctl.log` |
| 既有存储回归 | `test_storage_root.py` **39/0**、`test_storage_migrate.py` **26/0** | `tests-test_storage_root.log`、`tests-test_storage_migrate.log` |
| 邻近旧站回归 | `test_workdir.py` 43/0、`test_dirsync.py` 29/0、`test_organizer.py` 28/0（运行记录未单独入本目录） | 命令输出 |
| 全量门禁 | `kb-next/scripts/check.sh`：**1479 passed + 180 passed**（65.10s + 2.20s） | `full-check.log` |
| 界面巡检 | 隔离实例（当前代码、临时知识根、真实 `app.py`，仅空库）`tools/ui/audit.py --quick --pages settings`：6 档 **FAIL:0**，31s、峰值 0.57 GB、CPU 70% | `ui-audit-settings.log` |
| 生产只读预检 | 真实根 `/Users/kevin/知识中枢资料`：**24554 个文件 / 1,406,933,283 B**，将改写 6 个配置/状态文件，目标可用空间充足；不创建目标、不写任何文件 | `preview-real-root.json` |

说明：界面巡检只跑了受本次改动影响的 settings 页（空库隔离实例），未把空库下 `settings_check.py` 的等待超时（空库没有 `.kb-stat` 统计卡）当成失败或通过结论；全产品 7 页快速巡检不在本轮已完成证据内。界面实际按钮点击未用真实鼠标自动化，交互逻辑由模板 `node --check`、HTTP 端到端和上述巡检覆盖。

## 边界/未做

- 没有在真实 1.4GB 知识根上执行搬移（避免打断生产、也避免大复制）；只在真实根上做了只读预检，完整搬移流程由临时根 + 最小服务端到端验证。
- `kb-next` / NAS / Hnas 不提供该入口，未改动 NAS；Windows 无安装包。
- 旧根不自动清理；`settings` 空库下 `settings_check.py` 等待统计卡超时不是本功能缺陷。
- 迁移期间用户若强行关闭整个桌面壳，服务不保证自动恢复；页面与说明已写明保持软件打开、不要拔盘。

## 发布与本机升级（发布后回填）

（待回填：tag/commit、双站 release、FPK/DMG 大小与 SHA-256、本机自升级操作号、生产 `/api/about` 与更新状态、生产只读核对。）
