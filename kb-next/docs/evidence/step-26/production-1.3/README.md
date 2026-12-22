# 知识中枢 1.3.0 生产上线证据（知识图谱验收收口）

2026-12-22 08:06 · 版本 **1.3.0**，提交 `7907798`。

## 验收依据

用户在确认面板明确回复：

> 1. 验收通过：按 1.2 → 1.3 收口 — 文档管理 1.2、图谱 1.3，按之前确认的顺序升版。

文档管理已在 `1.2.0` 先收口；本版收知识图谱 1.3。

## 版本改动

- `./scripts/kb_ver.sh 1.3.0` 同步全部版本源：`config.py`、`kb-next/pyproject.toml`、`kb-next/src/langbot/pkg/product/version.py`、`kb-next/src/langbot/__init__.py`、`kb-next/src/kb_core/__init__.py`、`kb-next/uv.lock`、`kb-next/src/knowledgehub.egg-info/PKG-INFO`。
- `CHANGELOG.md` 写入 `[1.3.0]`：浅色外壳 + 深色图卡、关系方向与联动、三张图的缩放/平移/LOD/自动巡航、回切卡镜修复、真实入口路由、验收与验证。
- 图谱功能代码为 `c7e2c9f`（用户验收通过的代码）；本版只做版本源与版本说明收口。

## 生产改动

1. 起点为 `1.2.0`（提交 `ebc9e46`，四服务 active；见 `step-24/production-1.2/`）。
2. 提交版本收口后重启：
   - `kb-next`：`kb-next/scripts/restart_app.sh "发布 1.3.0"`，active。
   - `kb-next-gw`：`sudo -n systemctl restart kb-next-gw`，active。
   - `kb-api`：`sudo -n systemctl restart kb-api`，active；健康恢复 `status=ok`。
   - `kb-app-legacy`：`./restart_app.sh "发布 1.3.0"`，active。
   - App Center `trim.knowledgehub`：`running`。

## 版本与验证

完整记录见 [verify-1.3.0.txt](verify-1.3.0.txt)。

| 检查 | 结果 |
|---|---|
| 核心 `127.0.0.1:8765/api/about` | **1.3.0** / `7907798` |
| 旧站 `127.0.0.1:8770/api/about` | **1.3.0** / `7907798` / 版权行 v1.3.0 |
| LAN 入口 `/api/about` | **1.3.0** / `7907798` / 版权行 v1.3.0 |
| `kb-api` `/health` | `status=ok`，lancedb / 108,430 chunks |
| 四个 systemd 服务 | 全部 active |
| App Center | running |
| 版本源自检 | `./scripts/kb_ver.sh --check` → 全部 1.3.0 |
| 真实入口星图专测 | 36 ok / 0 FAIL（总览/文档/对话/回切） |
| 真实入口主巡检 | 1440/1280/390 三档 79 ok / 0 FAIL |
| 真实入口触控 | 20 ok / 0 FAIL |
| 核心全量（同一功能代码 `c7e2c9f`） | `nebula_check` 217/0、`graph_touch_check` 20/0 |
| 全量 UI 审计（同一代码） | **17 档 × 8 页 FAIL: 0** |
| 代码测试（同一代码） | `check.sh` 820 + 73 passed；`pycheck` 202 文件 OK |

真实入口三份输出见同目录的 `real-entry-nebula-stars-36.txt`、`real-entry-nebula-main-79.txt`、`real-entry-touch-20.txt`；核心全量和审计见 `step-26/all-views/`。

## 边界与回退

- 独立打开 `/nebula/universe/` 仍为原深空页，不提供新控件。
- 本版无数据库结构/端口/worker 变更；回退到 `v1.2.0`（`ebc9e46`）并重启四组件即可；不要用 `git reset --hard` 丢工作区。
- 未推 Gitee/GitHub 镜像，未打 FPK/正式包；安装包由发布环节负责。
- 验收通过后，文档管理 1.2、图谱 1.3 两个版本均已收口；后续在 1.3.0 基础上迭代。
