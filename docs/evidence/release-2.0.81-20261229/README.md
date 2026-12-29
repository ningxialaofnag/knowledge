# 2.0.81 工程记录（2026-12-29）：飞牛应用中心版入库调度、统一存储根与入库控制条

## 现象

- 飞牛 FPK 2.0.80 安装后系统里只有 5 个进程（api_server / app / main / plugin runtime / gateway）；`bulk_ingest / night_run / night_worker / kpage` 一个都没跑。`kb-agent` 的 crontab 只有 `@reboot` 与对话同步两条。
- `/api/ingest/progress` 永远 `total=0, running=false, finished=true`，文档管理页显示「已暂停」但页面没有任何暂停/恢复/入库按钮。
- 飞牛同时存在两套数据目录：`@appdata/kb-agent/data`、`@appdata/kb-agent/sources/workdocs/WPSDCS` 与 `知识中枢资料/系统数据`、`知识中枢资料/原件库/我的文档`。WPS 云文档同步写进了前者，文档库与入库流水线读后者，WPS 同步文件不会入库。
- 旧守护脚本写死 `./venv/bin/python`、`data/`、`logs/`，而应用中心版 venv 在 `@appdata/kb-agent/venv`、数据在知识根或 `@appdata`，与裸机布局不同。
- 更新检查把飞牛应用中心版误判为 `archive` 模式（因为包内也带 `mac/`、`windows/`），`supported=true`；一旦有更新的标签，应用内升级会用源码归档覆盖 `@appcenter` 程序。
- 版本漂移：本地代码 2.0.80，README 仍写 2.0.72，Gitee/GitHub 的标签与发行版都停在 v2.0.77，2.0.78–2.0.80 的修复从未发布。

## 根因

1. FPK `_cron_install` 只登记 `--services start,sync`；裸机 `/etc/cron.d/trim-kb` 模板里的 15 类数据管线任务没有迁到应用中心版。
2. `env.sh` / 产品 settings / WPS 同步管理器各自用 `RAG_DATA_DIR` / `KB_SOURCES_DIR`，没有遵循 S-616 统一知识存储根（`KB_KNOWLEDGE_ROOT`）。
3. 页面只有自动入库勾选框（`upload.auto_ingest`）与单篇「更新知识库」，没有全局入库控制接口与按钮；暂停只能命令行 `./kb.sh pause`（依赖裸机路径）。
4. `update_engine.installation_info()` 只按 `mac/`、`windows/` 目录判断 archive 模式，没有先识别 `@appcenter` 布局。
5. 发版只升了 config.py 和 CHANGELOG，没有 tag、没有推主线、没有构建/上传三平台资产；`kb_release.check_docs` 也漏查 README 的「当前版本」文字。

## 修法

- 新增 `deploy/cron_task.sh` 统一入口，`deploy/cron.sh` 增加 `pipeline` 服务与 `--env-file`；`deploy/fpk/cmd/package` 安装与升级均登记 `start,sync,pipeline`。飞牛 crontab 实测 11 条：开机自启、对话同步，以及 ingest/compile/kpage/reingest/dirsync/collect/extlib/wbfiles/compact。
- `env.sh` 遵循 `KB_KNOWLEDGE_ROOT/KB_STORAGE_ROOT`（系统数据 / 原件库 / 日志 / 收件箱），`KB_VENV` 从 `RAG_DATA_DIR` 同级的 `venv`、`TRIM_PKGVAR/venv` 等位置解析，不再写死 `$KB_ROOT/venv`。
- `kb_ingest_daemon.sh`、`kb_kpage_daemon.sh`、`kb_reingest_daemon.sh`、`kb.sh`、`night_run.sh` 改用 `$KB_VENV / $KB_DATA_DIR / $KB_LOG_DIR`。
- `ProductSettings` 在 prod + 知识根时取 `系统数据/原件库/导出/agent_materials`；`WpsSyncManager` 的 workdocs 改为 `kb_core.config.KB_WORKDOCS_DIR`（知识根下是 `原件库/我的文档`），状态目标显示 `原件库/我的文档/WPSDCS`。
- 新增 `routes_ingest_control.py`：`GET /api/ingest/control`、`POST /api/ingest/pause|resume|kick`；`kb_gateway.py` 放行 `/api/ingest/*` 到新产品；文档管理页入库进度卡片增加状态徽标、暂停入库、恢复入库、立即检查入库按钮。
- `update_engine.py` 增加 `_is_fnos_appcenter()`，应用中心版明确为不支持应用内自升级，提示通过应用中心更新 FPK。
- 版本统一为 2.0.81；README/README.en 当前版本更新；`kb_release.py --check-docs` 增加对「当前版本 / Current version」的检查；重建 `mac/KBShell` 并出三平台包。

## 验证（2026-12-29）

- 本地：`bash -n` 8 个脚本通过；`py_compile` 通过；`kb-next` WPS/资料目录路由测试 **24 passed**；`tests/test_update_engine.py` **11 passed**、`tests/test_archive_update.py` **24 passed**、`tests/test_self_update.py` **5 passed**；`kb_release.py --check-docs` ✓。
- 模拟知识根：`kb_data_dir=/…/系统数据`、`kb_sources_dir=/…/原件库`、`kb_output_dir=/…/导出`、`kb_materials_dir=/…/系统数据/agent_materials`、`kb_core workdocs=/…/原件库/我的文档`。
- 飞牛 2.0.81 实机（重装后）：
  - `/api/version` → `2.0.81`；`/api/about` product 正常；进程 api_server / app / main / gateway 全部运行。
  - crontab（kb-agent）含开机自启、对话同步、ingest/compile/kpage/reingest/dirsync/collect/extlib/wbfiles/compact 共 11 条；`cron_task.sh` 入口文件在包里。
  - `KB_KNOWLEDGE_ROOT=/vol1/知识中枢资料` 下 `env.sh` 得到 `KB_DATA_DIR=/vol1/知识中枢资料/系统数据`；手动跑 `cron_task.sh ingest`：`ingest_daemon.log` 显示拉起分片 1，`bulk_ingest_state.json` 记录 `db_sources=3069, db_chunks=17227, total_todo=0`（当时文档库为空）；`compact/compile/kpage/collect/extlib/dirsync` rc=0（`wbfiles` rc=1 因 NAS 无 WorkBuddy 目录，属正常跳过）。
  - 通过 8765 网关带 `X-KB-Shell:1` 实测 `GET /api/ingest/control` 返回 `ok=true`、`workdocs=/vol1/知识中枢资料/原件库/我的文档`；`POST /api/ingest/pause` 写入 `系统数据/.maintenance` 并返回 `paused=true`；`POST /api/ingest/resume` 删除标记并立即拉起 ingest；`POST /api/ingest/kick` 返回 `started=true` 且日志出现分片启动。
  - WPS 状态：组件 `kdocs-cli 2.10.3` 已重新部署可识别；同步目标相对路径显示 `原件库/我的文档/WPSDCS`。**WPS 授权状态与旧清单在部署事故中随 `@appdata` 被清掉，需用户重新扫码授权后才会重新同步**。
  - 模型：知识根 `系统数据/config/models.json` 与 `.models_secret` 保留，飞牛侧用其恢复产品模型 provider（DeepSeek / deepseek-chat-completions / deepseek-flash 默认）后 `/api/model/status` 返回 `configured=true`。
- 更新检查实测（NAS）：2.0.80 时 `/api/update/status` 返回 `mode=archive, supported=true, state=local_ahead, current=2.0.80, latest=2.0.77`，确认误判与版本漂移；2.0.81 已修正应用中心版判定。

## 部署事故与恢复说明（必须保留）

- 2026-12-29 11:25 升级 2.0.81 时，先执行 `appcenter-cli install-fpk`（仅解出 tpack 到 `/vol1/appcenter-downloads/kb-agent-2.0.81-tpk`，未替换已安装应用），随后误用 `appcenter-cli install-local -d <解包目录>`，该命令在报 10237 之前先卸载了已安装的 `kb-agent`，导致 **`/vol1/@appdata/kb-agent` 与 `/vol1/@appconf/kb-agent` 被删除**（`/vol1/知识中枢资料` 完好，2.4G，含 lancedb / 对话记录 / 系统数据配置）。
- 处理：以正式 FPK 重新安装 2.0.81；在 env 补回 `KB_KNOWLEDGE_ROOT=/vol1/知识中枢资料` 并重启；从知识根加密模型配置恢复 provider/default；重建 `kdocs-cli`；重新生成远程同步 SSH 密钥。
- 影响：旧应用运行目录里的 LangBot 产品数据库（渠道/产品库配置）、WPS 授权状态与已同步的 1135 个 WPS 缓存文件、远程同步 SSH 私钥丢失；知识库本体（lancedb、对话记录、模型配置、导出）保留。WPS 授权与远程同步密钥授权需用户重新确认/扫码；LangBot 产品库配置需重新设置（模型 provider 已自动恢复）。
- 结论/教训：**`appcenter-cli install-local` 不能在已有安装的飞牛应用上用于升级**（会先卸载）；升级应通过应用中心界面上传 FPK 走 upgrade_callback，或先用正式 FPK 在无旧应用状态安装。
