# 第 7 步独立复验记录

- 复验者：`step7-verifier`（只读；未修改文件、未提交/推送）
- 复验对象：工作区未提交的第 7 步改动
- 最终 verdict：**pass**
- 无新增 findings；已知第 8/13/15 步边界不变

## 首轮：needs_revision

首轮按手册第 7 章核对后，发现 1 个 high、3 个 medium、4 个 low：

| 编号 | 严重度 | 问题 | 修复 |
|---|---|---|---|
| F-1 | high（阻塞） | 原生 Runner 的 `message.delta.data.chunk.content` 是累计快照，产品层直接当增量发 `text_delta`，旧前端会重复显示；原测试替身用真增量掩盖。 | `append_snapshot()` 做快照差分（KMP 前后缀）；短快照不回发；`message.completed`/result 尾部对账；测试改为累计快照+工具前缀。 |
| F-2 | medium | 路由 Workflow 的 `ensure` 生成的 product uuid 没传给 Agent `call`，transcript 写到平台 id，Web 看不到同一会话。 | `call` 节点新增 `conversation_id`；路由图 chat 节点传 `{{ ensure.result.uuid }}`；`run_agent` 在 `use_history=true` 时覆盖 envelope 的 conversation_id。 |
| F-3 | medium | chat 分支没有 `file` 事件；Host 工具登记的文件不可见。 | `build_execution_query` 把 event conversation_id 写入 Query；`debug_agent` 返回 `host_tool_files`；Web 在 `run_end` 前发 `file`（含 `artifact_id`）。 |
| F-4 | medium | 同 external_key 并发查-无则 insert 会撞 uuid5 主键；owner/路由 Workflow 首次并发也有竞态。 | `ensure` 捕获 IntegrityError 后重读；owner/路由 Workflow 加锁并对初始账号竞态重读。 |
| F-5 | low | Web 允许 100k 字，`debug_agent` 限制 20k，超限变 SSE error 而非前置 400。 | 统一 20k；HTTP 入口先返回 400。 |
| F-6 | low | `create_session(session_id=...)` 查不到时忽略传入 id。 | 长度校验后传给 ensure；新增显式 id 测试。 |
| F-7 | low | 按名称复用路由 Workflow 时不校验 graph/版本。 | 描述带 `route=v1`，复用前校验标记 + `validate_graph`。 |
| F-8 | low | Runner 主动抛 `CancelledError` 时无 `error`/`run_end`。 | 用 `current_task().cancelling()` 区分消费端取消；Runner 主动取消转成 `error + run_end`。 |

## 第二轮：确认 F-2–F-8，F-1 仍有一处

- F-2 至 F-8 的修复均确认通过（F-2 代码链路逐段核对，注明真实频道执行级测试归第 15 步）。
- F-1R（high）：`message.completed` / `result.final_text` 先 `.strip()` 再与未 strip 的流式文本比对；当工具轮前缀后最终回答带尾随换行时，KMP 找不到重叠，会重复整段最终回答（复现：`'我先查一下。\n答案\n答案'`）。
- F-6R（low）：客户端显式 id 若与其他 workspace 主键冲突，`ensure` 重读为空后再次抛 IntegrityError，HTTP 返回 500。

## 第三轮：最终 pass

修复 F-1R / F-6R 后：

- F-1R：三处最终文本都改为原始字符串参与 `append_snapshot`，仅用 `.strip()` 判空；新增 `test_final_newline_after_tool_prefix_is_not_duplicated`，断言 `'我先查一下。\n答案\n'`；通过。
- F-6R：冲突重读为空时转换 `ProductConversationError('会话 id 已被其他工作区占用')`，`/api/chat/session` 返回 400；新增跨 workspace 冲突单测；通过。
- 执行结果：
  - `./scripts/check.sh` exit 0：ruff 通过；**602 passed + 53 passed**。
  - 定向 pytest（product + execution query scope）：**50 passed**。
  - `tools/smoke_webchat.py --json`：`pass=True`、`boot_ok=True`、**27/27 checks**；`route_workflow_chat_binding={{ ensure.result.uuid }}`。
  - 最终 `verdict=pass`，无新增 findings。

## 残留边界（不阻塞第 7 步）

- 第 8 步：真实默认写作 Workflow 与路由 Workflow 写作分支。
- 第 13 步：真实 DeepSeek 模型注入默认对话助手。
- 第 15 步：微信 Bot 绑定/真实频道收发；建议届时补一条 `call` 节点执行级 transcript 用例（当前验证到代码链路和路由图绑定）。
- 旧库若存在同名但缺 `route=v1` 标记的路由 Workflow，会 fail-closed 报错，需要按产品升级流程重建。
- `/api/chat/file` 下载 API、Skill 自动注入、产品资料区分别归第 16/9/14 步。
