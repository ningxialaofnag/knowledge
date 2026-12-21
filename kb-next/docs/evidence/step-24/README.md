# 文档管理（第三步）恢复点核对

- 时间：2026-12-21 21:05
- 背景：2026-12-21 17:20–18:00 文档管理已落盘但被 17:50 的 LangBot 全量移植纠偏打断，未验证、未更新任务树；20:43 用户回复“继续”后恢复。本轮先核对已落盘代码并补验证，不改业务代码。

## 已落盘代码（17:30–18:00 快照）

- `src/kb_core/knowledge/{fileops,unlisted,ingest_progress,graph_tools,docadmin,docupload}.py`：从旧仓抽取文件操作、下架名单、入库进度、图谱联动，并新增删除/下架/恢复/重建索引与上传落盘。
- `src/langbot/pkg/product/web_user/routes_docs.py`：14 个文档管理接口（`/api/fs/list|tree|queue|upload|mkdir|rename|move|dupes`、`/api/docs/delete|unlisted|restore|reindex`、`/api/reprocess`）。
- `src/langbot/templates_user/main.html`：新壳文档管理页（目录树、文件列表、上传、查重、移动/删除、已下架、重建索引）。
- 快照 `0984306` 已修 `stats.inventory` 的状态路径（night_state 绝对路径统一转相对）与 `graph_tools` 顶层导入。
- 快照 `0984306`（17:30）与 `cf893e8`（18:00）已入库，本轮验证基于当前 HEAD `1852c44`。

## 本轮验证（全部通过）

| 检查 | 结果 | 证据 |
|---|---|---|
| `kb-next/scripts/check.sh` | 813 passed + 62 passed，EXIT=0 | `check.txt` |
| `tools/ui/audit.py --pages docs` | 17 档均为 `ok`，末行 `== FAIL: 0 ==` | `ui-audit-docs.txt` |
| `tools/ui/docs_check.py` | 320/390/1024/1440 断言全部 ok，末行 `== DOCS: OK ==` | `ui-docs-check.txt` |
| 开发实例 18765 写链路 | mkdir → upload → list → rename → delete（含下架）→ unlisted → restore → 清理空目录，全部成功 | `dev-smoke.txt` |

## 2026-12-21 22:15 追加：目录来源、对话助手资料文件夹、上传目标

- 新增 `kb_core/knowledge/dirsync.py` 与 `/api/dirsync*`：配置/浏览/状态/立即同步交给旧目录同步工人；`/api/ingest/progress` 改读真实快照。
- 新增 `kb_core/knowledge/agentroots.py` 与 `/api/agentroots*`：只读附加来源写入旧 `docroots` 共用的 `知识库位置.txt`；`doc_read` 可读这些来源，旧入库扫描器实测会收录；界面统一称「对话助手资料文件夹」。
- 文档管理页调整：文件操作前置；「上传到」目标常驻并可更改/跟随当前目录；上传文件夹先确认落点并可选择是否保留文件夹名；进度、拖拽提示都显示落点；修复上传目标与移动目录的中文路径双重编码。
- 开发实例实测、接口与扫描器结果见 `dirsync-agent-dev.txt`；截图 `docs/screenshots/docs-manage-20261221-*.jpg`。
- `docs_check` 与 `audit --pages docs` 复跑通过；完整 `check.sh` 见 `check-full2.log`。

## 仍待完成（任务树 `tree-fdc54f641366f7d7`）

- `docs-dirsync`：实现与开发验证完成（待生产验证）。
- `docs-agent`：实现与开发验证完成（读取与旧扫描器收录已实测，待生产验证）。
- `docs-verify`：全量回归与多端巡检进行中。
- `docs-production`：生产切换与用户确认（需用户批准）。

## 边界

- 解析/OCR/向量入库/知识编译仍由旧仓库维护 worker 执行，本步不迁 worker、不新建队列。
- 保留旧站回退；本轮未改生产、未改版本源、未打 FPK、未推镜像、未动 systemd/端口。
- S-433 真实外部平台凭据仍待用户提供（与文档管理无关）。
