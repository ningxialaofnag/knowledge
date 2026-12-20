> **2026-12-20 17:40 用户纠偏（S-399）：** 本文件记录的 5b2f8c1 浅色“智能体”页已被用户否决并撤回；当前页是恢复的原“智能写作”页 + 输入框下方模型选择，见 `WRITING-REWORK.md`。本文件保留作历史证据，不代表当前界面。

# 第 20 步后：旧对话窗口替换为新智能体页（用户 2026-12-20 17:00 指令）

- 提交：`5b2f8c1`（`第20步后：把旧对话窗口替换为新智能体页`）
- 生产：`kb-next` 已重启（`/api/about` commit `5b2f8c1`，version `1.0.0-rc.1`）；`kb-next`、`kb-next-gw` 均 active。
- 状态：**已替换并完成代码/界面/生产只读验证；等待用户打开验收，不写成用户已确认。**

## 1. 现象与根因

- 现象：用户从飞牛桌面能打开知识中枢，但点“智能体”后仍是原来的对话窗口；用户要求立即把旧的替换掉，其他事先放。
- 根因：第 16 步实现没有按开发手册 §12.1（`templates/agent.html` 改造成新的 `writing.html`，不复用旧 `/agent` 路径）执行；`/writing` 直接渲染旧 `agent.html`，只是叠加浅色 CSS，旧专用 CSS 也仍在活动路径上。

## 2. 改动

| 项 | 内容 |
|---|---|
| 新页面 | `src/langbot/templates_user/writing.html`（约 1284 行）：全新智能体工作台，含新顶栏、运行状态、空态首屏、6 个新任务卡、消息气泡、智能体工作轨迹、工具调用、文件卡、输入坞、对话记录抽屉、素材面板、移动端断点 |
| 路由 | `src/langbot/pkg/product/web_user/routes_shell.py`：`/writing` 改为渲染 `writing.html` |
| 主壳 | `src/langbot/templates_user/main.html`：导航与页面标题“智能写作”改为“智能体”；副标题保留“智能写作 · 检索 · 对话” |
| 旧资产 | 删除 `templates_user/agent.html` 与 `static_user/ui-v2/agent-{embed,light,premium}.css`；`routes_materials.py` 文档同步 |
| 功能保持 | 会话列表/新建/搜索、历史消息、附件上传、素材面板、`/api/chat/stream` SSE、`text`/`text_delta`/`role_progress`/`tool_call`/`progress`/`file`/`usage`/`error`/`run_end` 全部保留；`window.handleEvent` 仍可供 UI 审计调用 |
| 测试 | `test_step16_user_shell.py`、`tools/smoke_step16.py` 改断言新页（并断言旧“办公助手”品牌不存在）；`tools/ui/audit.py` 期望标题改“智能体” |

## 3. 验证

| 检查 | 结果 | 证据 |
|---|---|---|
| 全量 `./scripts/check.sh` | **746 passed + 54 passed，EXIT=0** | `check.log` |
| UI 全量 audit（5 档 × 20 页） | **100 项，`FAIL: 0`** | `audit-full.log`、`audit.json` |
| 响应式 matrix（320/390/768/1024/1440，agent） | **5 档 `FAIL: 0`，console 0** | `matrix-agent.log`、`matrix.json`、`mobile-320.png`、`mobile-390.png` |
| 第 16 步真实 boot 冒烟 | `smoke_step16.py` EXIT=0 | `smoke-step16.log` |
| 发送链路（浏览器拦截 SSE） | 用户消息、role_progress、AI 正文、标题更新、空态隐藏均正常；payload `{session_id, text, attachments}`；console/pageerror 0 | 本轮 Playwright 脚本输出（见下） |
| 生产重启后 | `/healthz code 0`；`/api/about` commit `5b2f8c1`；`/writing` 含新页标记；网关 socket `/writing` 200；旧 `agent.html` 不存在 | `production-check.txt` |
| 生产真实页面（Playwright） | 页面标题“智能体”，iframe `/writing?embed=1`；模型已连接、知识库 5,818 份、入库完成；6 个任务卡；13 条会话；console/pageerror 0 | `desktop-production.png` |

生产读取：

```text
2026-12-20 17:22:04 CST
kb-next active / kb-next-gw active
healthz: code=0, knowledge_ready=true, msg=ok
about: commit=5b2f8c1, version=1.0.0-rc.1
writing markers: /api/chat/stream 1, 把事说清楚 1, 新的智能体 2, 智能体工作轨迹 1
gateway socket /writing: 200
legacy agent.html present: no
```

发送链路浏览器验证（dev，拦截 `/api/chat/session`、`/api/chat/stream`、`/api/agent/materials/adopt`，不发真实模型请求）：

```text
payload: {'session_id': 's-test', 'text': '测试新智能体界面', 'attachments': []}
msgs: 2, role rows: 1
user bubble: 测试新智能体界面
ai bubble: 这是新智能体对话窗口的端到端测试回复。
welcome visible: false
title: 测试新智能体界面
pageerror/console error: []
```

## 4. 截图

- 生产空态（真实模型/知识库/会话数据）：`docs/evidence/step-20/agent-ui/desktop-production.png`
- dev 空态：`docs/evidence/step-20/agent-ui/desktop-empty.png`
- dev 对话态（模拟工作轨迹、AI 正文、表格、文件卡）：`docs/evidence/step-20/agent-ui/desktop-chat.png`
- 手机 390：`docs/evidence/step-20/agent-ui/mobile-390.png`
- 手机 320：`docs/evidence/step-20/agent-ui/mobile-320.png`

## 5. 边界

- 本轮未让真实模型在生产回复（避免产生测试会话/费用）；生产页面只读检查、发送链路在 dev 以拦截 SSE 验证。用户打开后的真实提问仍需用户验收。
- 其他调整（入口简化、写作质量 S-377、文件管理第三步、图谱样式）按用户要求先放；本记录不包含这些。
- 未打 fpk、未推镜像；G6 独立复核第 2 轮 pass 的结论不受影响，`5b2f8c1` 是其后用户指定的界面替换。
- 补记（17:30）：从飞牛桌面图标的入口已验证；期间发现并修复 App Center 状态丢失导致图标消失，见 `ENTRY-APPCENTER.md`（S-398）。
