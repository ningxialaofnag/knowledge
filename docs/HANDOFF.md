# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 18:10**（产品版本 0.1.0-dev.1；第 6 步通过，标签 `handoff-lead-20261219-1810`）

## 当前状态

- **第 6 步通过（原生主 Agent 与 NativeHostAPI，G2 门禁通过）**：`NativeAgentRunner`、`NativeHostAPI` 与内置 Runner `builtin:knowledgehub/LocalAgent/default` 已接入 Registry/Invoker/Orchestrator；默认 Agent 不再依赖 LocalAgent 插件与 Plugin Runtime，旧 `plugin:langbot-team/LocalAgent/default` 读时映射为内置 id。
- 独立验收二轮 + 收口审查均通过：最终代码为 tag `handoff-lead-20261219-1810` 指向的提交；F-1–F-5 全部关闭，无 blocker/high/medium 遗留；F-6 Box 为观察项。`./scripts/check.sh` exit 0：**552 passed** + **53 passed**；ruff All checks passed。
- 真实链路：`env -u PYTHONPATH -u PYTHONHOME` + `PLUGIN__ENABLE=false` 下无 shim 真实 boot 成功（`deps_shim=null`）；真实 DeepSeek `deepseek-v4-flash` + 真实 `kb_search` 跑通；V4 入口 `uv run python tools/smoke_native_agent.py --no-plugin-runtime` exit 0 / `RESULT PASS`，26/26 断言，plugin RPC total=0，五项必打印齐全，账本 1/4/2 complete。
- G2 七项：E2E 18/18；工具 5/5；账本 10/10；可回退 8/8（108 个插件文件保留、旧 id 映射内置）；0 plugin RPC/WS/代理、0 次 8765/8766 自调用（唯一 socket 为策略代理 42347）、0 MCP 调用。详见 `docs/evidence/step-6/verify.md`、`review.md`。
- 旧 `rag-stack` 0.0.109 仍在生产运行（8765 `status=ok`、8766 `health ok`、kb-app/kb-api/kb-gw 均 active）；本步未改旧业务代码/数据/服务/入口，未打 fpk，未推镜像。

## 本步交付（第 6 步）

| 项 | 结果 |
|---|---|
| 原生内核 | `src/langbot/pkg/agent/native/`：LocalAgent 0.2.22 的核心循环、模型/工具适配、上下文管线、状态、Box 与 run_assembly 迁入；`NativeAgentRunner` 输出 `run.started`/`message.*`/`tool.call.*`/`run.completed`/`run.failed` 协议帧，保留取消/超时/Box file_ids。 |
| HostAPI | `NativeHostAPI` 直连模型、工具、历史、RunLedger、状态/steering、Box/Artifact、输入附件与 `host_services`；按 `ctx.resources` 冻结权限，无插件 RPC/8765/8766 自调用。 |
| 接线 | 内置 descriptor `builtin:knowledgehub/LocalAgent/default`；`RunnerDescriptor/ID/Registry/Invoker/Orchestrator` 分流内置 Runner；默认 Agent/Pipeline/Workflow 指向内置 Runner；`configure_local_agent` 继承旧 runner_config。 |
| 依赖 | `pyproject.toml` 补 `litellm>=1.108.3`、`markdown>=3.6`；`uv.lock` 补 litellm 1.114.2、markdown 3.11.4 及传递依赖；`uv lock --check`/`uv sync --frozen` exit 0。 |
| V4 入口 | 新增 `tools/smoke_native_agent.py`（支持 `--no-plugin-runtime`）；同进程、真实 boot、真实模型/知识工具与账本断言内建；证据 `v4-smoke.md`、`v4-smoke.txt`、`v4-smoke-round2.txt`。 |
| 门禁 | `check.sh` 的 ruff 范围纳入 `src/langbot/pkg/agent`；52 项清零（含 native 11 项）；解除 import 排序暴露的 `context_builder`↔`plugin.connector` 循环导入（`core.app` 改 TYPE_CHECKING）。 |
| 测试 | `tests/native_agent/` 覆盖内核/模型/工具/Box/账本/流式/状态机/兼容性；`tests/product/test_native_runner_wiring.py` 13 项覆盖内置/插件接线、F-3/F-5 回归；`check.sh` 552+53 passed。 |
| 证据 | `docs/evidence/step-6/`：`kernel.md`、`host-api.md`、`integration.md`、`boot-fix.md`、`fixes-f3-f4-f5.md`、`v4-smoke.md`、`verify.md`（两轮）、`review.md` 及 JSON/日志；密钥原文扫描 0 命中，`kb-next/data`、`kb-next-dev` 未写入。 |

## 本步实测修掉的缺陷

- **S-198（F-1，blocker）**：真实 boot 缺 `markdown`/`litellm`；补依赖并更新锁，无 shim 复验 18/18。
- **S-199（F-2，high）**：缺失 V4 固定入口；新增 `tools/smoke_native_agent.py` 并真实跑通，26/26、plugin RPC 0。
- **S-200（F-3，medium）**：内置 Runner + 旧绑定的 `workspace_operations` 仍触达插件安装查询；内置分支提前返回 `[]`，补内置/插件对照回归测试。
- **S-201（F-4，low）**：ruff 范围漏 `pkg/agent`，52 项告警；纳入门禁并清零，不新增 per-file-ignores。
- **S-202（F-5，low）**：`session_controls` 调 invoker 未传 `execution_context`；声明层拒绝 builtin，调用点补传，并加两项测试固定。
- **S-203（F-6，观察项）**：Box 真实会话/exec/文件导出未跑；G2 七项不要求 Box，留后续场景。
- 逐条见 `docs/ISSUES.md`（S-198–S-203）与 `docs/evidence/step-6/verify.md`、`review.md`。

## 当前已知 / 偏差

- **S-194（L-1）**：`doc_read` 的图片 OCR 仍报 `ModuleNotFoundError: ocr_engine`，新核心未迁入旧 `ocr_engine`；待后续资料/知识入口步骤迁移或给明确降级文案。
- `kb_core.model_port` 仍为空：`/api/ask` 继续走诚实的抽取式降级；需要模型的 `doc_revise`/`doc_long_write` 现在如实报错，第 13 步注入模型后恢复。
- 旧 `rag-stack` 的后台解析/向量化 worker 仍未迁入；`kb_ingest` 只落收件箱。
- 第 9 步的 Skill/模板/规则/写 profile 原文件未迁；第 10/11 步前 `/api/v1/*`、`/mcp` 只是未挂载/未清退（本步 boot 仍挂 `/mcp`，主 Agent 对话 0 次 MCP 调用）。
- 第 4 步边界仍有效：产品核心同进程初始化 `kb_core`、停 8766 可用、无 8765/8766 自调用；`BuildAppStage` 的 `ap.kb` 等产品入口已切到 LangBot boot。
- F-6 Box：HostAPI 的 Box 方法目前由测试替身覆盖；真实 Box 会话创建/exec/文件导出待后续使用 Box 的步骤补冒烟。
- 旧配置只在读取/配置解析时做别名映射（`plugin:langbot-team/LocalAgent/default` → 内置 id），未对数据库行批量改写；`configure_local_agent` 继承旧 `runner_config`，属已接受的低风险边界。
- SDK 包初始化仍会传递加载代理模块（无实例化、无 RPC）；非阻塞观察项。
- `verify_g2_e2e.py` 头部说明仍保留 F-1 修复前基线措辞，`integration.md` 的 #2/#4 已被 t6 关闭；均为证据历史记录，不影响二轮结论。
- `check_no_cloud.py` 仍只扫描产品面；未做浏览器/界面验收（本步无界面改动）。

## 下一步

**第 7 步：意图路由与 Web 对话入口** —— 复用旧 `writing_v2.intent.classify()` 的分流规则（chat / writing / command|event），补 Web 对话入口；写/聊模糊默认 chat。验收以 `docs/施工计划-第二步智能体改版.md` 与手册 v1.2 第 7 章为准。
