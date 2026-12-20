# 2026-12-20 用户范围纠偏：恢复旧知识中枢并接回新智能体（S-403）

> **2026-12-20 20:10 更新**：本页“尚未完成”中的旧设置入口替换与新设置页接回已由 S-404 完成；浏览器可视复核已补做。当前仍保留 S-403 混合入口（旧站 8770 + 新智能体 8765）。详见 `docs/evidence/step-20/s404/VERIFY.md`。

## 用户指令

2026-12-20 19:11–19:31，用户明确：

- 本任务只做“智能中枢智能体改版 / 智能体替换”；
- 恢复到 2026-12-20 01:00 之前的旧知识中枢（v0.0.109），不是更早的备份；
- 新智能体的代码、数据、相关改动都不能丢，要继续改、继续融合；
- 旧知识中枢的菜单、页面、“对话记录”、文档管理、Wiki、知识图谱、评估、知识设置全部恢复原样；
- 不再修改与智能体无关的页面。

## 之前做过的越界

- 2026-12-20 01:36 第 16 步“用户壳”把整套知识中枢菜单/页面做进 kb-next；
- 15:39 第 20 步生产切换把线上入口切到新壳，旧 `kb-app` 停用。
- 用户 19:11 发现后要求撤回这部分，不再接受整站换壳。

## 本次恢复结果（混合入口）

**旧知识中枢仍是唯一入口；新智能体只接回“智能写作”入口。**

| 组件 | 端口 | 状态 | 说明 |
|---|---|---|---|
| 旧知识中枢 UI | 127.0.0.1:8770 | active | 旧 `rag-stack` 的 v0.0.109 代码，旧数据 `rag-stack/data`；新单元 `kb-app-legacy.service`，未改旧代码 |
| 旧知识 API | 0.0.0.0:8766 | active | 原 `kb-api.service`，旧检索/图数据 |
| 新智能体核心 | 127.0.0.1:8765 | active | `kb-next.service`，PID 637667 未变；未重启，微信登录态保留 |
| 入口网关 | Unix socket | active | `kb-next-gw.service`，按路径分流 |

路由规则（`kb-next-gw`，环境变量 `KB_LEGACY_PORT=8770`）：

- 走新智能体：`/agent`（映射为新核心 `/writing`，保留 `embed=1` 等 query）、`/writing`、`/api/chat/*`、`/api/agent/materials*`、`/api/model/status`、`/api/product/*`、`/api/writing/*`、`/static/ui-v2/agent-premium.css`；
- 其余全部走旧知识中枢：`/`、旧导航页面、`/api/conversations`、`/api/models`、`/api/stats`、`/api/ingest/progress`、`/api/about`、旧静态资源等。

App Center 生命周期与健康守护已同步为同时管理：

- `kb-api`（旧 API）
- `kb-app-legacy`（旧 UI）
- `kb-next`（新智能体核心）
- `kb-next-gw`（混合网关）

`trim-app-ctl` 的 `trim.knowledgehub` 分支、`/var/apps/trim.knowledgehub/cmd/main`、`kb-next/scripts/health_guard.sh` 已修改；模板存于 `deploy/fnos/`，文档见 `deploy/systemd/kb-app-legacy.service`。

## 保留与备份

- 旧知识库数据：未用任何旧快照覆盖；当前旧数据保持原样。
- 新智能体代码：当前 HEAD `60077c4`，保留标签 `agent-preserve-20261220-1915`。
- 新智能体产品数据：`kb-backups/agent-restore-20261220-1915/20261220_191538_product-agent-keep.0PTypy/`（125 文件，27,309,813 字节，sha256 `20e14aa0…`）。
- 新智能体核心未重启，避免丢微信登录态。

## 验证证据

- `sudo /usr/local/sbin/trim-app-ctl trim.knowledgehub status` → exit 0；`cmd/main status` → `S 0`。
- 经飞牛 socket `/app/trim.knowledgehub/` 返回旧首页，含“对话记录/文档管理/Wiki知识/知识概览/智能写作”标记；旧的 `data-page` 导航仍为 `agent/dash/docs/wiki/conv`。
- 经 socket `/api/about` → `v0.0.109`、commit `837cef7`（旧站）。
- 经 socket `/api/conversations` → 旧归档（408 天；当天 228 条）。
- 经 socket `/api/models` → 旧模型配置；`/api/stats` → 旧知识统计（5818 docs / 107819 chunks）。
- 经 socket `/api/chat/models` → 新智能体 `deepseek-v4-flash`；`/api/model/status` → 新智能体已连接。
- 经 socket `/agent?embed=1` → 新智能体写作页（标题“知识中枢 · 智能写作”），页面内 `/api/...` 已改写为 `/app/trim.knowledgehub/api/...`。
- `agent-premium.css` 提供新版本（与 `static_user` 一致）；其余 agent CSS 与旧站相同。
- `kb-api/kb-app-legacy/kb-next/kb-next-gw` 全部 active；App Center `running`；健康守护手动执行 exit 0。
- 新核心 PID：切换前 637667，切换后仍为 637667。

## 尚未完成（不能写成全部完成）

1. 旧站“系统设置”里属于旧智能体的入口（模型服务/技能库/手机与配对）还没有替换成新智能体的模型/渠道/流程/插件/权限设置。当前旧站这些入口指向旧模型/旧技能/旧通道，不能用来管理新智能体。
2. 新智能体自己的设置页（模型/渠道/流程/角色/插件/权限）还没有接回旧站；当前只能从写作页的模型选择器选择已有模型，不能在旧站内新增模型/配渠道。
3. 浏览器可视复核：本机 Playwright Chromium 缺失（`chromium_headless_shell-1255` 不存在），未截图；已通过 socket/API/HTML 验证，尚需用户或具备浏览器的另一端打开飞牛入口确认。
4. 旧站 `kb-app-legacy` 与旧 `kb-api` 同时常驻，内存/CPU 需观察；当前可用内存约 20GB。

## 下一步

只做智能体相关的设置接入：

- 旧站“系统设置”里旧智能体那几项替换为新智能体的设置页/入口；
- 旧站知识类设置（知识生成、目录同步、图谱、评估）保持旧版不动；
- 修完后再做一次可实机/可截图的验收。

用户明确要求：不要动其他页面，不要再扩展范围。
