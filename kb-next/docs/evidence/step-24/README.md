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

## 仍待完成（任务树 `tree-fdc54f641366f7d7`）

- `docs-dirsync`：NAS 目录来源纳入文档管理（显示同步/入库进度与失败、冲突与去重）。
- `docs-agent`：让智能体直接使用指定文件夹。
- `docs-verify`：补自动化测试、全量回归与多端巡检并使结果进入 `check.sh`。
- `docs-production`：生产切换与用户确认（需用户批准）。

## 边界

- 解析/OCR/向量入库/知识编译仍由旧仓库维护 worker 执行，本步不迁 worker、不新建队列。
- 保留旧站回退；本轮未改生产、未改版本源、未打 FPK、未推镜像、未动 systemd/端口。
- S-433 真实外部平台凭据仍待用户提供（与文档管理无关）。
