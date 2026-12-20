# S-405 恢复 8765 局域网直连入口

日期：2026-12-20 20:28 用户报告后处理，20:37 复验通过。

## 现象与根因

- 用户打开 `http://192.168.1.18:8765` 连接失败（无服务监听）；第 20 步后旧知识中枢入口只保留飞牛桌面 `https://192.168.1.18:5667/` 的应用 socket。
- 新核心 `kb-next.service` 仍按部署基线只监听 `127.0.0.1:8765`，`kb-next-gw` 只提供 Unix socket `/vol2/@appdata/trim.knowledgehub/rag-stack/run/kb.sock`，没有局域网直连监听。

## 修法

- 复用现有 `kb-next-gw.service` 进程，在 `gateway/kb_gateway.py` 增加可选 TCP 监听：`KB_GATEWAY_TCP_HOST` / `KB_GATEWAY_TCP_PORT`。
- 生产单元设为 `192.168.1.18:8765`。因此 **同一个 8765 端口**在 NAS 局域网 IP 上由网关接听，核心继续只占 `127.0.0.1:8765`；没有新增进程、服务或端口。
- TCP 直连按根路径处理，不带 `X-Forwarded-Prefix`：非智能体路径仍走旧站 8770，`/writing`、`/agent-settings`、`/api/chat/*`、`/api/product/*` 等仍走新核心 8765。飞牛 Unix socket 入口继续带 `/app/trim.knowledgehub` 前缀，行为不变。
- 约束：监听绑定当前 NAS 局域网 IP；如果以后 NAS IP 变化，需要同步修改 systemd 的 `KB_GATEWAY_TCP_HOST`，飞牛入口不受影响。

实现：`gateway/kb_gateway.py`、`tests/product/test_gateway.py`、`deploy/systemd/kb-next-gw.service`；kb-next 提交 `0e779b4`。

## 验证（20:37）

- 用户报的地址 `http://192.168.1.18:8765/` 返回 **200**；`/writing`、`/agent-settings?embed=1&only=agent`、`/api/version`、`/api/conversations?source=dsh`、`/api/chat/models` 全部 200。见 `entry-check.txt`。
- 根页仍为旧知识中枢菜单（`data-page="conv"`、`data-page="env"` 各 1），`/writing` 标题为“知识中枢 · 智能写作”，设置页“智能写作 → 模型”iframe 可见；TCP 页面没有 `/app/trim.knowledgehub` 前缀。
- 真实 Chromium 从 LAN 地址打开根页、写作页、模型设置页：`console_errors=[]`、`page_errors=[]`。见 `browser-check.json`、`direct-root.png`、`direct-writing.png`。
- 监听：`192.168.1.18:8765`（kb-next-gw）与 `127.0.0.1:8765`（kb-next 核心）各一个；`kb-next`、`kb-next-gw`、`kb-app-legacy`、`kb-api` 全部 active，App Center `running`；飞牛 socket 根页仍 200。
- 自动化：`tests/product/test_gateway.py` 1 passed（含 TCP 直连无前缀断言）；`./scripts/check.sh` **747 passed + 57 passed**，EXIT=0。见 `check.log`。

## 边界

- 本次只恢复入口，未改新核心/旧站/知识数据，未新增/移动进程或端口，未打 fpk、未推镜像。
- 未重新实施旧站页面改造或界面观感重做；S-377 写作质量细抠与人工验收仍在任务树跟踪。
