# 旧智能体与无关文件清理（2026-12-21）

## 用户指令

2026-12-21 09:00 左右用户要求：新版本运行正常后，旧版本智能体相关的东西全部清理掉；
所有和系统无关的文件全部清理掉，否则 GitHub/Gitee 放不下。

## 清理前依赖确认

- 生产四组件均 active：`kb-api`(8766)、`kb-app-legacy`(8770)、`kb-next`(127.0.0.1:8765)、`kb-next-gw`(LAN 8765)。
- LAN 入口 `http://192.168.1.18:8765/`、`/writing`、`/agent`、`/api/skills`、`/api/chat/models` 均 200。
- 网关 `kb-next/gateway/kb_gateway.py` 已把 `/agent`（→ `/writing`）、`/api/agent/materials*`、`/api/chat/*`、`/api/skills*`、`/api/writing/*` 交给新智能体；其余走旧站。
- 旧智能体 API 仅通过旧站 8770 / 网关回退可达，当前界面不再使用；新写作页在 `kb-next/src/langbot/templates_user/writing.html`。

## 删除清单

### 旧版办公智能体

- 模块/资源：`agent/`、`writing_v2/`、`channels/`、`skills/`、`writing/`、`doc_templates/`、`agent_flow.py`、`agent_materials.py`、`workflow_config.py`、`qa_engine.py`、`docx_export.py`、`mobile_pair.py`、`auto_worker.py`、`conv_realtime.py`。
- 旧独立服务器/工具：`unified_server.py`、`web_panel.py`、`graph_server.py`、`dsh_bridge.py`、`dsh_monitor.py`、`dsh_proxy.py`、`night_push_monitor.sh`、`monitor_state.py`、`shard_probe.py`、`run_shards.multi.disabled.sh`。
- 旧工具：`tools/doc_*.py`、`tools/docx_kit.py`、`tools/long_doc.py`、`tools/pdf_write.py`、`tools/pdf_textfix.py`、`tools/ppt_write.py`、`tools/profile.py`、`tools/registry.py`、`tools/std_check.py`、`tools/xlsx_write.py`、`tools/kb_ingest.py`、`tools/kb_search.py`、`tools/naming.py`、`tools/eval_answer.py`、`tools/eval_questions.json`、`tools/manual_pdf.py`、`tools/diagram.py`。
- 页面/启动：`templates/agent.html`、`scripts/selftest_agent.py`、`deploy/kb-channel.service`。
- `app.py` 移除旧路由与注册：`/api/ask`、`/api/ask_result`、`/api/writing/*`、`/api/dl`、`/api/out`、`/api/materials*`、`/api/agent/materials*`、`/api/agent/workflow*`、`/api/agent/ask`、`/api/mobile/*`，以及 `agent.web` / `mobile_pair` 蓝图注册、`sync_conv` 任务与旧知识回灌线程。
- `templates/main.html` 移除旧 Agent 问答/资料提供区/流程弹窗/技能库/移动端配置 JS、旧交付物预览弹窗、对应 HTML 与死引用。
- 删除对应旧测试 42 个（含旧 agent 材料、写作流水线、IM/移动端、PDF 工具、web_smoke 等）。
- 保留：`doc_preview.py`（旧站文档预览仍用）、`work_library.py`（素材与成稿库）、MCP、`dsh_conv_sync.py`（cron 对话同步）、知识 worker、模型、数据目录。

### 无关文件/过程产物

| 路径 | 处理 | 清理前体积 |
|---|---|---:|
| `shots/` | 删除 | 408M |
| `deploy/.build/` | 删除 | 215M |
| `backups/` | 删除 | 38M |
| `attic/` | 删除 | 12M |
| `dist/*.fpk`（保留用户手册.pdf） | 删除 | 约183M |
| `wiki_graph.html` | 删除（夜间可再生成） | 28M |
| `data/agent/`、`data/writing_v2/` | 删除旧智能体运行数据 | 13.5M |
| `logs/*.log.[0-9]*` | 删除轮转日志 | 约52M |
| `data/*.bak*`、`docs/*.bak*`、模板 `.bak*` | 删除手打备份 | 约50M |
| `__pycache__`、`.pytest_cache`、`.ruff_cache`、`kb-next-dev/` | 删除缓存/空目录 | 约3M |
| `/tmp/kb-*`、`/tmp/kb16r2-*`、`/tmp/verify-*`、`/tmp/t39-fpk-*`、`/tmp/pytest-of-kevin`、`/tmp/kb-release-clean` 等 | 删除临时测试环境 | 约9G |
| `kb-next/docs/evidence/step-16`、`step-16-rework`、`step-17a`、`step-17b`、`step-18` 的截图 | 删除 558 张旧过程截图，保留报告/日志/JSON 和 step-19 之后的证据 | 约65M |

保留：`sources/`（知识库源文件）、`data/`（含知识库与 `data/product`）、`models/`、`venv/`、`inbox/`、`kb-next/` 新智能体、许可与证据报告。

仓库目录外的开发测试根 `/vol2/@appdata/trim.knowledgehub/kb-next-dev`（684M）已于 **2026-12-21 09:32** 由本机 shell 删除：删除前确认无进程占用、无符号链接指向、内容均为 step-0～step-5 测试根与旧 `langbot-data`，并由用户明确指令删除；删除后 `test ! -e` 通过，四组件仍 active。生产 `kb-next`/`kb-next-gw` 实际工作目录是仓库外的 `/vol2/@appdata/trim.knowledgehub/kb-next`（1.6G），不在本次删除范围；`kb-next-step0`（121M）为第 0 步原型，有独立 git 且被计划/证据引用，保留。

## 体积结果

- Git tracked：清理前 3740 文件 / 约 **126.1MB** → 清理旧智能体后 3563 文件 → 清理旧截图后 3005 文件 / 约 **59.7MB**。
- `.git`：`git gc` 后约 **106MB**（pack 102.60MB，对象 11,750 个）；历史未重写，旧 agent/旧截图仍在历史里。完整克隆约 100MB 级；要再降到几十 MB 需重写历史并强推镜像，需另行确认。
- 工作目录：清理前 21G → 约 20G；剩余大头是 `sources/` 9.6G、`venv/` 8.2G、`data/` 1.1G、`models/` 453M。
- `/tmp` 当前约 768M（剩余多为系统/其他用户目录，不属于本项目）。

## 验证

- 旧站重启门禁：`./venv/bin/python tools/pycheck.py` → `OK：491 个文件，无语法错误、无未定义名字`。
- `app.py` 可导入：140 条路由，无 `/agent`、`/api/ask`、`/api/writing/*`、`/api/mobile/*`、`/api/skills` 旧路由。
- Flask test client：`/health`、`/api/about`、`/api/stats`、`/api/config`、`/api/docs`、`/api/nebula/tree`、`/api/worklib/docs` 200；旧接口 404。
- `templates/main.html` 4 段内联 JS 通过 `node --check`。
- 生产：`kb-app-legacy` systemd 重启成功（PID 321369→321903）；LAN `/`、`/writing`、`/agent`、`/api/skills`、`/api/chat/models` 200；旧接口 `/api/ask`、`/api/agent/ask`、`/api/agent/workflows`、`/api/mobile/channels` 404；四组件均 active。
- 测试通过：`test_first_use`、`test_visual_copy`、`test_ux_polish`、`test_t41_ports`、`test_t41_deploy`、`test_install_flow`、`test_requirements_closure`、`test_api_stability`、`test_cron_watch`、`test_doctor_warn`、`test_worklib_policy`、`test_number_consistency`、`test_t39`、`test_work_library`、`test_libraries`、`test_conv_*` 4 项、`test_dirsync`、`test_docroots`、`test_fileops`。
- 既有失败（与本次清理无关，未在本次改）：`test_search_relevance` 2 项旧断言、`test_t42_stability` 1 项 CLI monkeypatch、`test_health_fast` 1 项硬编码文档数（当前 docs=5818，测试写 7865）。

## 顺带修复的阻断

- 根目录 `restart_app.sh` 仍按旧单机逻辑识别 `kb-app.service`，清理后执行会误杀 8765 上的 `kb-next-gw` 且不重启旧站。已改为优先 `systemctl restart kb-app-legacy` 并按 8770 健康检查；无该单元时才回退旧逻辑（快照提交 `e4bdbab`）。实测只重启 kb-app-legacy，kb-next/kb-next-gw/kb-api PID 不变。
- 根 `tools/pycheck.py` 把 kb-next 子树也扫描，6 条上游 star import/未定义名会导致旧站重启被拒。旧站门禁已跳过 kb-next（`6c214eb`），kb-next 仍由自己的 `scripts/check.sh` 检查。

## 相关提交

- `e907a1a` 清理旧智能体：移除模块、页面、路由与测试。
- `6c214eb` 重启门禁：旧站 pycheck 不再扫描 kb-next 子树。
- `e4bdbab` 重启入口修正（由重启前自动快照提交，含四行修改说明见 HANDOFF）。
- `eee0817` 清理过期截图并更新智能写作首图。
