# 第 8 步证据：默认写作 Workflow

日期：2026-12-19
范围：5 角色（起草/初审/详审/终审/修订）+ 强制自检 + 有界两轮 + 产品门禁 + 文件交付 + 路由 Write 分支。

## 固定入口

```bash
./scripts/check.sh
uv run python tools/smoke_writing.py --profile notice --expect pass
uv run python tools/smoke_writing.py --profile notice --expect fail
uv run python tools/smoke_webchat.py --json
```

## 结果

| 项 | 结果 | 证据 |
|---|---|---|
| 全量检查 | `616 passed` + `53 passed`，ruff All checks passed | `check.txt` |
| V5 通过稿 | `pass`；真实 DeepSeek 5 次调用；1 轮直通；5 个交付物（含修订历史）；transcript 仅 user/assistant | `v5-pass.json` |
| V5 失败稿 | `pass`；真实 DeepSeek 10 次调用；2 轮；未通过说明+未通过稿+核查表；`all_pass=false` | `v5-fail.json` |
| 路由写作分支 | `pass`；真实 DeepSeek 10 次调用；case/产物均绑路由 ensure 的产品会话；旧 KB 数据根无新增文件 | `v5-route.json` |
| 第 7 步回归 | `pass`；29/29；路由 marker 为 `route=v2` | `step7-smoke.txt` |

## V5 覆盖点

- `prepare → draft → selfcheck → 初审 → 详审 → 终审 → gate → pack → reply` 真跑；
- 角色节点 `deliver=collect`、`use_history=false`；用户 transcript 只写 user/assistant；
- 强制自检确定性核查表 + 当前工作区模型补检；自检输出进入初审/详审/终审输入；
- 两轮有界：第二轮只在第一轮未全部通过时进入；第二轮仍不通过走 `pack_fail`；
- 终审 `needs_revision` 不会被包装成通过；`all_pass` 同时要求初审/详审/终审；
- 文件交付：定稿 docx、核查表 xlsx、待确认清单 md、素材索引 md、修订历史 md；
- 失败稿文件名明确「未通过稿」「未通过说明」，不带「定稿」；
- Web 事件含 `role_progress` / `file` / `text` / `run_end`；执行记录含节点输入输出和时长；
- 角色配置接口 `GET/PATCH /api/writing/roles` 可读写模型、提示词、工具、超时；
- 工作流无 knowledge/MCP/tool 节点；`reply`/`send` 支持 `{type:file, artifact_id}`。
- 路由 Workflow 写作分支的 `call` 传产品会话 `conversation_id`；子流程自检模型补检、case 和产物都绑定同一会话；
- 固定骨架校验：删除/替换 selfcheck、门禁、角色或连接会被拒绝；profile `max_rounds=1` 时不进入修订；
- `pack` 运行记录写产品数据根 `LANGBOT_DATA_ROOT/writing/runs`；V5 断言旧 KB 数据根无新增文件。

## 强制失败用例说明

`--expect fail` 只在临时 `builtin` 副本把 notice profile 的 `min_chars` 调到 100000，
用来强制走「终审不通过 → 修订一轮 → 复终审仍不通过 → 未通过报告」。
不改仓库 profile/提示词，不接触生产数据。真实模型仍有可能在正文里发现其它问题，
不影响本用例验证的是「失败路径不假通过」。

## 已知边界

- `ProductFileService` 仍是元数据登记；真实 ArtifactService 字节与下载 API 归第 14/16 步。
- 渠道文件实发归第 15 步；Web 用户壳 `/writing` 归第 16 步；Skill 自动注入归第 9 步；
  默认对话助手真实 DeepSeek 模型归第 13 步。
- 运行/Agent 超时暂以 `KB_WORKFLOW_RUN_TIMEOUT_SECONDS` / `KB_WORKFLOW_AGENT_TIMEOUT_SECONDS`
  和角色 API 的 `timeout_seconds` 生效；`product.workspace.*` 设置页与字段归属归第 12B/17B 步。
