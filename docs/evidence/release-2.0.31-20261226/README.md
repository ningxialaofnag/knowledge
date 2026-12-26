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
| 界面巡检（隔离仍通过） | 隔离实例（当前代码、临时知识根、真实 `app.py`，仅空库）`tools/ui/audit.py --quick --pages settings`：6 档 **FAIL:0**，31s、峰值 0.57 GB、CPU 70% | `ui-audit-settings.log` |
| 生产界面巡检（升级后） | 生产 2.0.31（8765）`tools/ui/audit.py --quick --pages settings`：6 档 **FAIL:0**，32s、峰值 0.48 GB、CPU 41% | `ui-audit-prod-settings.log` |
| 生产设置页回归（升级后） | `tools/ui/settings_check.py`：5 档、17 节逐一切换、**107 ok / 0 FAIL / SETTINGS: OK**，28s、峰值 0.54 GB、CPU 46%；控制台无报错 | `settings-check-prod.log` |
| 生产只读预检 | 真实根 `/Users/kevin/知识中枢资料`：**24554 个文件 / 1,406,933,283 B**，将改写 6 个配置/状态文件，目标可用空间充足；不创建目标、不写任何文件 | `preview-real-root.json` |

说明：界面巡检先跑了受本次改动影响的 settings 页（空库隔离实例），升级后又对生产跑了同一页巡检和 17 节设置页回归。未把空库下 `settings_check.py` 的等待超时（空库没有 `.kb-stat` 统计卡）当成失败或通过结论；全产品 7 页快速巡检不在本轮已完成证据内。界面实际按钮点击未用真实鼠标自动化，交互逻辑由模板 `node --check`、HTTP 端到端和上述巡检覆盖。

## 边界/未做

- 没有在真实 1.4GB 知识根上执行搬移（避免打断生产、也避免大复制）；先在真实根上做了只读 CLI 预检，升级后又通过生产接口做了一次只读预检（24570 文件 / 1,408,229,081 B，确认未创建临时目标），完整搬移流程由临时根 + 最小服务端到端验证。
- `kb-next` / NAS / Hnas 不提供该入口，未改动 NAS；Windows 无安装包。
- 旧根不自动清理；`settings` 空库下 `settings_check.py` 等待统计卡超时不是本功能缺陷。
- 迁移期间用户若强行关闭整个桌面壳，服务不保证自动恢复；页面与说明已写明保持软件打开、不要拔盘。

## 发布与本机升级

- **提交/标签**：`aa2fd417c7c9b011b97a55a7456d3a53b46a44bb`，注释 tag `v2.0.31`。Gitee `main` 与 GitHub `main` 均已推送并指向该提交；Gitee / GitHub 的 `v2.0.31` tag 已同步。
- **安装包**：
  - FPK `kb-agent_2.0.31_all.fpk`：**88,192,560 B**，SHA-256 `041c6f1ee6849bb6b6744eb1335064f21c3dfdba0e90e1b7b846f05aef723da3`；包内 manifest version=2.0.31，载荷 3306 文件，含 `storage_relocate.py` / `storage_web.py`。
  - DMG `知识中枢-2.0.31-macOS.dmg`：**57,597,352 B**，SHA-256 `1f2877dea86624649ef0c8e8c05cb23a628d5a9e5e12ad036301ec07f3cc4845`；Info.plist 版本 2.0.31，内嵌提交 `aa2fd417c7c9b011b97a55a7456d3a53b46a44bb`，含新模块与新模板。
- **双站发行版**：GitHub release **498256296**、Gitee release **1519066**，各两个附件；旧 v2.0.30 发行版已清理。公开 API 只读核对：GitHub 仅 `v2.0.31`（FPK/改名为 `KnowledgeHub-2.0.31-macOS.dmg`，字节数与本地上传包一致）；Gitee 仅 `v2.0.31`（DMG/FPK 两附件 + 平台自动源码包）。`docs/下载.md` 已由发布脚本更新为 2.0.31，`kb_release.py --check-docs` 通过。
- **本机官方自升级**：`POST /api/update/apply` 操作号 **`20261226-174603-1d58d7`**，`from 2.0.30 → 2.0.31`，最终状态 `done` / 「升级完成」，error 为空。升级后 `/api/about`=`2.0.31` / `aa2fd417c7c9b011b97a55a7456d3a53b46a44bb`；再查更新 `check.state=up_to_date`、`latest_tag=v2.0.31`、`can_apply=false`。桌面壳进程 41940 在升级后仍存活。
- **生产只读核对**：`/api/storage/status` 根 `/Users/kevin/知识中枢资料`，`configured=true / exists=true / writable=true / marker_ok=true / usable=true / issues=[]`；`/api/storage/relocate/status` 返回 `ok=true / supported=true / job=null`；生产 `GET /api/storage/relocate/preview` 只读返回 allowed=true，当前 24570 文件 / 1,408,229,081 B / 将改写 6 个配置 / 剩余空间足够，临时目标没有被创建；`/?page=settings` 已含 `kbMoveOpen` 与按钮文案；`/api/workdir` 根和工作目录正常。
- **生产回归**：设置页 `audit.py --quick --pages settings` **6 档 FAIL:0**；`settings_check.py` **107 ok / SETTINGS: OK**（5 档、17 节、控制台无报错）。证据：`ui-audit-prod-settings.log`、`settings-check-prod.log`、`prod-about.json`、`post-update-status.json`、`prod-storage-status.json`、`prod-relocate-status.json`、`prod-relocate-preview.json`、`prod-storage-ui-contract.txt`、`remote-github-releases.json`、`remote-gitee-releases.json`、`release-upload.log`。
- **未改生产知识根**：整个过程中只做了只读预检，没有发起实际整体迁移；`/Users/kevin/知识中枢资料` 仍是当前根，旧数据未动。A-20（整理库手动重分类/回滚）、旧入口去留（A-01/A-03/A-06/A-07/A-09/A-12）与真实 NAS/Windows/外部能力验收仍待后续。
