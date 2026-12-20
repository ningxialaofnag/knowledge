# 第 0 步 V0A 验收记录（硬门）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-19 |
| 结论 | **PASS（V0A 证据闭环）** |
| 依据 | 方案/开发手册 v1.2；用户 2026-12-19 确认 v1.2 为最终版 |
| 运行命令 | `.venv/bin/python tools/smoke_native_core.py --no-plugin-runtime --real` |
| 证据 | `evidence/step-0/report.json`、`evidence/step-0/run.log` |
| 步骤 0 工作区 | `/vol2/@appdata/trim.knowledgehub/kb-next-step0`（临时，不是产品仓库） |
| 产品仓库 | 尚未创建；按计划第 2 步创建 `kb-next` |

## 1. 环境

- Python 3.12.16（uv 托管），`langbot-plugin==0.7.36`，LocalAgent 0.2.22。
- LangBot 上游 commit `df40f3d9e209f8bd3f2ad08bc26d296103fa6da8`（v4.12.3）。
- 运行进程 PID：3802997（报告内所有模型/工具调用记录同一 PID）。
- 测试写根：`/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-0`。
- 现网 0.0.109 未改；旧 `rag-stack/data` 写入 0 次（只读旧模型配置用于真实模型冒烟，不回显密钥）。

## 2. V0A 逐项判定

| 编号 | 判定 | 证据 |
|---|---|---|
| V0A-1 同进程 | PASS | 模型/工具记录 PID 均为 3802997；无子进程（`subprocess_attempts=0`） |
| V0A-2 流式 | PASS | `core` 记录至少两次 `message_update`；末次快照包含最终文本（跨 turn 累积语义，已写入 `HOST-API-MAP.md`） |
| V0A-3 工具 | PASS | 脚本模型和真实 DeepSeek 各产生 1 次 `kb_search`；`LangBotToolExecutor` 实际执行；结果回送第二轮 |
| V0A-4 上下文 | PASS | 主场景历史角色顺序正确、工具结果以 `tool_call_id` 进入第二轮；`context_budget` 场景真实 `ContextCompactor` 产生 summary，当前用户与工具结果保留 |
| V0A-5 取消 | PASS | 启动后取消，task 在 0.0s 级内以 `CancelledError` 终止；取消后工具调用 0、模型调用 1 |
| V0A-6 并发 | PASS | 两条会话 `asyncio.gather` 并发完成（0.215s 级），各 2 次模型调用/1 次工具调用，文本无串线 |
| V0A-7 无 RPC | PASS | `RunnerAPIProxy` 实例化 0、`WebSocketConnection` 初始化 0、`Popen` 调用 0；**注意**：导入 `pkg.agent_core` 会传递加载 `langbot_plugin.runtime.*` 模块，不是 RPC |
| V0A-8 无自调用 | PASS | 被禁端口 8765/8766/8767 连接 0；唯一本地连接是环境策略代理 127.0.0.1:42347（DeepSeek 出站），不是知识服务/MCP |
| V0A-9 独立数据根 | PASS | 写审计：`write_paths_outside_allowed_roots=[]`、`rag-stack/data` 写入 0；测试读写只在 step0/KB dev 根 |
| V0A-10 证据 | PASS | 一条命令可复跑；`report.json` 有 PID、版本、commit、事件、snapshot、工具、并发/取消/真实模型结果；`run.log` 有 PASS 行与 guard 汇总 |

## 3. 真实模型结果（非流式）

- 模型：DeepSeek `deepseek-v4-flash`，base `https://api.deepseek.com`。
- 第 1 turn：模型发起 `kb_search(query="网络安全等级保护")`。
- 第 2 turn：工具结果进入历史，模型给出真实回答；usage：首轮 407 tokens、次轮 550 tokens（报告内有完整 usage）。
- API key 来源：旧 `data/config/models.json` 的加密配置，只在进程内解密使用；验证报告无 `sk-` 样字符串，未写盘。

## 4. 结论与边界

- **结论：V0A 通过，可以进入第 1 步。**
- 第 0 步只验证“原生 AgentLoop 同进程最小原型”；没有独立第三方复核，按手册安排完整 G2 独立复核在第 6 步。
- 第 0 步的取消是 asyncio task cancel，不是第 6 步的 Host 账本协作取消；第 6 步必须用 `RunLedgerStore`/`AgentRunOrchestrator` 重新验证。
- 第 0 步的 `CharTokenCounter` 只是演示压缩行为，不是生产 tokenizer；第 6 步接 LangBot 真实 token 计数。
- 第 0 步真实模型测试走非流式；流式已由真实 `LangBotModelAdapter` + 确定性模型桩验证。第 6 步再验证真实模型流式与备用模型。
- 下一步：第 1 步基线封存；第 0 步产物和证据在第 2 步迁入 `kb-next`。
