# 知识中枢 1.2.0 生产上线证据（文档管理验收收口）

2026-12-22 08:02 · 版本 **1.2.0**，提交 `a70325c`。

## 验收依据

用户在确认面板明确回复：

> 1. 验收通过：按 1.2 → 1.3 收口 — 文档管理 1.2、图谱 1.3，按之前确认的顺序升版。

本版按此口径先收文档管理 1.2；图谱 1.3 在下一提交收口。

## 版本改动

- `./scripts/kb_ver.sh 1.2.0` 同步所有版本源：`config.py`、`kb-next/pyproject.toml`、`kb-next/src/langbot/pkg/product/version.py`、`kb-next/src/langbot/__init__.py`、`kb-next/src/kb_core/__init__.py`、`kb-next/uv.lock`、`kb-next/src/knowledgehub.egg-info/PKG-INFO`。
- `CHANGELOG.md` 写入 `[1.2.0]`：文章/目录/上传三个入口、上传目标与来源、远程入口、S-443–S-447 修复、验收与边界。
- 只改版本源和版本说明；文档管理功能代码自 2026-12-21 生产切换起已在运行，本版不新增功能。

## 生产改动

1. 备份状态：`/vol2/@appdata/trim.knowledgehub/rag-stack/backups/kb-next-release-1.2-20261222-0759/state-before.txt`；副本见 [state-before.txt](state-before.txt)。
2. 先提交版本源与说明，再重启：
   - `kb-next`：`kb-next/scripts/restart_app.sh "发布 1.2.0"`，active，`/healthz` 正常。
   - `kb-next-gw`：`sudo -n systemctl restart kb-next-gw`，active。
   - `kb-api`：`sudo -n systemctl restart kb-api`，active；`/health` 恢复后返回 `status=ok`。
   - `kb-app-legacy`：`./restart_app.sh "发布 1.2.0"`，active。
   - App Center `trim.knowledgehub`：`running`。

## 版本与验证

完整记录见 [verify-1.2.0.txt](verify-1.2.0.txt)。

| 检查 | 结果 |
|---|---|
| 核心 `127.0.0.1:8765/api/about` | **1.2.0** / `a70325c` |
| 旧站 `127.0.0.1:8770/api/about` | **1.2.0** / `a70325c` / 版权行 v1.2.0 |
| LAN 入口 `/api/about` | **1.2.0** / `a70325c` / 版权行 v1.2.0 |
| `kb-api` `/health` | `status=ok`，lancedb / 108,430 chunks |
| 四个 systemd 服务 | 全部 active |
| App Center | running |
| 版本源自检 | `./scripts/kb_ver.sh --check` → 全部 1.2.0 |
| 文档管理生产巡检 | `docs_check.py` **63 ok / DOCS: OK**，见 [docs-check-63.txt](docs-check-63.txt) |
| 全量 UI 审计 | 同一功能代码 `c7e2c9f` 上 **17 档 × 8 页 FAIL: 0**（`step-26/all-views/ui-audit-full.txt`） |
| 代码测试 | `kb-next/scripts/check.sh` 820 + 73 passed；`pycheck` 202 文件 OK（同上证据） |

## 边界与回退

- 文章正文仍不可编辑；解析/OCR/入库/知识编译继续由旧 worker 执行。
- 外层菜单仍叫「文档管理」，内层「文章管理」是不同层级概念。
- 回退：本版无数据库结构/配置变更，回退到 `c7e2c9f`（1.1.0）并重启四组件即可；不要用 `git reset --hard` 丢工作区。
- 未推镜像、未打 FPK/正式包；图谱 1.3.0 在下一版本收口。
