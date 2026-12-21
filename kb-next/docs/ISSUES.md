# kb-next 问题台账

> 全局台账在旧仓库 `rag-stack/docs/ISSUES.md`；本文件登记 kb-next 施工期问题，编号与全局台账一致。

## 第 2 步

未发现需要登记的缺陷。第 2 步交付与开发手册 v1.2 一致；`/admin` 不存在、不导入 React 控制台是 v1.2 的明确要求，不是偏差。

## 第 4 步

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-183 | 第 4 步真实检索在无 torch 的 kb-next venv 走 ONNX 查询编码器时，`wiki_engine.get_model()` 会 `ModuleNotFoundError: embed_onnx`。 | `scripts/extract_kb_core.py` 只改顶层 import；`wiki_engine.py` 两处函数内延迟导入仍是旧名 `from embed_onnx import OnnxEncoder`，抽取后的模块改名为 `kb_core.embedding`。 | 抽取脚本增加 `from embed_onnx` / `import embed_onnx` 重写并重跑；`tests/kb_core/test_import_boundaries.py` 用假编码器走通 `RAG_QUERY_ENCODER=onnx` 分支。 | 已修；`check.sh` 51 passed；真实查询成功加载 ONNX（`docs/evidence/step-4/`）。 |
| S-184 | 真实查询报 `AttributeError: 'tokenizers.Tokenizer' object has no attribute 'enable_truncation'`。 | `pyproject.toml` 只写 `tokenizers>=0.20`，uv 解析到 1.0.0；1.0 移除 `enable_truncation`/`encode_batch`，而 `kb_core/embedding.py` 的无 torch 适配器按 0.x API 写。 | kb-next 依赖钉 `tokenizers>=0.20,<1.0`；`uv lock` 更新到 0.23.3；保留旧系统 tokenizer 口径。 | 已修；`docs/evidence/step-4/smoke.json` 真查询 5 条、BM25 107122 块；`check.sh` 全绿。 |

## 第 5 步

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-185（H-1） | 无模型端口时 `doc_revise` 吞异常返回成功，`doc_long_write(need_only)` 返回成功文案。 | 抽取后的 `kb_core` 沿用旧 `except Exception: got=[]`；`_llm_json` 吞 `ModelPortNotConfigured`。 | 抽取后处理让模型端口未配置/调用失败抛 `ToolError`；`doc_revise` 与 `long_doc` 如实报错。 | 已修（`3673465`）；定向用例通过，见 `docs/evidence/step-5/verify.md`。 |
| S-186（H-2） | `doc_render` 渲染失败仍返回成功模板且不返回 PDF 路径。 | `doc_render` 工具不检查 `res.ok`；成功报告未拼 `res['pdf']`。 | 渲染失败且非 skipped 抛 `ToolError`；成功报告带真实 PDF 路径并交给文件登记。 | 已修（`3673465`）；H-2 用例与真实渲染登记通过。 |
| S-187（M-1） | 同一路径内容变化后，旧文件记录仍是 active，列表出现陈旧主记录。 | `ProductFileService` 只追加记录，不处理同槽位旧 active。 | 按 `(path, role, conversation_id)` 槽位：内容变化追加新记录并将旧 active 标 `superseded_by`；`get/list` 保留历史。 | 已修（`e07d54e`）；6 线程/双实例/跨进程测试单 active。 |
| S-188（M-2） | 断网时 `web_search`/`std_check` 被当成平台不收录或成功。 | 网络异常与业务空结果未分离；`std_check` 只有 `offline`。 | 网络异常向上抛 `ERROR`；`std_check` 分离 `offline/network_failed/unverified`；平台不收录不误报断网。 | 已修（`3673465`）；断网/平台不收录/查无三路径复验通过。 |
| S-189（M-3） | 直接导入 mcp loader 循环导入；缺 `xxhash` 等宿主运行依赖。 | 常量在 mcp 模块定义，`resource_builder` 反向导入 mcp；`pyproject` 未锁全量 boot 依赖。 | 常量移到 `loaders/constants.py`；mcp 的 `core.app` 改 `TYPE_CHECKING`；补齐运行依赖并更新 `uv.lock`。 | 已修（`0fe5763`）；直接导入成功，`ToolManager.initialize()` 最小 stub 全 loader 成功（`m3_toolmgr_init.log`）；真实 boot 复验并入第 6 步 G2。 |
| S-190（M-4） | 刚生成的产物偶发漏登记，定向测试约 30 次 1 次失败。 | `st_mtime < started_at` 严格比较，文件系统粗粒度 mtime 可早几毫秒。 | 留 50ms 容差并补粗粒度/旧文件用例。 | 已修（`61f737e`）；目标用例连续 200 次 0 失败。 |
| S-191（L-2） | ruff 范围漏 `provider/tools`，迁移文件带 I001/超长行。 | 第 5 步接入 Host 工具后未扩检查范围。 | `check.sh` 纳入该目录；import 排序、长行拆分、变量改名，不改语义。 | 已修（`dbda1a3`）；ruff 全过。 |
| S-192（L-5） | `doc_render` 失败文案重复「排版预检没跑起来」前缀。 | `format_report` 给已带前缀的问题文本再加前缀。 | 唯一问题已带前缀时原样返回。 | 已修（`0968a95`）；回归断言仅一个前缀。 |
| S-193（L-6） | 模型返回不可解析内容时 `need_only` 仍返回泛化确认单。 | `parse_need` 返回字段全空 dict，`if not spec` 判不出。 | 增加 `_spec_has_content`，按关键字段/约束判断。 | 已修（`0968a95`）；空规格报错、约束-only 规格可用。 |
| S-194（L-1） | `doc_read` 图片 OCR 报 `ModuleNotFoundError: ocr_engine`。 | 新核心未迁入旧 `ocr_engine`（非第 5 步范围）。 | 已登记；待后续资料/知识入口步骤迁移或明确降级文案。 | 未修；不阻塞第 6 步。 |
| S-195（L-3） | 交接描述 fallback 顺序与实际不符。 | 口头摘要未与代码核对。 | 以代码为准澄清：`native→host→plugin→mcp→skill`，platform 无 fallback 分支。 | 已澄清（文档口径）。 |
| S-196（L-4） | 手册附录 A 将 `doc_check` 标为 read。 | 手册笔误；旧实现与 registry 均为 write。 | 改手册为 write。 | 已修（`d6ca6fb`）。 |
| S-197（L-7） | 部分标准联网失败时 `std_check` 整体返回 ERROR，尽管有可用结果。 | 多标准查询口径偏严格但安全。 | 已评估；保持严格口径，文案如实列出未核实项。 | 保留（非缺陷）。 |


## 第 6 步

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-198（F-1） | 真实 `make_app()` boot 在 HEAD 失败：`No module named 'markdown'`；只补 markdown 后又缺 litellm 及其传递依赖。 | `pyproject.toml`/`uv.lock` 未声明上游 LangBot 4.12.3 真实 boot 所需的 markdown/litellm；G2 首轮用临时依赖 shim 掩盖了缺口。 | 补 `litellm>=1.108.3`、`markdown>=3.6` 并更新 `uv.lock`（litellm 1.114.2、markdown 3.11.4 及传递依赖）；去掉 shim/PYTHONPATH 重跑真实 boot 与 G2。 | 已修（t5）；`uv sync --frozen` exit 0，无 shim `verify_g2_e2e` PASS 18/18、`boot_ok=true`；`./scripts/check.sh` exit 0（552+53 passed）。证据 `docs/evidence/step-6/boot-fix.md`、`verify_g2_e2e_noshim.json`。 |
| S-199（F-2） | 手册 16.1 的 V4 固定入口 `tools/smoke_native_agent.py --no-plugin-runtime` 不存在，V4 只能由验收脚本代跑。 | 第 6 步实现未按手册提供可重复执行的常规冒烟入口，验收脚本留在证据目录。 | 新增 `tools/smoke_native_agent.py --no-plugin-runtime`，同进程启动内置 Runner 并真实调用 DeepSeek/kb_search，打印 pid、工具调用 trace、plugin RPC 计数（预期 0）、模型名、同进程断言。 | 已修（t7）；V4 exit 0 / `RESULT PASS`，26/26 断言，plugin RPC total=0，五项必打印齐全；二轮见 `docs/evidence/step-6/v4-smoke.md`、`v4-smoke-round2.txt`。 |
| S-200（F-3） | 内置 Runner 搭配旧绑定显式 `allowed_workspace_operations` 时仍调用 `installation_for_run` → `plugin_connector`，插件运行时禁用即抛错。 | `_build_workspace_operations_from_binding` 只看绑定授权，未按 `descriptor.source` 隔离内置 Runner。 | `descriptor.source == 'builtin'` 直接返回 `[]`，不再触达 installation/plugin_connector；补内置/插件对照回归测试。 | 已修（t6）；`test_builtin_runner_ignores_legacy_workspace_operations_without_plugin_lookup` 通过；`./scripts/check.sh` exit 0（552+53 passed）。证据 `docs/evidence/step-6/fixes-f3-f4-f5.md`。 |
| S-201（F-4） | `ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests` 有 52 个错误（新增 native 文件贡献 11 项），且 `check.sh` 未纳入 `pkg/agent`，门禁未拦。 | ruff 检查范围未覆盖 agent 包，迁移文件带 I001/E501/E712/F821 告警。 | `check.sh` 加入 `src/langbot/pkg/agent`；清理 52 项（import 排序、拆行、E712/F821），不新增 per-file-ignores；解除 import 排序暴露的 `context_builder`↔`plugin.connector` 循环导入（`core.app` 改 TYPE_CHECKING）。 | 已修（t6）；ruff All checks passed，`./scripts/check.sh` exit 0。 |
| S-202（F-5） | `session_controls.session_operation` 调 invoker 未传 `execution_context`；内置 Runner 若声明 session controls，会因 run session 解析不到 Workspace 而失败。 | 调用点遗漏参数；声明层也未显式拒绝 builtin。 | 声明层对 builtin 显式返回 None；调用点传 `execution_context=context`；补两个测试固定约束。 | 已修（t6）；`test_session_controls_declaration_explicitly_rejects_builtin_runner`、`test_session_operation_passes_execution_context_to_invoker` 通过。 |
| S-203（F-6） | Box 开启时 runtime 初始化成功且 G2 18/18 通过，但未执行真实 Box 会话创建、exec、文件导出。 | 本步 G2 不要求 Box；HostAPI Box 方法仅由测试替身服务覆盖。 | 保留为已知边界；后续步骤若让主 Agent 使用 Box，补真实会话/导出冒烟。 | 观察项（不阻塞第 6 步）；G2 结论明确 Box sandbox 执行不在本门范围。 |

## 第 7 步

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-204 | 旧 `writing_v2.intent` 把「写一篇500字的总结」判成 chat（`DO_VERBS` 只有「写一份/写个/写篇」等，没有「写一篇」），明确派活被送进普通问答。 | 旧规则漏了最常见的「写一篇/写一段」句式。 | 不改旧分类器本体；在 `product/routing.json` 加一条保守的 writing 覆盖规则（写/撰写/起草/拟+一篇/一段；带问法词仍不命中），由 `ProductRouter` 先应用；补 20 条用例中的该例与问法回归。 | 已修；`test_intent_routing.py` 通过，20 条路由用例符合预期。 |
| S-205 | 第 6 步后产品层没有本地 owner 主体；用 SYSTEM `RequestContext` 创建默认路由 Workflow 时 `validate_grant_change` 报 `This principal cannot grant permissions`。 | 手册 4.6 要求的隐藏本地服务主体尚未创建；`ProductWebChatService` 最初用 SYSTEM 主体调用 LangBot 服务。 | `ProductWebChatService.ensure_local_owner()` 首次启动查找工作区 owner；没有时创建 `local-service@knowledgehub.invalid` 隐藏账号（随机密码只用于哈希后丢弃，不落日志/配置/证据）并绑定为 owner；产品请求统一用 ACCOUNT owner `RequestContext`。 | 已修；`tools/smoke_webchat.py` 真实 boot 创建 owner 并成功创建路由 Workflow；密码/令牌未打印。 |
| S-206 | 第 7 步 Web 写作分支和默认路由 Workflow 的写作分支还没有真实默认写作 Workflow 可调；`writing_runner=None` 时返回 `writing_not_ready`，路由 Workflow 写作分支只回提示。微信 Bot 绑定/实发也尚未开始。 | 手册明确把默认写作 Workflow 归第 8 步、微信渠道接入归第 15 步；第 7 步只做入口、路由、SSE 映射和产品 operation。 | 第 8 步注入真实 `writing_runner` 并更新路由 Workflow 写作目标；第 15 步绑定微信 Bot 并跑真实收发。 | 第 8 步已接入真实默认写作 Workflow 与文件交付；微信实发仍归第 15 步。 |
| S-207 | 默认对话助手在无模型时已经创建（内置 Runner、提示词、默认工具不含 `doc_long_write`），但真实 DeepSeek 对话要等第 13 步导入模型后才能跑。 | 模型迁移归第 13 步；第 7 步只保证 Agent/Runner/提示词/工具/SSE 接线。 | 第 13 步导入 DeepSeek、设工作区默认模型并写回默认对话助手模型；第 8/16 步再跑真实对话验收。 | 按计划边界；第 7 步 chat 用替身验证 SSE，Runner/模型真实链路已在第 6 步 V4 通过。 |

### 第 7 步独立复验（F-1–F-8）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-208（F-1，high） | 原生 Runner 的 `message.delta.data.chunk.content` 是累计快照（含上一工具 turn 的 `visible_prefix`），产品层直接当增量发 `text_delta`；旧前端 `_raw += text` 会重复显示。 | 产品胶水层未做快照差分；原测试替身用真增量掩盖。 | 新增 `append_snapshot()`（KMP 最长前后缀）：只发新增后缀，短快照回退不回发，换 turn 用后缀重叠补新段；`message.completed`/result 做尾部对账；`run_end` 延后到文本/文件/usage 处理完再发。 | 已修；累计/回退/final-tail 回归通过；`smoke_webchat` `chat_joined_text_not_duplicated=true`。 |
| S-209（F-2，medium） | 默认路由 Workflow 的 `ensure` 创建的 product 会话 uuid 没有传给 chat 的 `call`，Agent RunJournal 把 transcript 写到平台 id，Web 看不到同一会话。 | Workflow `call` 没有会话作用域参数；路由图未传 ensure 结果。 | Workflow `call` 新增可选 `conversation_id`（graph/steps/execution input/run_agent），`run_agent` 在 `use_history=true` 时覆盖 envelope.conversation_id；路由图 chat 节点传 `{{ ensure.result.uuid }}`。 | 已修（第 15 步前即可用）；`smoke_webchat` 断言路由图 chat 节点绑定 `{{ ensure.result.uuid }}`；真微信绑定仍归第 15 步。 |
| S-210（F-3，medium） | chat 分支没有映射 `file` 事件；Host 工具登记的文件去向不可见。 | `debug_agent` 未返回 Host 工具文件；Query 未带 conversation_id；SSE 映射未消费文件。 | `build_execution_query` 将 `event.conversation_id` 写入 Query（HostToolLoader 据此登记到正确会话）；`debug_agent` 返回 `host_tool_files`；Web 在 `run_end` 前发 `file`（path/name/kind/artifact_id）。 | 已修；file 事件单测通过；文件下载 API `/api/chat/file` 仍归第 14/16 步（本步只保证事件与登记）。 |
| S-211（F-4，medium） | 同一 external_key 的首次并发消息会同时 insert 同一 uuid5，触发 IntegrityError；owner/路由 Workflow 首次并发有同类竞态。 | 查-无则 insert 非原子。 | `ensure` 捕获 IntegrityError 后重读并返回已存在行；`ensure_local_owner`/`ensure_route_workflow` 加进程内锁；初始账号竞态重读 owner/隐藏账号。 | 已修；冲突恢复单测通过；owner/路由 Workflow 二次 boot 复用通过。 |
| S-212（F-5，low） | Web 允许 100k 字，`debug_agent` 实际限制 20k；20k–100k 会走 SSE error 而不是前置 400。 | 两层长度上限不一致。 | `MAX_TEXT_LENGTH` 对齐 20k；HTTP `/api/chat/stream` 先返回 400；`stream_events` 同限。 | 已修；单测覆盖 20,001 字 400 与直调报错。 |
| S-213（F-6，low） | `create_session(session_id=...)` 查不到时忽略传入 id，实际换成新 uuid；与存储层“client-supplied id accepted”注释不符。 | 创建调用未把 session_id 传下去。 | 校验长度（≤255）后作为 `conversation_uuid` 传入 `ensure`；生产仍复用已有行。 | 已修；单测覆盖显式安全 id 与超长拒绝。 |
| S-214（F-7，low） | 按名称找到“知识中枢路由（默认）”即复用，不校验 graph/版本；第 8 步改图或同名旧图会静默沿用。 | 没有内置路由版本标识与图校验。 | 描述写入 `route=v1` 标记；复用时先核对标记，再 `validate_graph`；不一致明确报“由产品升级流程重建”。 | 已修；同一临时根连续两次真实 boot 均通过。 |
| S-215（F-8，low） | Runner 自己抛 `asyncio.CancelledError` 时任务只结束、无 error/run_end；前端可能悬挂。 | 产品层把所有 CancelledError 都当成消费端取消直接 re-raise。 | 用 `current_task().cancelling()` 区分：消费端取消继续 re-raise；Runner 主动取消转成 `error + run_end(error)`。 | 已修；Runner 主动 CancelledError 单测通过。 |
| S-216（F-1R，high） | 独立复验发现：工具轮前缀后最终回答带尾随换行时，`message.completed`/result 先用 `.strip()` 再与未 strip 的流式文本比对，KMP 得不到重叠，整段最终回答被重复发送。 | 尾部核对把空白处理规则与流式快照混用。 | 最终文本改为原始字符串参与比对，只用 `.strip()` 判断是否为空；`message.completed`、`run.completed.message`、`result.final_text` 三处统一。 | 已修；新增“工具前缀 + 尾随换行 + message.completed/result”回归用例。 |
| S-217（F-6R，low） | `create_session` 接受客户端显式 id；若该全局主键已属于其他 workspace，`ensure` 捕获 IntegrityError 后按本 workspace 重读为空并再次抛 IntegrityError，HTTP 返回 500。 | 冲突分支只处理“同 workspace 竞态”，未区分跨 workspace 主键占用。 | 冲突重读为空时转换成 `ProductConversationError('会话 id 已被其他工作区占用')`，HTTP 路由按 400 处理。 | 已修；新增跨 workspace 冲突单测。 |
| S-218 | 第 7 步对话助手的自动 Skill 注入目前只有 `skill_provider` 接口，Skill 资产未迁入；产品资料区未接；`/api/chat/file` 下载 API 未挂。 | Skill/模板迁入归第 9 步；资料/文件迁移归第 14 步；用户壳与下载路由归第 16 步。 | 第 9 步注入触发词命中的 Skill 正文；第 14 步接资料优先与文件下载；第 16 步挂用户壳。 | 按计划边界（不阻塞第 7 步）；7.4 的 Skill 注入/资料绑定在本步不声称完成。 |

## 第 8 步

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-219 | V5 首次真跑在 `prepare` 报「产品写作服务尚未初始化」，工作流在第一步中断。 | `ProductWebChatService` 创建了 `ProductWritingService`，但没有挂到 `ap.product_writing`，写作 operation 找不到服务。 | `ProductWebChatService.__init__` 设置 `ap.product_writing = self.writing`；operation 通过该入口取服务。 | 已修；V5 pass/fail 真跑均进入 `prepare` 并走完 5 角色。 |
| S-220 | `product.writing.pack.pass/fail` 在 workflow 中报 `Application operation failed`。 | `ProductWritingService.pack_case(..., *, success)` 的 `success` 是关键字专用；operation 只传 payload，调用即 `TypeError`，被 ApplicationAPI 包成 500。 | `pack_case` 允许 `success=None`，从 payload 的 `success` 读取；operation 照常传 payload。 | 已修；V5 pass 生成 4 个交付物、fail 生成 3 个未通过交付物。 |
| S-221 | 写作最终 `reply` 只支持 text/at/image/voice；文件交付事件无法真正发给 Web/渠道。 | 第 8 步要求新增 `{type:file, artifact_id}`，`workflow/steps.py` 未实现；Web 端也没有把 `File` 转 SSE。 | `steps.py` 的 `reply`/`send` 增加 file 部件：按 artifact 取 ProductFileService 记录，构造 `File(id/name/size/path)`；产品写作 `reply_sender` 将其转 `file` SSE。 | 已修；V5 文件事件和交付物登记通过；真实 ArtifactService/下载 API 仍归第 14/16 步。 |
| S-222 | V5 真实模型运行到 60 秒左右被截断：SSE 无 `run_end`、无 `error`，只留下半截 `role_progress`。 | Quart 默认 `RESPONSE_TIMEOUT=60` 秒，整条流式响应超时后被 ASGI 取消；原有聊天流也有同样的长任务风险。 | `ProductWebChatService` 的 `/api/chat/stream` 返回 `Response` 后设置 `response.timeout=None`，长写作/Agent 流不再被 60 秒整响超时截断。 | 已修；V5 两轮最长 95 秒仍正常结束并带 `run_end`。 |
| S-223 | 写作运行器内部 `CancelledError` 时 Web 流直接结束，没有 `error`/`run_end`，前端可能悬挂。 | 第 7 步 S-215 只修了 chat 分支；writing 分支仍把内部取消当消费端取消直接 re-raise。 | 写作分支与 chat 同口径：`current_task().cancelling()` 区分消费端取消；内部取消转成 `ProductChatError`，再由事件循环补 `error + run_end`。 | 已修；代码与 chat 分支一致，V5 正常路径无回归。 |
| S-224 | 默认路由 Workflow 的写作分支仍是「第 8 步接入」占位提示；且已保存的 `route=v1` 图会在升级后被 fail-closed 挡住。 | 第 7 步按计划只放入口；第 8 步需要改图，但 marker 未升级。 | 路由 Workflow 升级为 `route=v2`，写作分支 `call` 真实默认写作 Workflow（`target_type=workflow, deliver=reply`）；`ensure_route_workflow` 对 `route=v1` 做受控原位升级，无标记/未知版本仍 fail-closed。 | 已修；`smoke_webchat` v2 回归通过；真实路由图写作分支指向写作 Workflow。 |
| S-225 | 角色模型在编辑器/接口里显示为空；且默认模型注入会把每个角色已有模型覆盖成同一个。 | `_set_role_models` 每次把全部角色写成 default；只做了内存 ad-hoc 图，没有写回流程。 | 默认运行只补缺失模型并写回流程，已单独配置的角色模型保留；请求的 `writing_model_uuid` 仅本次覆盖全部角色，不改存储。 | 已修；V5 实跑后 5 个角色接口均显示实际默认模型；单测覆盖结构。 |
| S-226 | 手册第 8.4 的强制自检模型调用没有真正发生：`kb_core.model_port` 为空，`audit(use_llm=True)` 静默退回确定性结果。 | 模型桥接原计划第 13 步；第 8 步只做了确定性核查表。 | `selfcheck` 除确定性 `audit()` 外，使用本次写作模型直接调用 LangBot `capabilities.invoke_llm` 补「应写而未写」判据；失败才退回确定性结果；模型 UUID 随 prepare 的 case 保存。 | 已修；V5 真实模型调用至少 5 次（4 角色 + 自检），两轮时 10 次；`model_checked` 与核查表进入后续角色。 |
| S-227 | 写作 V5 通过稿多次因 `【小节】` 内部标记和「每条一件事」审稿口径被判失败；失败与真实模型输出有关，但流程未向审稿角色说明「小节是交付前清理标记」。 | 旧 draft/pack 用 `【小节】` 作章节分隔；新 reviewer 提示词没有声明它的预处理性质；任务对纯格式项过严时会被判 fail。 | 审稿三类提示词增加：`【小节】` 由产品打包阶段清理，不得因此判 fail（最多 warn）；只以任务/文种配置/素材明确要求为依据；V5 任务明确工作要求的报送对象、时限和方式。 | 已修；V5 通过稿最终 `all_pass=true` 且失败稿仍 `all_pass=false`。 |
| S-228 | `smoke_writing` 的 `real_model_called` 阈值按 5 次写，第一轮直通只有 4 次角色调用会误报失败；加入自检模型补检后实际为 5 次。 | 检查项把「轮数不确定」写成固定调用数。 | 阈值按「4 角色 + 1 次自检模型补检 = 5 次」；第二轮进入修订时为 10 次；失败稿路径同样至少 5 次。 | 已修；V5 pass/fail 检查项全绿。 |
| S-229 | profile 的 `max_rounds=1` 仍会进入 revise；手册只允许最多两轮，但允许流程配置更小的有界轮数。 | 流程固定按「未通过 → revise」走，gate 结果没有 `should_revise`，条件也没有直接失败分支。 | `gate_final` 输出 `can_revise/should_revise`（第一轮且 profile `max_rounds>=2` 才为真）；路由条件 `round1_pass.fail` 直接到 `pack_fail`。 | 已修；新增 max_rounds=1 单测，`should_revise=false`。 |
| S-230 | 写作 case 目录多套了一层 `product`：prod 的 `LANGBOT_DATA_ROOT` 已是 `data/product`，实际会落到 `data/product/product/writing/cases`。 | 路径按 dev 根的相对位置硬拼了 `product`。 | case 根改为 `<LANGBOT_DATA_ROOT>/writing/cases`；dev/prod 都由数据根决定，不再重复拼接。 | 已修；V5 重新按新路径查找 case 通过；测试用显式临时根。 |
| S-231 | `reply`/`send` 的 file 部件在 V5 失败路径报 `No module named 'langbot.product'`。 | `steps.py` 写成 `from ...product.files`（三个点跳到 `langbot`），实际应为 `from ..product.files`。 | 改为 `from ..product.files import ProductFileService`。 | 已修；V5 fail 的 `reply_fail` 三个文件全部发出并登记。 |

### 第 8 步独立复核（F-1–F-10）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-232（F-1，high） | 路由 Workflow 写作分支只传 text；子写作 Workflow 的 case/产物不绑产品会话，自检模型补检因 model_uuid 为空被跳过。 | `call` 没有把 conversation_id 传给 workflow 子流程；prepare 依赖 trigger.payload。 | workflow `call` 支持透传 `conversation_id`；路由写作节点传 `{{ ensure.result.uuid }}`；prepare 的 conversation_id 用 `trigger.payload.conversation_id or trigger.chat_id`，model_uuid 缺省回退工作区默认模型/存储图模型。 | 已修；`tools/smoke_writing_route.py` 真跑：自检模型调用发生、case.conversation_id 与产物 conversation_id 均等于路由 ensure 的产品会话。 |
| S-233（F-2，high） | 审查 `{"foo":1}` / `{"issues":"none"}` 返回 pass；终审 `{"verdict":"pass","items":"none"}` 也被包装通过，缺证据不 fail-open。 | `_issue_rows`/`_final_rows` 对缺字段/错类型返回空数组，门禁只判断 JSON 能否解析。 | 审查严格校验 `issues` 为数组、项为对象；终审严格校验 `items` 为数组且非空、每项有 name/verdict、总 verdict 合法；缺字段/错类型记 `parse_error` 并加 blocking fail。 | 已修；新增缺失数组回归用例，`gate_review_case`/`gate_final_case` 均失败。 |
| S-234（F-3，high） | `pack.pass` 把运行记录写到旧知识数据根 `KB_DATA_ROOT/writing_v2/runs`，V5 在 dev KB 根落了 6 个 run json。 | `kb_core.writing.pack.pack()` 的 `RUN_ROOT` 固定读 `KB_DATA_ROOT`，产品层直接调用未重定向。 | `pack()` 新增 `run_root` 参数；产品传 `LANGBOT_DATA_ROOT/writing/runs`（case 根父目录的 runs）；清理本轮 dev KB 根的 6 个测试记录；V5 新增 `kb_data_root_untouched` 断言。 | 已修；V5 pass/fail/route 均 `kb_data_root_new_files=[]`。 |
| S-235（F-4，medium） | `pack_fail` 无论失败在哪一步都写「终审未通过」，draft_short 没有 finals 也声称终审。 | 失败报告固定文案，没有按 case.finals/reviews/gates 判断阶段。 | `_pack_fail` 按实际阶段输出起草<200/初审详审/终审/流程门禁；无 finals 不提终审；摘要、未通过稿头、`failure_stage` 同步。 | 已修；draft_short 与「终审过但初审/详审失败」两种用例分别断言不提终审/写明初审详审；route 用例按实际终审阶段写「终审未通过」。 |
| S-236（F-5，medium） | 起草门禁 warns 被丢弃；修订后旧 gate_failed/missing_sections 仍残留进待确认清单。 | `gate_draft` 只存 reasons；`collect_revision` 只改 text/sections；`pack._pending_md` 不读 warns。 | 持久化 `gate_warns`；`pack._pending_md` 增加「起草门禁警告」；修订时清旧 gate 状态；第二轮新增 `gate_draft2` 重算；补 warns/修订清理用例。 | 已修；单元测试覆盖 warning 落盘、修订后清理。 |
| S-237（F-6，medium） | 第二轮初审输入仍用第一轮 `gate_draft` 摘要，修订后可能拿旧「缺章节」误导。 | 流程图第二轮只跑 selfcheck2，没有第二轮起草门禁。 | 新增 `gate_draft2`（selfcheck2 之后、review_initial2 之前）；第二轮初审输入改用 `gate_draft2.result.summary` 与 selfcheck2 正文。 | 已修；图结构测试断言第二轮引用 gate_draft2；V5 fail 执行含 gate_draft2。 |
| S-238（F-7，medium） | 交付缺「历史版本/修订留痕」，手册 8.4 要求历史版本一起交付。 | 只交付 docx/核查表/待确认/素材索引；case 未保存第一轮正文。 | case 保存 `draft_history`（每轮正文）；`pack.pass` 生成 `修订历史.md`（两轮正文 + changes）并登记；`reply_pass` 发第 5 个文件。 | 已修；V5 pass 交付 5 件，含 `修订历史.md`。 |
| S-239（F-8，medium） | 运行/Agent 超时只读环境变量，未接 `product.workspace.*` 设置。 | 第 8 步尚无 `product_settings` 字段归属层（第 12B 步）。 | 默认 3600/上限 7200、Agent 默认 1800/上限 7200 已实现；当前以 `KB_WORKFLOW_RUN_TIMEOUT_SECONDS`/`KB_WORKFLOW_AGENT_TIMEOUT_SECONDS` 与角色 API `timeout_seconds` 生效；在 HANDOFF 与证据 README 登记为第 12B/17B 前偏差。 | 按计划边界；第 12B 接 product_settings 字段与设置页。 |
| S-240（F-9，medium） | 默认写作 Workflow 复用只校验 marker/语法，删 selfcheck/gate 改边仍会被复用，强制门禁可绕过。 | 没有固定骨架校验。 | 新增 `validate_writing_skeleton`：精确校验 30 个固定节点、operation id、8 个角色、collect/no-history、32 条固定边；ensure/运行/角色更新前都校验，缺/改即 fail-closed。 | 首轮修复；参数/工具冻结残余见 S-242（F-11）。 |
| S-241（F-10，low） | 复核时 handoff 引用的 review.md 不存在；V5 证据生成于前述修复前；缺超时/取消/路由写作测试。 | 本轮修复与证据更新不同步。 | 重跑 V5 pass/fail/route 与 step7 回归、刷新 check.txt；补路由 writing 冒烟、CancelledError、run_seconds 测试；本文件与 review.md 记录复核结论。 | 已修；证据刷新后在 `docs/evidence/step-8/`，复核见 `review.md`。 |
| S-242（F-11，medium） | 第二轮复核发现固定骨架只校验节点/边/角色/operation，仍未冻结 operation params、condition rules、agent input、allowed_tools；实测把 `gate_final2.params.round` 改 1、把 `draft.agent.allowed_tools` 改 `['doc_write']` 仍通过。 | 固定骨架校验没有覆盖节点配置；角色工具安全边界只靠角色 API，Workflow API 可绕过。 | 归一化后与 `build_writing_graph()` 对比（只放行角色 instructions/runner prompt/model/只读 allowed_tools/timeout）；校验 allowed_tools ⊆ ROLE_ALLOWED_TOOLS、平台/写操作工具为空、内置 Runner、timeout 60..7200；新增两条拒绝负例。 | 已修；复核实测两种改法均被 `ProductWritingError` 拒绝，合法 prompt/model/doc_read/timeout 改动通过。 |

## 第 9 步

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-243 | 仅把 Skill 文件迁入 `builtin` 时，`kb_core.skills.all_skills()` 只看到 11 个内置 Skill，`capital-21c` 不在；新 frontmatter 的 `triggers`/`display_name`/`legacy_id` 读不出。 | `kb_core.skills.skill_dirs()` 仍只扫旧 `KB_BUILTIN_SKILLS_DIR` 与 `KB_AGENT_HOME/skills`，未包含 `KB_USER_SKILLS_DIR`；frontmatter 用逐行解析，读不了 YAML 列表和 `display_name`。 | 纳入 `KB_USER_SKILLS_DIR`；frontmatter 优先 YAML 解析并保留旧逐行兜底；`name` 优先显示 `display_name`，保留 `legacy_id`/`aliases`；资源读取支持运行时快照。 | 已修；直接文件源读 12 个、触发词与旧 id 别名生效；`tests/legacy/test_skills.py` 与第 9 步测试通过。 |
| S-244 | 产品启动先由 `SkillManager` 加载 0 个 Skill，随后 `ProductSkillService` 才发布 12 个；设置页/运行时缓存仍是 0，需重启。 | 种子发布放在产品 Web 服务启动阶段，晚于 `SkillManager.initialize()`。 | 种子发布成功后调用 `ap.skill_mgr.reload_skills(context)` 刷新缓存；发布失败只记 warning，不阻断基础对话。 | 已修；首次全新根 boot 日志 `Loaded 12 skills`，`skill_manager_12=true`。 |
| S-245 | 管理端保存 Skill 新版本时，`base_revision` 被同时放入 payload 与关键字参数，可能被写入 Skill metadata。 | 直接照搬了 store 调用；`SkillService.update_skill` 会先 pop，本模块没有。 | `ProductSkillService.update_skill` 的 payload 不再包含 `base_revision`，只作为关键字参数传给 `SkillRepository`；`catalog` 按 revision 失效。 | 已修；新 revision 与旧快照并存用例通过，旧运行仍用旧正文。 |

### 第 9 步独立复核（S9-V1–V6）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-246（S9-V1，high） | 写作 Workflow 角色 Agent 的 `skill_load` 没有 `_product_skill_catalog`，编辑仓库后角色工具仍读 builtin；旧运行快照也不成立。 | `ProductWritingService.run` 没把 prepare 的 catalog 交给 `WorkflowRuntime`；`workflow.agents.run_agent` 构造新 query 时只传 `_execution_context`。 | `WorkflowRuntime` 新增 `skill_catalog`/`skill_prompt_injected`；写作 run 在启动时绑定预加载 catalog；`workflow.agents.run_agent` 透传 `_product_skill_catalog`；`orchestrator` 把它写入 query；Host 工具无 snapshot 时回退产品 `cached_catalog`。 | 已修；`test_writing_run_attaches_skill_catalog_and_skips_agent_reinjection`、`test_run_agent_injects_skill_prompt_and_catalog` 通过。 |
| S-247（S9-V2，high） | 模型收到 `<available_skills>` 并被告知调用 `activate`，但 chat 默认工具和写作角色允许/已知工具都没有 `activate`；模型被要求调用不存在的工具。 | 第 9 步只挂载 Skill 仓库，未把 LangBot 原生 Skill 工具链纳入产品默认工具白名单。 | 默认对话工具加入 `activate`；`ROLE_ALLOWED_TOOLS`/`ROLE_TOOL_NAMES` 也纳入 `activate`，按角色 `tools` 控制；补 chat/角色/工具目录检查。 | 已修；`smoke_skills` 的 `chat_activate_allowed`、`role_activate_allowed`、`activate_tool_present`、`chat_config_activate` 均 true。 |
| S-248（S9-V3，medium） | 渠道对话的 route Workflow 直接 `call` Agent，不经过 Web 的 `_skill_context`；无确定性注入，也无 catalog 快照。 | Skill 注入只接在 Web `/api/chat/stream` 与写作 prepare；route/平台 Agent 走通用 `workflow.agents.run_agent`。 | 在 `run_agent` 入口做产品 Skill 预加载：无技能命中时也仅透传 catalog；命中时把注入块追加为 system prompt，并把 catalog 交给 query。写作 runtime 已注入时用 flag 避免重复拼接。 | 已修；`test_run_agent_injects_skill_prompt_and_catalog` 覆盖；写作 runtime flag 用例覆盖不重复注入。 |
| S-249（S9-V4，medium） | 证据目录缺 `runtime.json`；V5 的 case 摘要不含 `skills`/`brief`，无法从证据核对 gongwen 注入。 | `smoke_skills.py` 先 `chdir` 再按相对路径写 `--out`，文件写进临时根后被清理；`smoke_writing` 只截取 case 的旧字段。 | `smoke_skills.py` 在 chdir 前解析输出路径；`prepare_case` 记录 `skill_injection`；`smoke_writing` 输出 `case.skills` 与 `skill_injection`；重跑 runtime、V5 pass/fail 并更新 README/HANDOFF。 | 已修；`runtime.json` 存在且 23 项全 true；V5 两版 `case.skills=[gongwen]`、`brief_has_skill=true`。 |
| S-250（S9-V5，medium） | `src/kb_core/skills.py` 标为 extractor 生成，但重跑 extractor 会抹掉 `using_catalog`、用户 Skill 目录、新 frontmatter 与运行时章节读取。 | 第 9 步直接改了生成文件，`scripts/extract_kb_core.py` 只有第 5 步后处理。 | 新增 `postprocess_step9_skills`：补运行时 snapshot、用户目录、YAML/display_name/legacy_id/aliases、运行时资源读取；重抽后与工作树 diff 为空（`extract-check.txt`）。 | 已修；`scripts/extract_kb_core.py --target /tmp/kb9-extract3` 输出 54 文件，`diff -u` exit 0。 |
| S-251（S9-V6，low） | 第 9 步测试只手工把 catalog 传给 HostToolLoader、桩掉 `debug_agent`，8 项全绿却漏掉写作角色/route/activate 问题。 | 测试覆盖停在组件函数，没有走 `WorkflowRuntime -> run_agent -> adapter_context` 与默认工具白名单。 | 补 4 项：写作 runtime 绑定 catalog 且跳过重复注入；`run_agent` 注入 prompt/catalog；activate 在 chat 与角色允许列；证据 `case.skills/skill_injection`。 | 已修；`tests/product/test_skills.py` 共 11 项，全量 627+53 通过。 |

## 第 10 步

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-252 | 删除 LangBot RAG 后，LocalAgent manifest/config、Pipeline `configure_local_agent`、产品对话/写作构造和提交的 `builtin/workflows/writing.json` 仍会写入空 `knowledge-bases`（历史 Runner 还带 `retrieval-top-k`/`rerank-*`），旧 Chat 迁移会把已清退字段带入新 Runner。 | 第 6/8/9 步为兼容旧 RAG 在多个构造点保留了空字段；第 10 步只删引擎，没有同步这些写入口。 | LocalAgent manifest 删除 `knowledge-bases`/`retrieval-top-k`/`rerank-model`/`rerank-top-k` 及对应权限；`configure_local_agent` 复制旧 Runner 设置后显式 pop 这 5 个字段；产品 chat/writing 不再写空字段；`builtin/workflows/writing.json` 全量去掉；新增回归测试。 | 已修；`test_native_runner_wiring.py` 与 `test_step10_retirement.py` 通过；第 10 步 smoke 显示 LocalAgent 无 RAG 字段。 |
| S-253 | 删除 `pkg/rag`/`pkg/vector`/知识库 controller 后，Plugin Runtime 的 vector/parser/knowledge 回调、NativeHostAPI 的 `retrieve_knowledge`/`invoke_rerank`、application 的 embedding/rerank 操作与 `/api/v1/provider/models/embedding`、`/rerank` 路由仍指向已删服务；只要被调用就会 AttributeError。 | 清退只做了主入口，未按依赖顺序收掉插件/Agent/旧 API 的调用面。 | 删除 connector/handler 的 RAG/parser 调用与 action 权限，删除 NativeHostAPI 的知识库/重排方法，删除 application 的 embedding/rerank 共享操作与文档、embedding/rerank 模型路由，保留 LLM 模型路由；`check_routes` 与 smoke 断言 embedding/rerank 路由不存在且 LLM 路由仍在。 | 已修；`check.sh` 610+53 passed；真实 boot `/api/v1/knowledge*` 404、路由表无 knowledge、embedding/rerank 模型路由已删。 |
| S-254 | 旧监控/遥测的 embedding 调用记录仍带 `knowledge_base_id`（含 `knowledgeBaseId` 过滤参数）；知识库入口既已清退，监控 API 继续暴露该字段会误导并留下死入口。 | 旧 `/api/v1/monitoring` 与 `MonitoringEmbeddingCall` 是 LangBot 上游功能，未随 RAG 一起收口。 | 请求参数、服务方法、导出字段与操作文档去掉 `knowledge_base_id`；保留旧 DB 列与实体作迁移历史；旧表/旧 API 的其余知识库残留登记在 `BRAND-EXTERNAL-LIST.md` 第 7 节。 | 已修；产品与 core boot 通过；`monitoring` 运行时不再接受/返回该字段。 |

### 第 10 步独立复验

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-255（F-1，low） | BRAND 第 7 节「第 11 步范围」只写了 `mcp.py`/`service_operations`/`declarative`，漏了 `core/app.py` 的 `mcp_service` 字段与 `build_app.py` 的 `MCPService` 构造两条接线，导致“命中全部属于上表”不成立。 | 允许残留登记按类别写，未按扫描命中补齐接线路径。 | 在 BRAND 第 7 节该行补入两处路径，并核对实际文件行号。 | 已修；复验确认 F-1 关闭。 |
| S-256（F-2，low） | 旧 `/api/v1/monitoring/embedding-calls` 路由、export embedding-calls 分支、`monitoring.embedding_calls`/`monitoring.export.embedding_calls` 操作与 operation doc 仍存在；虽未挂产品面，但清退说明不完整。 | 只删了 provider 模型路由，未清旧监控的 embedding 调用入口。 | 删除旧监控路由、导出分支、application 操作、operation doc 与 MCP declarative 映射；服务内部方法与旧表列登记为迁移历史。 | 已修；复验确认 F-2 关闭。 |
| S-257（F-3，low） | 旧 embedding/rerank 模型后端、`vdb` 配置、`assistant_disclosure` 旧助手死映射未登记；`maintenance._monitoring_counts` 也读旧表。 | 这些项不在 10.1 第 4 条扫描模式内，但属于“无产品入口的旧后端/旧 API”。 | BRAND 第 7 节新增「旧模型后端/配置」「旧助手文案/映射」两行，并把 `maintenance._monitoring_counts` 补入旧表行；不删这些非产品可达项。 | 已修；复验确认 F-3 关闭。 |
| S-258（F-4，low） | `test_g2_smoke`/`test_run_assembly`/`test_workspace_tools` 仍保留 `rag_mgr`/`knowledge_bases`/`knowledge-bases` 旧夹具，虽不影响测试但可能掩盖字段回流。 | 第 6/7 步测试夹具未随 RAG 清退更新。 | 删除旧夹具字段；非 RAG 上下文、工具授权、模型配置与 SSE 回归保留；复跑 61 项相关测试通过。 | 已修；复验确认 F-4 关闭。 |
| S-259（F-5，low） | `runtime.json` 生成时间早于最后一次源码修改 9 秒，证据与最终树不完全一致。 | 最后改 `build_app.py` 注释后未重跑 smoke。 | 在最后代码修改后重跑 `smoke_step10.py`、`check.sh`、`smoke_webchat.py`；证据时间戳晚于源码。 | 已修；复验确认 F-5 关闭。 |

**最终复验结论：pass**（无 blocker/high/medium；F-1–F-5 全部关闭）。复核记录见 `docs/evidence/step-10/review.md`。

## 第 11 步

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-260 | 删除 MCP 服务/加载器后，pipeline 扩展偏好、插件 handler、marketplace 的 MCP 安装、space-share 的 MCP 分享、云目录投影、system/extensions/plugins/llms.txt、旧操作审计与旧迁移仍引用 `mcp_service`/`mcp_tool_loader` 或保留 MCP 入口，调用即 AttributeError 或死入口。 | 第 11 步只删主文件，未按依赖顺序收掉所有调用面与旧 HTTP 入口。 | 删除 `pkg/api/mcp/**`、`api/http/service/mcp.py`、`resources/mcp.py`、`mcp*.py` 与 `loaders/constants.py`；`HTTPController` 去 `MCPMount`，`Application`/`build_app` 去 `mcp_service`，`ToolManager` 去 `mcp_tool_loader`；清理 Pipeline/Runner/插件/应用操作/文档/旧 HTTP 组/审计/迁移/space-share/云投影中的 MCP 调用或入口；`workflow_usage` 的 tool source 去掉 `mcp`。 | 已修；`./scripts/check.sh` 619+53 passed；`smoke_step11` 13/13；真实 boot `/mcp` 与 `/api/v1/mcp/*` 全 404、`mcp_service`/`mcp_tool_loader`/`mcp_mount` 均未构造。 |
| S-261 | 旧插件 manifest 仍可能声明 `mcp` capability；若直接按能力表索引会在安装/授权/描述路径 KeyError，或让旧授权继续生效。 | SDK `PluginPermissions` 仍接受 `mcp` 字面量，但本 fork 已移除该能力。 | `expand_declaration` 用 `_known_capabilities` 过滤已下线能力；`installation_context` 用 `CAPABILITY_PERMISSIONS.get()`；`list_tools` 只认 `plugin_tools`/`sandbox`；`validate_grant_change` 拒绝新增 `mcp`。 | 已修；实测 `['mcp','sandbox'] → ['sandbox']`，无 KeyError；旧 grant 不再授予。 |
| S-262 | 旧 Pipeline/Runner 配置仍带 `mcp-resources`/`mcp-resource-agent-read-enabled`/`mcp_servers`/`mcp_resources`/`enable_all_mcp_servers`；扩展偏好原样保留这些键，legacy Agent 迁移还会重新写入。 | 只删读取方，没有清写入方与迁移兼容。 | `extension_preferences` 显式 pop retired MCP 键；Pipeline 默认偏好、实体默认值、产品配置生成去掉 MCP；`legacy_config_migration` 删除 MCP 字段与 `_assemble` 写入；`pipeline_migration` 迁移时 pop 旧 MCP Runner 字段；插件 capability 过滤。 | 已修；第 11 步回归 9 项通过；真实 boot LocalAgent 配置与实例配置均无 MCP。 |
| S-263（复核 F-1/F-2，medium/low） | `templates/config.yaml` 仍保留生效的 `mcp:` 段与 MCP 注释，且会播种为新 `data/config.yaml`；9 个语言包各留 3 个 MCP key。 | 只按代码入口清理，漏了模板默认配置与 i18n 文案。 | 删除模板 `mcp:` 段及全部 MCP 文案；删除 9×3 个语言包 key（27 个，JSON 全部可解析）；`smoke_step11` 增加 `instance_config_no_mcp`，回归测试增加模板/语言包 0 MCP 断言。 | 已修；模板与语言包 `grep -i mcp` 均 0；真实 boot 实例配置无 `mcp`。 |
| S-264（复核 F-3/F-4，low） | BRAND 第 8 节与 `mcp-scan.txt` 的计数未区分 `.py` 与非 `.py` 文档，`assistant_skill_catalog`/`localagent` 的残留表述不准确；复核记录 `review.md` 缺失。 | 分类只统计了 `.py`，且复核结论尚未落盘。 | 计数改为 `.py` 109 行、全文件 433 行：assistant_skill_catalog 309 行/109 文件、localagent 全文件 24 行；补 `mcp-scan` 的“迁移兼容/第三方 9”分项；补写 `docs/evidence/step-11/review.md` 并更新 README。 | 已修；复核专员重新归类与当前树一致，最终 verdict = pass。 |

**第 11 步独立复核结论：pass**（首轮 1 medium + 2 low 全部关闭）。详见 `docs/evidence/step-11/review.md`。

## 第 12 步（含 12B）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-265 | 删除 `pkg/cloud`/`pkg/survey`/旧 HTTP 组后，`Application`/`BuildAppStage`/`api/application`/`alerts`/`user`/`plugin`/`box` 仍引用 cloud/space 对象；旧 `/api/v1`、`/llms.txt`、`/mcp`、`/admin` 仍被注册，且 `space-chat-completions` 云端 provider 仍会被播种。 | 第 10/11 步只清 RAG/MCP；云/遥测/市场/旧控制面整体留到第 12 步。 | 删除旧 HTTP 控制组与 `space.py`/`space_share.py`/`assistant_skill_catalog`/`marketplace_upgrade.py`/`box/admission.py`/云端 requester；`Application`/`BuildAppStage` 不再构造 Space/Cloud/Survey/遥测；`LocalDeployment` 替代云 bootstrap；旧市场操作不注册、旧 `space_service` 调用点全部清除；云 provider 播种与 Space 模型同步删除。 | 已修；真实 boot `smoke_step12` 38 项全 true，`/api/v1/*`、`/mcp`、`/admin`、`/llms.txt` 均 404，26 个 Host 工具仍在。 |
| S-266 | 渠道卡片/模板/旧助手文档仍大量出现 `langbot.app`/`space.langbot.app`/`api.langbot.cloud`，`templates/config.yaml` 仍有 `cloud:` 段与云端默认地址。 | 清退按代码模块做，未同步扫描模板、平台 manifest、帮助目录与旧 UI 文案。 | 删除 33 个平台 `help_links` 与 1 个 `docs` 块；删除 `assistant_skill_catalog`；清 `templates/config.yaml` 的 `cloud:` 段、Space/市场默认地址；清 AI 卡/嵌入组件/邀请邮件/OpenRouter 署名/旧入口横幅等品牌文案；`check_no_cloud.py` 扫描范围扩到全部 `src/`+`gateway`。 | 已修；域名扫描 `src gateway` = 0 行；`check_no_cloud.py` 1155 文件通过；`smoke_step12` 品牌/安全默认断言通过。 |
| S-267 | 产品运行配置仍按 cwd 读取相对 `data/config.yaml`，模板的 SQLite 路径也是相对 `data/langbot.db`；生产从 `rag-stack` 启动会读到旧 0.0.109 配置/旧库，违反 `LANGBOT_DATA_ROOT` 新数据根隔离。 | 上游 `LoadConfigStage`/`files.py`/`alembic_runner` 假定 cwd 就是数据根；产品数据根（`data/product`）比旧根深一层。 | `LoadConfigStage` 在加载前调用 `write_generated_config()` 并读 `$LANGBOT_DATA_ROOT/config.yaml`；生成器把 `database.sqlite.path` 与 `skills.root` 固定到数据根；`files.generate_files()` 与 `alembic_runner` CLI 同步改数据根；`config.yaml` 启动即覆盖。 | 已修；12B 测试断言 DB/skills 路径在临时数据根；`smoke_step12` 手改 `api.host`/`space.disable_telemetry`/`plugin.enable_marketplace` 后下一次设置写回被覆盖。 |
| S-268 | `config.yaml` 每次生成只从模板/安全默认重建，会丢弃 `system.instance_id`/`recovery_key`/`jwt.secret`，导致启动时换密钥、旧会话/恢复码失效。 | 生成器初版没区分“生成默认”与“必须保留的实例身份”。 | 生成器读取旧文件并保留 `system.instance_id`、`recovery_key`、`jwt.secret`；`edition` 按模板/环境重新生成、不继承旧值；环境覆盖在身份保留之后应用，显式 env 仍优先；`BuildAppStage` 启动末记录最终 `generated_config_sha256`。 | 已修；`test_generated_config_overwrites_manual_edits_and_keeps_identity` 通过；真实 boot meta 有 `generated_config_sha256`/`field_ownership_version`。 |
| S-269 | 旧 worker 投影每次重写 `models.json` 都会换随机 nonce 且 `updatedAt` 用当前时间，导致同一模型设置生成不同哈希，`product_schema_meta` 无法作为可重复指纹。 | 直接照抄旧随机 nonce 加密，且未从产品库取稳定更新时间。 | `apiKeyEnc` 改为旧格式兼容的确定性 nonce（`HMAC(secret, 固定域+明文)`），旧 worker 解密不变；`updatedAt` 取 `model_providers`/`llm_models` 的 `max(updated_at)`；重跑优先复用已有密文。 | 已修；`test_legacy_projection_roundtrip_and_hash` 两次投影哈希一致，手工改投影后被覆盖；`product_schema_meta` 记录 4 个投影键。 |
| S-270 | 第 10/11 步 smoke 断言 `/api/v1/provider/models/llm` 路由存在、`/llms.txt` 200；第 12 步按 G4 下线旧 `/api/v1` 后，旧证据脚本会假失败。 | 旧步骤的“保留 LangBot LLM 路由/文档入口”合同已被第 12 步“旧 `/api/v1` 产品入口不可达”替换。 | `smoke_step10` 改为服务层断言 `llm_model_service`/`model_mgr` 仍在；`smoke_step11` 改为断言 `/llms.txt` 404；不弱化 RAG/MCP 清退项，新增 `test_step12_retirement.py` 锁旧路由不可达。 | 已修；`smoke_step10` 10/10、`smoke_step11` 13/13、`check_routes` 通过。 |
| S-271（12B 复核 F-1，medium） | 旧 worker 投影的默认模型取错：`workspace_metadata.starred_llm_model` 存的是模型 UUID，投影代码却拿它与模型名称比较，永远回退到第一个模型；双模型配置下 `system.ai.model` 与工作区默认不一致。 | 误把 `get_starred_model` 当成名称；单模型测试的 `'m1'` 恰好同时是 UUID 与唯一名称，掩盖了问题。 | 用 `starred` 在 `llm_models` 行里查 UUID 对应的 name，再兼容名称/回退首个；测试改为两个模型 UUID、默认指向第二个 `deepseek-reasoner`，并断言 `models.json`/`system.ai.model`/`product_schema_meta` 一致。 | 已修；`test_legacy_projection_roundtrip_and_hash` 通过，双模型默认正确。 |
| S-272（12B 复核 F-2，low） | FIELD-OWNERSHIP 4.1 与 ISSUES S-268 声称生成器保留 `system.edition`，实现只保留 `instance_id/recovery_key/jwt.secret`，文档与代码不一致。 | 文档按早期设想写“保留 edition”，实现为避免继承云端 edition 主动不保留。 | 统一为不继承旧 `system.edition`，按模板/环境（community）生成；FIELD-OWNERSHIP 4.1 与 S-268 同步更正。 | 已修；文档与 `_identity` 实际字段一致。 |
| S-273（12B 复核 F-3，medium） | cwd 与 `LANGBOT_DATA_ROOT` 不同时（生产 cwd=rag-stack、数据根=rag-stack/data/product），`labels/instance_id.json`、`metadata/sensitive-words.json` 仍写旧 `base/data`，日志写旧 `base/data/logs`，本地存储/媒体缓存/维护扫描/默认 SQLite 路径仍按相对 `data/`。旧测试把 cwd 与数据根设为同一层，掩盖了隔离问题。 | 第 12B 只改了 config/DB 路径；上游 `LoadConfigStage`、`bootutils/log.py`、`storage/localstorage.py`、`storage/media.py`、`api/http/service/maintenance.py`、SQLite/Alembic 默认值仍假定 cwd=data 根。 | 上述全部改走 `paths.get_data_path(...)`；`write_generated_config` 在数据根创建 labels/metadata/logs/storage/temp/skills；新增 `tools/smoke_step12_data_root.py`（cwd=base、数据根=base/data/product）与 `tests/product/test_step12_data_root.py`；`instance_id.json`、敏感词、日志、DB 均在数据根，旧 base/data 无文件。 | 已修；数据根 smoke 10/10（`data-root.json`），专项 15 passed，check.sh 634+53。 |
| S-274（12B 复核 F-1，low） | 观察脚本只用 `shutil.rmtree(ignore_errors=True)` 清理临时根，skill store 的只读文件删不净；8 个旧 `/tmp/kb-next-step12-observe-*` 残留，outbound.json 还记录临时根绝对路径。 | 临时根里有 0600/只读目录，普通 rmtree 失败被忽略。 | 改为递归补写权限后删除（`_force_remove`），清理全部旧观察根；结果 JSON 不再输出 root 字段。 | 已修；`/tmp` 旧根 0 个；观察脚本保留清理逻辑。 |
| S-275（12B 复核 F-2，low） | BRAND 第 9 节写 `disable_telemetry` 4 行，实际为 5 行（generator 两个安全默认 + 3 处本地判断/说明）；brand-scan/check-no-cloud/check-routes 证据时间戳早于最后源码。 | 文档计数未随 `enforce_safe_baseline` 更新；扫描证据在最后修复前生成。 | BRAND 改 5 行；重新生成 brand-scan、check-no-cloud、check-routes、runtime、check、settings-tests、data-root 证据到最终冻结快照。 | 已修；最终扫描 5 行、域名 0、1155 文件、13 路由。 |

## 第 13 步（模型体系）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-276 | 第 13 步开始前没有 `scripts/migrate_legacy.py`，旧 `models.json` 的 DeepSeek provider/密钥无法迁入产品模型表；模型/provider 变更也不会触发旧 worker 投影。 | 第 12B 只交付了单向投影脚本，没有首次迁移入口与模型写入回调。 | 新增 `migrate_legacy.py models`（旧密钥进程内解密、幂等创建 provider/模型、设工作区默认、绑定空目标、投影）；在 `ProviderService`/`LLMModelService` 写入后触发 `ProductModelSync.after_change`，空设置拒绝覆盖并保留上一次有效投影。 | 已修；`smoke_step13` 迁移两次幂等，29/29；投影哈希落 `product_schema_meta`。 |
| S-277 | 对话页传的 `model_uuid` 被 `stream_events` 丢弃，会话级模型覆盖未生效；对话 Agent 模型为空时也没有工作区默认兜底。 | 第 7 步只做了会话存储字段，第 13 步前未接请求级 Runner 模型覆盖；`debug_agent` 只按 Agent 配置跑。 | `stream_events`/`/api/chat/models` 读写 `product_conversations.model_uuid`；`debug_agent` 增加 `model_uuid` 请求级参数，按 `runner_config` 的模型选择器覆盖 primary（保留 fallback/reasoning），空 primary 时取工作区默认；不写回 Agent/角色。 | 已修；真实 chat SSE 用第二个模型，实际 provider 调用命中第二个 UUID，默认/助手/写作角色未变。 |
| S-278 | 迁移前 boot 已创建默认对话助手和写作 Workflow，角色/助手模型选择器为空；导入模型后仍为空，界面与运行会“有模型但没绑定”。 | 第 8 步的 `ensure_workflow` 在模型为空时创建了空选择器，之后只填一次；聊天 Agent 创建时也无模型。 | `ProductModelService.bind_unset_targets()` 只填空选择器（对话助手 + 写作全部角色），保留已有显式模型；迁移脚本与 `smoke_step13` 均验证绑定；写作 `apply_default_model_to_unset_roles` 独立可复跑。 | 已修；导入后对话助手 primary 与 5 个角色均指向导入模型；后续改角色不再覆盖。 |
| S-279 | LangBot `model_providers.api_keys` 原样明文存 SQLite；迁移真实密钥后“LangBot 加密存储”不成立。 | 上游 OSS 模型表没有字段级加密；项目此前只保证日志/响应不打印。 | 新增 `workspace_secret.py`，用实例 JWT secret + workspace UUID 的 HKDF/Fernet 加密为 `wsec:v1:`；按 provider/model 服务写入时加密、读取与模型加载时解密，旧明文兼容；旧 worker 投影读取产品库时先解密，再用旧 `enc:v1:` 写投影。 | 已修；`smoke_step13` 直接读临时 `langbot.db` 断言明文不在库中、`wsec:v1:` 存在；投影仍可用旧方案解密且与产品明文一致。 |
| S-280 | `kb_core` 的同步 `model_port` 没有产品注入，`qa`/`doc_long_write` 等同步调用没有可用模型桥；旧 `extra.thinking` 也没有映射到 LangBot 推理档位。 | 第 13 步前只有 `ScriptedPort` 测试替身；知识线程池与 Agent 事件循环之间缺同步桥。 | 新增 `LangBotModelBridge`：工作线程用 `asyncio.run_coroutine_threadsafe` 回到 LangBot 循环；model_ref 支持空（工作区默认）、UUID、模型名、provider 别名；`thinking`/`reasoning_config` 映射推理档位，不可映射告警并按默认；单次调用超时 + 重试；在 `BuildAppStage` 注入 `kb_core.model_port`。 | 已修；真实 `deepseek-v4-flash` 经 `kb_core.model_port.chat` 返回非空（约 0.97s）；超时、重试、映射单测 8 项通过。 |

**第 13 步验证：** `smoke_step13.py` 29/29；`tests/product/test_step13_models.py` 8 passed；全量 `check.sh` 642+53 passed；真实 DeepSeek 调用成功，未配置云网关。

### 第 13 步独立复核（7 项 low，已关闭）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-281 | 迁移遇到已存在同名 provider 时无条件报告 `key_set:true`；旧配置模型按 `models[0]` 取，未优先合同模型。 | 写迁移时按“已建即成功”，未校验 provider 密钥/地址；模型只取列表首项。 | 已有 provider 校验 requester/base_url/可解密密钥，缺失则补写、可 `--force-key`；输出 `key_set`/`key_matches_legacy`；模型优先 `deepseek-v4-flash`。 | 已修；smoke `migration_key_set_and_matches` 通过；单测 `test_migration_prefers_contract_model_over_old_order`。 |
| S-282 | 写作本次统一模型覆盖会丢掉角色原有 fallback/reasoning；`writing.run` 把请求 `model_uuid` 也当写作覆盖；webchat 对写作请求也写会话模型。 | `_set_role_models` 用 `{primary, fallbacks: [], reasoning: {}}` 重建；run 有 `or request.get('model_uuid')`；会话模型写入未按路由分支。 | 覆盖只改 primary，保留并去重 fallback、保留 reasoning；run 只认 `writing_model_uuid`；webchat 仅 `route.kind == 'chat'` 写会话模型。 | 已修；单测 `test_writing_run_ignores_chat_model_uuid`、`test_writing_request_does_not_apply_chat_session_model`、`test_writing_role_model_override_is_request_scoped`。 |
| S-283 | 通用 pipeline 路径遇到空 Agent 模型选择器直接 `_resolve_llm_model('')`，无工作区默认兜底（Web debug 已有）。 | 默认兜底只在 `AgentService.debug_agent`，管道预处理未覆盖。 | `preproc._effective_primary_uuid` 在空/`__none__` 时取工作区默认；不覆盖显式模型。 | 已修；单测 `test_pipeline_empty_agent_falls_back_to_workspace_default`。 |
| S-284 | `LLMModelService.get_llm_model(include_secret=True)` 返回的 `provider.api_keys` 仍是 `wsec:v1:` 密文，与 provider 服务语义不一致。 | 模型服务在嵌入 provider 时未解密。 | 模型 get 与 model list 的 `include_secret=True` 分支解密 provider 密钥；非 secret 分支继续脱敏。 | 已修；smoke `model_service_secret_read_decrypts` 通过。 |
| S-285 | `migrate_legacy.py --json` 的 stdout 混有 LangBot 启动日志，自动化无法直接解析。 | 上游 logging 写 stdout，与 CLI JSON 输出共用流。 | JSON 模式启动/执行期间把 sys.stdout 指向 stderr，结束后恢复并只向原 stdout 打 JSON。 | 已修；smoke 已改为严格 `json.loads(stdout)` 并解析成功。 |
| S-286 | 复核指出自动测试缺“服务写入自动重投影、`/api/chat/models` HTTP、空 Agent 默认兜底、Agent 覆盖保留 fallback”。 | 第 13 步首版测试偏重直接服务/单元，未覆盖部分端到端路径。 | smoke 扩到 37 项（钩子重投影+恢复、provider/model API 创建、`/api/chat/models` GET/POST、空 Agent 默认、include_secret 解密）；`test_step13_models.py` 扩到 13 项（含上述覆盖口径单测）。 | 已修；`smoke_step13` 37/37；定向测试 21 passed；全量 647+53 passed。 |

| S-287 | 复核修复后仍发现 embedding/rerank/asr/tts 单条 `get_xxx_model(include_secret=True)` 返回密文 provider 密钥（LLM 已解密），语义不一致。 | 首轮只给 LLM 单条/列表补了解密，其他模型类型沿用旧嵌入逻辑。 | 四类模型 get 的 include_secret 分支统一调用 `decrypt_keys`。 | 已修（b30f818）；与 LLM 同模式；全量检查 647+53 passed。 |
| S-288 | 迁移非 JSON 输出固定“key已设置”，不显示与旧配置是否一致；`smoke_step13 --json` stdout 仍混启动日志。 | 人类输出沿用固定文案；smoke 未重定向日志。 | 迁移输出“与旧配置一致/已设置但与旧配置不同”，不同时 stderr 告警并提示 `--force-key`；smoke JSON 模式日志转 stderr、stdout 纯 JSON。 | 已修（b30f818）；smoke `--json` stdout 可严格 `json.loads`，37/37；check 647+53。 |

**第 13 步独立复核结论：pass**（e762a2d，无 blocker/high/medium；7 项 low 已在 c259d96 关闭；复核残余 2 项 low 已在 b30f818 关闭）。见 `docs/evidence/step-13/review.md`。

### 第 14 步（会话、资料、文件迁移）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-289 | 上传 docx 在真实 boot 下返回“没能解析出文字”，而同样字节用 python-docx 可读。 | 上传字节先写到系统 `/tmp` 再复用 `doc_read`；`doc_read.safe_path()` 只接受 `KB_OUTPUT_ROOT`/收件箱等可读根，`/tmp` 被拒。 | 临时解析文件改写到 `kb_core.config.KB_OUTPUT_ROOT` 下（前缀 `.kb-upload-`）并在 finally 删除；仍复用 `kb_core.materials.extract_text` 的 docx/pdf/pptx/xlsx 解析。 | 已修；smoke 上传 docx 成功、材料索引 chunks 含正文、字节/下载/重启均通过。 |
| S-290 | 上传附件无法进入 Agent 输入附件通道：`storage.use=local` 时 `ArtifactService.create_legacy_upload()` 返回 `artifact=None`，只拿到 file_key。 | 该兼容入口要求 `persistent_content`（`storage.use=persistent`），而字段归属矩阵固定 `storage.use=local`，不能改配置绕过。 | 改用 `artifact_service.create()`（内容存储 backend=database，恒可用）创建 Artifact，再在同一 tenant UoW 内清空 `expires_at` 使附件与产品库同寿命；不改变 `storage.use=local`。 | 已修；smoke `upload_agent_artifact_created=true`，transcript 用户消息带附件引用，附件可下载。 |
| S-291 | 旧附件记录路径全部指向 `/vol2/@appdata/trim.openclaw/rag-stack/...`，直接按 path 读取得到 13 个缺失；实际旧数据已迁到当前 `trim.knowledgehub` 根。 | 旧库是迁移前路径快照，文件名仍在当前根 `data/agent/im_inbox/`、`data/agent/attachments/`；直接按旧绝对路径 fail。 | 迁移按原路径 → 当前旧根 im_inbox → attachments 文件名回退（`_resolve_legacy_attachment`）；找回 12 个文件（去重 6 个 artifact）、11 处消息引用全部可下载；真正缺失的 `冒烟测试.txt` 保留 `missing=true` 引用并进失败清单，不丢弃。 | 已修；smoke `legacy_attachment_refs_imported/legacy_attachment_downloadable` 通过，V8 附件 11/11 可读。 |
| S-292 | 对旧会话发消息时，虽然 UI 应禁用输入，但服务端仍先 `touch()` 再判只读，会改旧会话更新时间/标题；写作/上传入口也可能进入。 | 只读判断写在会话获取之后、`touch()` 之后，且仅覆盖了模型更新路径。 | `stream_events` 在 touch 前判断 `read_only` 并抛 `旧版会话为只读`；`upload_attachment` 在新建/取会话后同样拒绝；`ProductConversationStore.update` 保留只读拦截。 | 已修；smoke 旧会话 stream 返回 `status=error` + 只读提示，旧会话 `updated_at` 未被流式请求修改。 |

**第 14 步验证：** `smoke_step14.py` 35/35；`tests/product/test_step14_legacy.py` 等定向 67 passed；`./scripts/check.sh` 655 passed + 53 passed；`check_migration.py` V8 PASS（247/1577、7 项资料、11 附件引用）。

### 第 14 步复核修复（首轮 needs_revision：1 high / 3 medium / 3 low）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-293 | 上传附件响应里的产品 artifact_id 与 transcript 用户消息里的 Agent artifact_id 不一致，按历史消息附件引用下载会 404。 | 上传先写 ProductFileService（自生成 id），再另建 LangBot Artifact 给 Agent，两条引用链分离。 | 先建 Agent Artifact，再用它的 id 调 `put_bytes`；重复上传复用已有记录并校验其是否为可用 Agent Artifact；`/api/chat/file` 在产品索引查不到时回退 `ArtifactService.read`。 | 已修；smoke `new_history_attachment_same_id/downloadable`。 |
| S-294（复核 H1） | 上传显式传的 `session_id` 未传给 `ensure`，会话不存在或未传时新建 UUID 会话；旧前端首条消息再建一个会话，资料留在孤儿会话。 | 上传无会话时先自行建会话，且未沿用客户端 id。 | 显式 `session_id` 走 `ensure(..., session_id)`（不存在时用同 id 建）；无 session_id 时不建会话，返回 `session=null` + `draft_material_sid`；首条消息后 `materials.move` 搬入新会话。 | 已修；smoke `old_frontend_*`（无孤儿会话、资料采纳）与单测。 |
| S-295（复核 M1） | 旧前端 `loadSessions` 用 `channel` 隐藏 console/probe、用 `Number(ts)*1000` 渲染 epoch 秒；新实现缺 `channel` 且时间戳是 ISO，显示 Invalid Date、渠道标签丢失。 | 第 14 步序列化只考虑新字段，未保留旧 `/api/chat/sessions` 的 channel/epoch 类型。 | 会话输出 `channel`（旧会话取 meta.legacy_channel）与 epoch 秒 `created_at/updated_at/updated`，另给 ISO 别名；消息 `created_at` 改回 epoch 秒并保留 `created_at_iso`、tokens、tool_calls、tool_call_id。 | 已修；`test_product_conversations` 契约测试。 |
| S-296（复核 M2） | sessions 重跑反复生成附件 artifact：4 个同名不同内容的测试公文每次重跑都重新创建并 supersede，product_files 记录 6→10→14，`imported.attachments` 重跑仍为 4。 | 迁移去重只看 active 记录；同名多版本被 superseded 后再也匹配不到。 | `ProductFileService.find_any_by_slot`（含 superseded，优先 active）用于 sessions/materials 迁移；重跑复用旧记录，不新增、不改状态；smoke/V8 断言记录数不变、重复槽位 0。 | 已修；smoke `sessions_idempotent`、`materials_rerun_index_stable`；V8 `duplicate_slots=0`。 |
| S-297（复核 M3） | 上传上限 30MB，但 Agent Artifact 硬上限 10MB；>10MB 图片/旧 Office 返回成功却对模型完全不可见，product-only 附件也不告诉模型文件名。 | 两层上限未对齐，且无会话/不可解析附件只进产品库与下载，不进模型上下文。 | >10MB 的图片/旧 Office 在上传时明确报错（可解析为文本的大文件仍走 materials）；<=10MB 图片/旧 Office 走 Agent Artifact；product-only 且未入资料的附件名注入提示词。 | 已修；单测 `test_upload_rejects_large_image_that_agent_cannot_read`、`test_attachment_notice_mentions_product_only_upload`。 |
| S-298（复核 L1） | 只读旧会话的写入保护只在 API 调用方，store 层 `touch`/`append_message` 可直接写旧会话。 | 只读判断未下沉到存储服务。 | `touch`/`append_message` 先查会话，`read_only` 时抛 `ProductConversationError`；调用方提示保留。 | 已修；`test_read_only_conversation_rejects_update` 覆盖。 |
| S-299（复核 L2） | V8 只打印摘要数量，未逐条对照 meta 摘要；未比 content_json 全文；未核对 attachments 表 2 条 adhoc；只比较全部 material sid，正常使用后新增会话目录会误报；默认输出不列迁移报告的失败项。 | 检查脚本按“最小计数”写；REST 口径未区分旧资料 sid 与新增会话。 | V8 增加 meta 摘要逐条对照、content_json 全文/角色/tokens/tool_calls 对照、attachments 表 12 解析/1 缺失声明校验、旧 sid 子集比较、重复迁移 artifact 槽位检查、materials report 状态校验；非 JSON 输出打印迁移失败清单。 | 已修；V8 `legacy_summaries_mismatched=0`、`content_json_mismatched=0`、附件表 12/1、`duplicate_slots=0`。 |
| S-300（复核 L3） | 旧附件 >30MB 时 `put_bytes` 抛 `ProductFileError`，整个 sessions 迁移异常退出且不生成报告/失败清单。 | 附件导入循环未捕获单项异常。 | 附件/资料导入逐项 try/except，失败写入失败清单并保留 missing 引用/跳过该资料，继续整批；对应单测。 | 已修；`test_legacy_attachment_importer_rerun_reuses_existing_artifacts` 及异常路径。 |

**复核后验证：** `smoke_step14.py` 42/42；定向 74 passed；`./scripts/check.sh` 662 passed + 54 passed（详见文末最终验证）。

### 第 14 步复核收尾（复查后 pass；再关闭 2 项 low 与 1 项既有测试抖动）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-301（复核 low-1/2/3/4） | 9a3ce45 复核仍有 4 项 low：草稿附件记录不随会话迁移、空草稿目录残留；旧 product-only 记录重传不补建 Agent artifact；客户端自传 draft_material_sid 只验格式未验签发；附件 size 非数字在 try 外转换中止整批。 | adopt 只 move materials 不重绑文件记录/不清理；Agent artifact 只在新建时创建；draft 无签发登记；size 转换未兜底。 | `rebind_conversation` + `set_agent_artifact`；adopt 校验签发标记、按 material_added move、重绑 active 记录并删空草稿目录与标记；重传 product-only 记录补建 Agent artifact 并回填；`_safe_int`。 | 已修（79a42fe、d79991e）；定向 74 passed，smoke 42/42。 |
| S-302（复核残差 low） | draft 只做格式校验，客户端可用 `/api/chat/session` 自选同格式 id 建普通会话再当 draft 搬运。 | 格式校验不等于服务端签发。 | 无会话上传成功时写 `KB_MATERIALS_DIR/_drafts/<draft>.json` 签发标记；adopt 只处理标记存在的 draft，转正后删除标记；同格式伪造 id 直接忽略。 | 已修（d79991e）；新增单测（标记存在→转正删除、同格式未登记 id 不搬）。 |
| S-303（既有测试抖动） | check.sh 偶发 test_host_tools 失败：`host-tool-real-<8位hex>.docx` 被改成 `host-tool-real_日期.docx`；随机后缀恰为全数字时触发。 | `doc_write._TAIL_DATE_RE` 用 `\d{8}` 匹配尾部，把任意 8 位数字当日期剥掉。 | 限定年份前缀 `19/20` 后再接 6 位数字；新增 `tests/kb_core/test_doc_write_filename.py`。 | 已修（9f11ae7）；check.sh 连续通过 662 passed + 54 passed。 |

**最终验证（2026-12-20 00:23）：** `smoke_step14.py` 42/42；定向 74 passed；`./scripts/check.sh` 662 passed + 54 passed；V8 摘要 32/32、content_json 0 差异、附件表 12 解析/1 声明缺失、消息附件 11/11、资料 7/7、重复迁移槽位 0。`step14-verifier` 第 3 轮复核 **pass**（0 blocker/high/medium，残差 low 已在 d79991e 关闭）。

## 第 15 步（微信渠道：扫码登录、白名单、单轮询者）

> 用户 2026-12-20 变更：旧智能体整体停用；不做旧 `token.json` 迁移/映射；新版微信重新扫码；旧 Node 通道只作双轮询探测，不作回退。

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-304（复核 F1，medium） | QR 状态调试日志打印原始响应，响应含 `bot_token`；适配器异常日志直接拼异常/堆栈。 | 上游 client 把整个 `get_qrcode_status` 响应当 debug；适配器未统一脱敏。 | client 只记 status + token 是否存在；适配器异常日志统一 `_safe_error_summary`/`_sanitize_error_text`，移除 traceback 输出；补 QR debug 不含 token 的单测。 | 已修（ce81468）；`test_qr_status_debug_log_does_not_expose_bot_token` 通过。 |
| S-305（复核 F2，medium） | 并发入站时审计读改写丢行/共用 `.jsonl.tmp` 覆盖。 | `_audit_lock` 定义未使用，`asyncio.to_thread` 多线程并发读改写。 | `_append_audit_sync` 用锁串行，临时文件改 pid/线程唯一名；补 64 线程并发测试。 | 已修（ce81468）；64 行无丢失。 |
| S-306（复核 F3，medium） | 扫码成功但旧桥冲突时，已启用 Bot 实际未停用；响应却写 `saved_disabled`。 | `create_or_update_wechat(enable=False)` 只处理“由停到启”，不处理“由启到停”。 | 已启用 Bot 在 `enable=False` 时同一次更新写入 `enable=False`；补 existing enabled Bot 冲突测试。 | 已修（ce81468）；返回 `saved_disabled` 且实际 `enable=False`。 |
| S-307（复核 F4，medium） | 已启用 Bot 改 `adapter_config` 绕过单轮询检查；`update_channel` 无锁。 | 只在“从停到启”时检查冲突。 | `update_channel` 持 `_mutate_lock`，按最终 config+enable 在写库前检查冲突；补撞账号测试。 | 已修（ce81468）；撞另一个启用 Bot 抛 409 且不改库；自身持锁回归见 S-312。 |
| S-308（复核 F5，low） | 初版提交信息写 smoke 42/42，实际 31/31；并称删除了基线中不存在的迁移入口。 | 沿用旧步骤数字；施工中先加后删的入口在提交时已不存在。 | 在 `ce81468` 提交信息更正计数与“基线无该入口”；证据 README 统一为 31/31。 | 已更正（ce81468）。 |
| S-309（复核 F6，low） | HANDOFF 仍写旧 token 映射/保留回退；手册第 3 节表仍写“第 15 步导入”。 | 用户 2026-12-20 改变渠道登录口径，文档未同步。 | HANDOFF 全量重写为扫码登录/不迁移/不回退；手册表行改为“不导入、重新扫码”。 | 已修（本文件、`docs/HANDOFF.md`）。 |
| S-310（复核 F7，low） | `SOURCES` 含 wechat/qq/wecom/feishu，缺 dingtalk；钉钉放行后会卡在 ensure。 | 会话来源表漏平台。 | `SOURCES` 增加 `dingtalk`。 | 已修（ce81468）。 |
| S-311（复核 F8，low） | 适配器在路由前下载入站图片/文件，未授权发送者也能触发 10MB CDN 下载。 | 白名单只在路由 Workflow 首节点，下载发生在其前。 | 产品服务新增无审计 `precheck_inbound`；适配器下载前预检，未授权跳过下载但仍交路由门禁正式记录/拒绝；预检异常也跳过下载。 | 已修（ec1eda2）；参数化单测：未授权 0 次、授权 1 次下载。 |
| S-312（复核 F9，medium） | 已启用 Bot 自身持 flock 时，改名/换 token/重扫都报 `poller_conflict`，重扫还会错误停用 Bot。 | `_ensure_no_poller_conflict` 无条件探测 flock，未排除目标自身。 | 仅“停→启”或 account_id 变化时探测 flock；已启用同账号只查 DB/旧桥。补“持锁改名/换 token”“持锁重扫仍启用”测试。 | 已修（78cd4f2）；定向 43 passed，smoke 31/31，check 705+54。 |

**第 15 步验证：** 定向 43 passed；`tools/smoke_channel.py --json` 31/31；`./scripts/check.sh` EXIT=0 = 705 passed + 54 passed；旧 `rag-stack` 未改，旧 8765/8767 仍运行。真实扫码/收发未做，列为切换窗口残余；独立复核结论见 `docs/evidence/step-15/review.md`。

## 第 16 步（用户壳迁移与 /writing）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-313（high） | 用户壳虽在测试 boot 中挂上，但 `main.py` 仍只启动第 4 步最小产品壳；按生产启动路径 `/api/chat/*`、用户壳之外的 Agent/渠道能力不可用。 | 第 4 步入口只在最小核心上验证；第 6 步后 `BootStage` 已能构造完整核心，但入口未切换。 | `product/entry.py` 按手册 3.3 先装配 `KB_*`/`LANGBOT_DATA_ROOT`/`API__HOST/PORT`，再调用 `langbot.__main__.main()`；`BuildAppStage` 注册同一套 `web_user`。 | 已修；`main.py --profile dev --port 18766` 启动，`/healthz` 200，`/api/chat/sessions` 200，`/admin/`/`/api/v1` 404；证据 `docs/evidence/step-16/entry-start.log`。 |
| S-314（high） | 切成完整 boot 后产品启动被 14 个可选渠道依赖门禁拦下：anthropic、qq-botpy、nakuru、ollama、pycryptodome 等，非核心功能却阻断整个产品。 | 上游 `bootutils/deps.py` 把可选渠道依赖全部列为启动必需。 | 启动门禁只保留核心运行时依赖；可选渠道缺少依赖时由对应适配器加载时报错，不拖垮主站。 | 已修；完整 boot 入口可启动；真实微信/核心路径不受影响。 |
| S-315（medium） | 新知识设置 `POST /api/config` 保存数值字段 500，`Object of type function is not JSON serializable`。 | `_int`/`_float` 校验工厂返回的检查函数未被调用，返回函数对象写入配置。 | 数值/浮点校验器改为调用返回的 check；补 `test_knowledge_config_whitelist`。 | 已修；定向 6 passed；非法字段仍 400。 |
| S-316（medium） | `/static/*` 返回 404，页面样式/脚本加载失败。 | Quart 自带默认静态路由先于后注册的 `/static/<path>` 匹配，默认目录指向空目录。 | 用户壳注册时把 `app.static_folder` 指向 `static_user`，复用默认静态路由；静态响应 no-cache。 | 已修；`/static/ui-v2/shell.css`、`/static/universe/ui.css` 200；UI 巡检无资源 404。 |
| S-317（medium） | `/writing` 浏览器控制台报 404，缺 `static/cosmos-agent.css`。 | 只复制了 `ui-v2`/universe 资源，漏了旧 writing 页外壳主题。 | 将 `cosmos-agent.css` 纳入 `static_user/`；矩阵巡检 agent 页 console error 归零。 | 已修；2 档矩阵与 5 档全量巡检 console error 0。 |
| S-318（medium） | 新壳知识概览/设置页截图中侧栏当前项文字不可见、主入口“智能写作”白字浅底。 | 旧 `shell.css` 依赖深色 `.nav-indicator` 给 active 白字；新壳没有该指示器，却继承了 `.nav-item.active` 的白字与 `.primary .nav-label` 的白字。 | 用新壳自身浅色设计覆盖 active/primary 侧栏规则，保留“智能写作”深色主卡；仅改 CSS，不动旧图谱样式。 | 已修；1440/390 截图复核；UI 巡检 PASS。 |
| S-319（low/test） | 第 16 步冒烟给资料区加测试文本后，`kb_core` 顺手写入 dev 知识根的 `worklib`。 | 资料区默认把归档材料也进“素材与成稿”库。 | 冒烟在 boot 前设置 `WORKLIB_DISABLE=1`，测试仍验资料区往返但不污染只读 dev 知识根。 | 已修；`tools/smoke_step16.py` 不再写 dev worklib；已清理 01:09 冒烟在 dev 知识根留下的 `冒烟资料` 工作库条目、知识页、源文件与向量行。 |
| S-320（test/medium） | 切到完整 boot 后 `test_gateway_forwards_prefix_to_dev_core` 失败：核心冷启动超过测试 4 秒等待；且 `/healthz` 不再包含 `kb-next` 字段。 | 网关测试按第 2 步最小核心的启动时长与健康口径写死；完整 boot 需要约 9~15 秒，且上游健康口只有 `code/msg/resources`。 | 测试等待放宽到 30 秒；HTTP 控制器 `/healthz` 在保留上游字段的同时追加 `status/service/version/knowledge_ready`，与最小核心/网关/第 20 步看护同一口径。 | 已修；`test_gateway.py` 通过；`kbp.sh` 与网关仍按 `/healthz` 200 判断。 |
| S-321（high/运维） | `./scripts/kbp.sh up` 在完整 boot 下超时并被判失败：日志显示迁移与启动仍在进行，脚本 10 秒后杀进程。 | 开发启停脚本按最小核心 4~10 秒冷启动写死等待；产品入口已是完整 boot（首次迁移约 15~20 秒）。 | 等待上限从 10 秒提高到 60 秒；`up/status` 成功后用 `/healthz` 200 判定。 | 已修；`kbp.sh up` 返回 pid 且 `/`、`/api/chat/sessions` 均 200，`down` 正常。 |

### 第 16 步独立复核修复（首轮 needs_revision：2 blocker / 2 high / 7 medium / 5 low）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-322（复核 B1，blocker） | `/writing` 不处理写作分支的 `text` 与 `role_progress`，最终稿和五步进度不显示。 | 前端沿用旧 `text_delta`/`progress` 事件消费，未接第 8 步写作事件。 | `agent.html` 增加 `text`（替换当前 AI 气泡并保持 `_raw`）与 `role_progress`（角色/轮次、`failed` 标“未通过”）；UI 审计直接注入两类事件断言可见。 | 已修；定向 9 passed；UI 审计 `writing_text_event`/`writing_role_progress` 通过。 |
| S-323（复核 B2，blocker） | `X-Forwarded-Prefix` 下 `/writing` 与星图 JS 的 API 被服务端改写和前端 `location.pathname` 再拼一次，全部 404。 | 两套前缀机制同时保留。 | 只由服务端按 `X-Forwarded-Prefix` 改写；删除 `agent.html` 的 `B/API` 与 `universe.js` 的 `appBase()`；补 `/writing`、universe JS 与真实网关 socket 验证。 | 已修；前缀测试与网关 `/app/trim.knowledgehub` 实测通过，无 `/prefix/prefix`。 |
| S-324（复核 H1，high） | 写作分支不读取会话资料区，素材面板对写作无效。 | `_stream_writing` 只接收请求体 `materials`。 | 写作运行前按 `conversation.material_sid` 读取 `kb_core.materials.context_block` 并并入 `materials`；新增写作分支资料读取测试。 | 已修；`test_writing_branch_reads_session_materials` 通过。 |
| S-325（复核 H2，high） | 技能选择被后端忽略；旧导入面板 DOM/JS 与死亡链接残留。 | 模板裁剪只删了入口按钮。 | 按 12.1 移除聊天页技能选择/导入 DOM、JS 与失效接口调用；删除 `/?page=extlib`、`settings#dirsync` 死链。 | 已修；技能只读 GET 保留；UI/静态断言 `skillBtn/skillPanel` 不存在。 |
| S-326（复核 M1，medium） | `GET /api/config` 回传整份 `system.json`（含 `ai.model`、旧绝对路径等）。 | `public_config` 直接深拷贝 `load()`。 | 读取改为按 `SPEC` 白名单投影，只返回知识侧字段；POST 响应同样投影；补 GET 过滤测试。 | 已修；`test_knowledge_config_whitelist` 校验 `model`/`inbox_dir`/未知键不透出。 |
| S-327（复核 M2，medium） | 保留的 `/api/nebula/doc/view` docx 预览因缺 `mammoth` 必 500。 | 迁移依赖时漏装 mammoth，未提供降级。 | `render_docx` 在无 mammoth 时用 python-docx 渲染段落/表格，保证预览可用；补 docx 测试。 | 已修；`test_docx_preview_works_without_mammoth` 通过。 |
| S-328（复核 M3，medium） | 资料区标称 20MB，完整 boot 全局上限 10MB。 | 直接沿用上游 `MAX_FILE_SIZE=10MB`。 | 全局上传上限提高到 30MB（与会话附件上限一致），超限错误改中文；资料区保留 20MB 单份校验；补常量关系测试。 | 已修；`MAX_FILE_SIZE >= MAX_MATERIAL_BYTES` 测试通过。 |
| S-329（复核 M4，medium） | 完整 boot 丢 `/api/product/status`、`/api/about` 的 third_party/commit 与 404 JSON。 | 两套宿主只给最小壳注册了部分契约。 | 共享用户壳补 `/api/product/status`、about/version 的 edition/commit/third_party 与 404 JSON；已有路由不重复挂。 | 已修；全量 boot smoke `product_status_200/about_third_party/about_commit/admin_404_json` 通过。 |
| S-330（复核 M5，medium） | 完整 boot 启用 `CORS: *` 且缺旧壳安全响应头。 | 复用上游 quart_cors 与控制器。 | 移除通配 CORS；用户壳补 `X-Content-Type-Options`、`Referrer-Policy`、`X-Frame-Options`、`Permissions-Policy`；smoke 断言无 ACAO。 | 已修；`security_headers` 通过。 |
| S-331（复核 M6，medium） | 系统设置缺“采集/目录同步”节，暂缓范围未说明。 | 只做了五节，未交代与文件管理的边界。 | 设置增加“采集与同步”节，明确目录同步/外部采集随文件管理暂缓、历史 `data/dirsync/` 配置保留、后续从此接入；ROUTE-MAP 同步说明。 | 已修（按用户“文件管理暂缓”范围处理）。 |
| S-332（复核 M7，medium） | 未知 `?page=` 静默落 dashboard，暂缓入口不可辨识。 | `go()` 与初始化直接兜底到 dash。 | 增加 `v-unavailable` 明确“未接入/暂缓”页并显示请求的 page；`?page=extlib` 落该页；UI 两套巡检各加 1 页。 | 已修；UI 巡检 `unavailable` 通过。 |
| S-333（复核 L1，low） | 完整壳 `/api/search` 参数/响应缩水；最小壳重复注册 POST `/api/ask`。 | 两宿主实现分叉；`has_rule` 未指定 POST。 | `/api/search` 补齐 `min_sim/min_bm25/nocache/index_size/X-KB-Cache`；`has_rule` 按 POST 判断。 | 已修。 |
| S-334（复核 L2，low） | `pyproject.toml` 未声明 `templates_user/**`、`static_user/**`。 | 只声明上游 `templates/**`。 | 包数据补用户壳模板与静态资源。 | 已修。 |
| S-335（复核 L3，low） | 若干断言空转，缺 B1/B2/M1 覆盖。 | 测试只测旧 DOM 文本与 `/` 前缀。 | 扩测试：写作事件、前缀双拼、config GET 过滤、docx、上传上限、安全头/404/产品契约；UI 审计注入 `text`/`role_progress`。 | 已修；定向 36 passed、check 715+54、smoke 44/44。 |
| S-336（复核 L4，low） | `--host` 帮助与真实安全基线不符；根 main.py 文档过期；会话请求字段 `channel` 错位；配置写无锁；前缀改写会误伤文档预览。 | 迁移遗留与工具低风险缺口。 | 帮助/文档更新；会话字段改 `source`；配置写入加 RLock；前缀改写限定用户壳页面/静态资源并补“不误伤文档预览”测试。 | 已修；剩余仅“异常文本回显内部细节”作为本地单用户可接受项记录。 |
| S-337（复核 L5，low） | 暂缓清单与 12.1 保留清单的对照未落文字。 | 缺少范围确认口径。 | ROUTE-MAP 增补“采集与同步”节及历史配置保留说明；设置页可见。 | 已修。 |
| S-338（复核2 low） | 第 2 轮复核 pass 后余 4 项 low：agent.html 死 CSS/data-path/旧注释；`settings-dirsync` 未进自动 UI 巡检；异常文本回显；README/HANDOFF 未补 review-2 索引。 | 首轮清理只删了 DOM/JS，未清配属样式；UI 清单未加新增设置节；本地单用户口径。 | 清理死 CSS/data-path/旧注释；两套 UI 脚本加入 `settings-dirsync`（13→14 页，70 项）；回显项按 S-336 记录为本地可接受；README/HANDOFF 补 `review-2.md` 与 pass 结论。 | 已修；check 715+54 EXIT=0，UI matrix/audit 各 70 项 FAIL:0；第 2 轮独立复核 **pass**（0 blocker/0 high/0 medium/4 low）。 |

**第 16 步复核结论（2026-12-20）：** 首轮 needs_revision → 修复后第 2 轮 **pass**（0 blocker/0 high/0 medium/4 low，见 `docs/evidence/step-16/review-2.md`）。最终验证：定向 36 passed；`smoke_step16.py` 44/44；`./scripts/check.sh` EXIT=0 = 715 passed + 54 passed；UI matrix 70 项、UI audit 70 页均 FAIL:0；真实网关 `/app/trim.knowledgehub` 下 `/writing`、`/api/chat/session`、`universe.js` 均无双重前缀。低风险残余见 S-338。

## 第 17 步（设置六节，17A/17B）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-339（17A） | 系统设置只有知识六节，模型/对话助手/渠道没有固定表单入口；旧 `/admin` 不挂。 | 第 13/15 步只有服务/API，没有设置页框架。 | 新增智能体分组与模型/对话助手/渠道三节；复用模型/渠道 API，新增 chat-agent 读写/测试；`settings-agent.js` 固定表单。 | 已施工；smoke 19/19、浏览器交互通过；见 `docs/evidence/step-17a/`。 |
| S-340（17A） | 对话助手没有产品级读写/测试接口；设置写操作无审计。 | 默认 chat Agent 只在运行时创建，写入路径未暴露。 | `chat_agent_api.py` 固定内置 chat Agent，支持提示词/模型/工具/轮数/超时/上下文；`settings/audit.py` 记录只含字段名的 local-service 审计；模型/渠道/policy 写接入。 | 已施工；smoke 与定向回归通过。 |
| S-341（17A） | 非 reasoning 模型选择非默认思考档位会被模型服务拒绝。 | 设置表单未按能力限制思考档位。 | 模型列表仅在 `abilities` 含 `reasoning` 时显示档位；新增模型可勾选“思考”能力。 | 已修；UI 冒烟通过。 |
| S-342（17B） | 流程与角色/权限与出站/插件与 Skill 三节缺失；写作角色与运行记录无可视入口。 | 第 8/12B 步只交付服务，设置页未接固定骨架、recent case、policy。 | 新增 workflow/extensions API 与三节；角色提示词/模型/工具/超时、统一模型、审改轮次、运行超时、权限/白名单/群聊开关；运行记录展示失败阶段/交付物。 | 已施工；smoke 28/28、5 角色可读写、UI 100 项×2 FAIL:0。 |
| S-343（17B 边界） | 扩展节目前只能看已装 Skill/插件，不能安装/启停/挂接角色。 | 真实扩展安装属于第 18 步扩展中心；未在设置页放第二套安装器。 | 设置页明示“安装/升级/启停与角色挂接在扩展中心（第18步）”，只读列已装清单；坏包/许可/兼容验收在第18步。 | 暂缓到第 18 步（已明示，不假称完成）。 |
| S-344（复核 M1，medium） | 第 17 步新增设置 API 没有自动化单测进入 `check.sh`。 | 只有外部冒烟，回归仍全绿但可能破坏六节行为。 | 新增 `tests/product/test_step17_settings.py`：对话助手未知工具/非法轮数/未知字段、流程未知角色/未知字段、扩展节只读且无写路由、policy 未知键 400、审计只记字段名、`/runs` 返回。 | 已修；`check.sh` 723 passed + 54 passed。 |
| S-345（复核 M2，medium） | `schema.py` 把扩展节 `installed/enabled/version/roles` 标成 `writable: true`，实际只有 GET。 | 合同与第 17 步实现相反，容易误导后续开发。 | 四项改 `writable: false`，描述注明安装/启停在第 18 步；测试断言。 | 已修；第 18 步实现时再改回并更新测试。 |
| S-346（复核 L1，low） | 设置页/关于页保留“下一步/第 17 步接入”的过期文案。 | 六节上线后未同步文案。 | 更新三处：用户壳当前范围、智能体设置已接入、扩展安装归第 18 步。 | 已修。 |
| S-347（复核 L2，low） | 手册 4.8 的 `GET /api/product/settings/runs` 未提供。 | 最近运行只合并在 `/workflow` 的 `recent_runs`。 | 新增只读 `/api/product/settings/runs`，返回同一 `recent_runs`；curl 200。 | 已修。 |
| S-348（复核 L3，low） | 对话助手/流程 PUT 对“合法字段 + 未知字段”静默忽略。 | 只按已知键取值，未校验多余键。 | 两个入口预校验未知字段（含上下文子键），返回 400；curl 实测 400，测试覆盖。 | 已修。 |
| S-349（复核 L4，low） | 17B 冒烟与 17A 逐字节重复且含调试字段；`--json` stdout 混日志。 | 直接复制 17A 结果；调试字段未清理。 | 去掉 `model_create_status`/`model_create_payload`，`--json` 日志改 stderr；在 HEAD 上重跑 28/28 写入 `docs/evidence/step-17b/smoke.json`。 | 已修。 |
| S-350（复核 L5，low） | 设置标签无 `hashchange`，同文档改 hash 不切面板。 | 只用 `history.replaceState`，未监听 hash 变化。 | 增加 `hashchange` 监听，仅设置页切换已知标签；Playwright 实测 `agent_chat`→`agent_flow`，pageerror 0。 | 已修。 |

## 第 18 步（扩展中心）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-351（施工 blocker） | 本地 `.lbpkg` 安装报 `'local' is not a valid DeploymentMode`。 | 产品 `LocalDeployment.mode=local`；上游 `decide_plugin_admission` 的 `DeploymentMode` 只有 cloud/oss。 | `certification.py` 把 local 归一为 oss；`handler.py` 的 OSS 兼容上下文判断接受 local。 | 已修；smoke 本地安装/启停/卸载通过。 |
| S-352（施工 blocker） | 所有按 LangBot 4.x 声明兼容范围的插件都被判不兼容。 | `plugin/compatibility.py` 用产品版本 0.1.0 比较；插件 manifest 的 compatibility 指向上游内核。 | 兼容性比较改用 `UPSTREAM_VERSION`（v4.12.3）。 | 已修；静态目录 2 个开源条目通过校验，smoke 安装通过。 |
| S-353（施工缺口） | 扩展中心无法启停已装插件。 | 上游 connector 只有安装/删除，没有“启停”入口。 | 新增 `set_plugin_enabled()`：更新 setting.enabled 与 runtime_revision，应用 desired state，刷新 runner。 | 已修；smoke 停用/启用通过。 |
| S-354（施工缺口） | 插件 Tool 不在对话助手可用工具里，无法挂接。 | 对话助手工具清单是静态内置表；插件工具只在 ToolManager/Runtime。 | `chat_agent_api` 合并 `plugin_connector.list_tools()`；扩展中心提供 `attach_to_chat`，把插件 Tool 加入/移出对话助手 allowed_tools；写作角色仍只允许内置只读工具。 | 已修；smoke 挂接/取消挂接通过，浏览器实测 chat-agent tools 含 `ui_ping`。 |
| S-355（施工缺陷） | 插件刚启用就立即挂接会报 `extension_not_found`。 | 启用后不等 Runtime 重新注册，`get_plugin_info` 返回空。 | 启用时等待 `_wait_for_installed_plugin_ready`，失败如实报启动失败。 | 已修；smoke 停用后再启用并挂接通过。 |
| S-356（施工缺陷） | Skill zip 安装会 `TypeError`；上传同名 Skill 可覆盖内置 Skill。 | 误用 `install_skill_zip`（不接受 data 参数）；未校验内置/种子名称。 | 改用 `repository.import_skill_zip(..., data={'name': name})`；上传前拒绝内置/种子 Skill 名；`source: user` 与 LICENSE 补齐。 | 已修；smoke Skill 安装/无许可拒绝/内置不可卸载/卸载通过。 |
| S-357（施工缺陷） | 卸载插件后，对话助手的 allowed_tools 仍留着该插件 Tool。 | `delete_plugin` 只删插件安装记录，不清理对话助手配置。 | 卸载前读取插件 Tool 并从对话助手 allowed_tools 移除；清理失败不阻断卸载。 | 已修；smoke 重挂后直接卸载，chat-agent tools 不再含 `ping`。 |
| S-358（回归） | 第 17 步测试断言扩展 schema 只读、只读清单路由，不再符合第 18 步。 | 第 18 步把扩展节变为可写。 | schema 四项改 `writable: true`；`test_step17_settings.py` 更新为第 18 步契约，新增第 18 步单测 7 项。 | 已修；check.sh 730+54 EXIT=0。 |
| S-359（残余观察，low） | Plugin Runtime 在 stdio 控制通道偶发 “Skipping non-JSON output” 警告。 | 上游 Runtime/插件子进程输出到 stdout 被跳过；未发现安装/启停/挂接失败。 | 本步不改写上游协议；在证据 README 记录，第 19 步回归观察并决定是否上报/跟进上游。 | 观察项，未阻断。 |

**第 18 步结论：** 施工完成，`tools/smoke_step18.py` **47/47**、`smoke_settings.py` 28/28、`check.sh` 730+54 EXIT=0、UI audit/matrix 各 100 项 FAIL:0、浏览器交互 `page_errors=[]`/`console_errors=[]`；待独立复核后进入第 19 步。

### 第 18 步独立复核第 1 轮修复（needs_revision → 修复）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-360（复核 H1，high） | 直接 Release 下载必报 `extension_sha256_invalid`，默认 `google-search` 无法安装。 | `_resolve_release_asset` 把整个 `entry` 字典传给 `_verify_sha256`。 | 两处直接下载分支改传 `entry['sha256']`；新增直接 Release 成功与不匹配负例测试，smoke 增加 `gh-direct` 直接安装。 | 已修；smoke 53/53。 |
| S-361（复核 M1，medium） | 停用后卸载，对话助手 `allowed_tools` 残留已删插件工具。 | 卸载只在 `setting.enabled` 时读取 runtime components 清理。 | 停用态改从已安装 `.lbpkg` 产物解析 Tool 名（`get_installed_plugin_package` + YAML 组件）再清理；smoke 增加“挂接→停用→卸载→chat tools 无该工具”。 | 已修；smoke 53/53。 |
| S-362（复核 M2，medium） | 插件启动失败仍留下 `enabled=true` 安装记录。 | `_wait_ready` 失败后直接抛错，未回滚；启停启用失败也未回退。 | 新增 `_rollback_startup`：新装卸载、升级至少停用；`set_plugin_enabled` 启用等待失败回退 `enabled=false`；smoke 用启动即抛错的插件验证 400 + 列表无残留，单测覆盖新装/启用回滚。 | 已修；smoke 53/53、单测 10 项通过。 |
| S-363（复核 M3，medium） | 30–40MB 上传返回 500，上限三处不一致。 | 路由 40MB、包 32MB、全局 30MB；`RequestEntityTooLarge` 被宽泛 except 吞掉。 | 统一为 30MB（`MAX_FILE_SIZE`），上传路由在 `BoundedJSONRequest` 允许 64KB multipart 余量；`_read_upload` 捕获 `RequestEntityTooLarge` 返回 400 `extension_upload_too_large`；smoke 增加 31MB 上传。 | 已修；smoke 53/53。 |
| S-364（复核 L1，low） | Release 无摘要时可绕过 sha 校验，只有正例测试。 | sha256 非必填；Gitee fixture 无 digest。 | 静态目录所有 Release 条目强制 `sha256`；下载后一律校验，metadata digest 存在时先比对；补直接/标签/仓库 sha 不匹配负例与 Gitee 无 digest 正例。 | 已修。 |
| S-365（复核 L2，low） | Gitee `releases/attach_files` 通过目录校验但 `_parse_release` 必报缺 tag。 | 校验允许与解析分支不一致。 | 重写 `_resolve_release_asset`：`releases/download`/`attach_files` 作为直接资源先按 sha 校验；仅 `/releases/tag/` 走 API 解析；测试覆盖 attach_files fixture。 | 已修。 |
| S-366（复核 L3，low） | `hello-plugin` 跟踪可变 `main` 且无 sha256。 | 仓库示例条目未固定版本；重建 zip 时间戳导致摘要不稳定。 | 固定 commit `97678d96...`；仓库重建后对 zip 做固定时间戳规范化，计算并登记 sha256 `5588e7a7...`；单测验证两次重建一致与仓库 sha 不匹配拒绝。 | 已修。 |
| S-367（复核 L4，low） | 单根目录解压后只删子目录，`/tmp` 留空壳。 | `_safe_extract_zip` 返回子目录，调用方丢失外层临时目录。 | `_safe_extract_zip` 恒返回外层目录，调用方清外层；仓库与 Skill 路径统一清理。 | 已修。 |
| S-368（复核 L5，low） | 前端拼接插件 id 未 URL 编码。 | 直接 `'/plugins/' + id`。 | 增加 `pluginPath()` 按 `/` 分段 `encodeURIComponent`，启停/挂接/卸载统一使用。 | 已修。 |

**第 18 步复核第 1 轮：** 独立复核 `needs_revision`（0 blocker/1 high/3 medium/5 low，见 `docs/evidence/step-18/review.md`）；H1、M1–M3、L1–L5 已修并复验：smoke_step18 **53/53**、smoke_settings 28/28、check.sh **733+54** EXIT=0、UI audit/matrix 各 100 项 FAIL:0、浏览器交互通过。待第 2 轮独立复核。

### 第 18 步复核第 2 轮（pass）与收尾

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-369（复核2 low） | 仓库来源构建临时目录 `/tmp/kb-ext-build-*` 每次安装/重建后残留。 | `_build_plugin_from_tree` 用 `mkdtemp` 后未清理父目录。 | 用 try/finally 删除 `build_dir`；验证单测前后 `/tmp/kb-ext-build-*` 数量不变。 | 已修。 |

**第 18 步复核第 2 轮：** `docs/evidence/step-18/review-2.md` 结论 **pass**（0 blocker / 0 high / 0 medium / 1 low）；H1/M1–M3/L1–L5 逐项闭合。独立复跑：smoke_step18 53/53、smoke_settings 28/28、check.sh 733+54 EXIT=0、UI audit/matrix 各 100 项 FAIL:0；并实际从 GitHub 外网下载默认 `google-search` 与 `hello-plugin` 安装成功（sha 与目录一致）。S-369 已修并待提交。

## 第 19 步（全量回归与候选）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-370（回归） | `smoke_step10` 把 `/api/knowledge/overview`、`/api/knowledge/stats` 判为知识路由残留。 | 断言写于第 10 步，第 16 步用户壳新增了产品自己的知识概览/统计路由。 | 仅拒绝非产品 knowledge 路由（允许上述两条）；重跑通过。 | 已修。 |
| S-371（回归） | `smoke_writing_route` 落入 reply_denied，没有写作 case。 | 第 15 步加入入站白名单门禁后，第 8 步冒烟未把 `route-user` 写入白名单。 | 启动后把 `wechat:['route-user']` 写入产品设置，再走路由；重跑 pass（终审未通过时如实未通过）。 | 已修。 |
| S-372（回归） | `smoke_native_agent` 的 `guards_installed=False`。 | 第 11 步已清退 MCP，冒烟仍访问 `mcp_tool_loader` 并把 AttributeError 记为 patch 失败。 | 改为断言 MCP loader 不存在且调用计数为 0；重跑 26 项全 true。 | 已修。 |
| S-373（回归） | `smoke_step4` 直接跑时报“真实查询没有结果”。 | 脚本默认用空的 `kb-next-dev/kb-root`，且未默认旧仓库只读模型路径。 | 未显式设置时自动复用 `kb-next-dev/step-4-kb-root` 与旧仓库只读模型；重跑通过，未显式传参也可复现。 | 已修。 |
| S-374（回归） | 真实模型首次写作 pass 冒烟 `final-parse` 失败，输出的 JSON 未被解析。 | `_parse_json_object` 只试整段和贪婪花括号，模型把 JSON 放在说明文字/代码块中时失败；fail-closed 正确但误伤可解析结果。 | 改为在原文与围栏代码块中扫描第一个可解析 JSON 对象；补围栏+前置花括号测试；重跑 pass，fail 冒烟仍正确未通过。 | 已修。 |
| S-375（施工） | `backup.sh` 首次运行报 `PYTHON: unbound variable`；恢复后 SQLite `integrity_check` 在目标生成 `-wal/-shm`，与源目录 diff 有噪声。 | 变量赋值与使用写在同一命令导致 `set -u` 先展开；只读打开 WAL 库会创建 sidecar。 | 单独设置 `PYTHON` 默认值；恢复校验在临时副本上跑 SQLite，不再污染目标目录。 | 已修；恢复演练逐文件 diff 0 行、sqlite integrity ok。 |
| S-376（观察，low） | `smoke_step11` 首次运行打印 pass 后进程退出码 139，二次/三次重跑均 EXIT=0。 | 未复现；可能为 ONNX/解释器退出阶段偶发，日志无 Python traceback。 | 记录为观察项，继续在第 19/20 步关注；当前不判产品功能失败。 | 观察中。 |

**第 19 步自动化回归（2026-12-20）：** smoke_step4/10/11/12/12_data_root/13/14/16/18、skills、channel、settings、webchat、native_core、native_agent、writing pass/fail、writing_route 全部通过；check.sh 733+54 EXIT=0；备份/恢复演练 71 文件、sha256 一致、SQLite integrity ok；版本候选 `1.0.0-rc.1`。用户验收与 G5 独立复核待做。

### 第 19 步用户验收结论与后置专项

- **用户验收（2026-12-20）**：真实通知样张“总体还行”；但排版格式、内容严谨性不足，未经过知识库相关内容校准，模板与写作流程校核缺失。用户指示“暂时先这样，继续下一步，等干完了我们来抠这个细节”。G5 用户侧按有条件通过记录；写作质量细节不丢失，列为第 20 步后专项。
- **S-377（下一版专项；2026-12-20 20:50 第一版收口后退役，不纳入本次计划）**：写作质量细抠——版式/公文格式自动校验、知识库规范与素材校准、模板约束、五角色/流程校核强化、3–5 稿真实用户验收。第一版不宣称写作能力已达标；开工卡见 `docs/evidence/step-20/S377-OPENING-CARD.md`，首轮 DOCX 版式/标题修复已上线，其余留待下一版。

### 第 19 步复核与第 20 步切换准备

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-378（复核 M1 / 旧系统既有） | 文档写“旧 kb-api active”，实际 kb-api.service 进入重启循环（NRestarts 1043→1111），8766 由 PID 2016 孤儿 api_server.py 服务；journal 当日 1048 次 Address already in use。 | 旧系统历史遗留的孤儿进程占端口；systemd unit 仍 Restart=always，形成 active/auto-restart 抖动。 | 修正 step19 README、REGRESSION、HANDOFF 表述并记台账；第 20 步切换时停 kb-api 并清孤儿，不再让旧 API 占 8766。 | 文档已修；第 20 步清理。 |
| S-379（复核 L5） | 同秒同标签备份会覆盖已有快照目录。 | 快照目录名只有时间戳+标签，先检查后 mkdir 有竞态。 | scripts/backup.sh 改用 `mktemp -d` 原子创建唯一快照；备份/恢复小样验证 diff 0。 | 已修。 |
| S-380（复核 L1/L2） | README/UPSTREAM/kb_core 仍写 0.1.0-dev.1；dist metadata 为规范化 1.0.0rc1 与 PRODUCT_VERSION 字符串不同且无测试。 | 版本候选只改了主链，未清外围引用；PEP 440 规范化未纳入断言。 | README、UPSTREAM 说明、kb_core `__version__` 统一 1.0.0-rc.1；新增 `Version(PRODUCT_VERSION)==Version(metadata)` 断言。 | 已修。 |
| S-381（第 20 步准备） | `test_production_root_is_refused_outside_prod_profile` 在真实 `data/product` 已存在后失败（断言 product_files 不存在）。 | 第 14 步写的测试假设生产数据根尚未创建；第 20 步真实迁移后该假设失效。 | 改为断言 guard 不创建不存在的唯一子目录；check.sh 733+54 EXIT=0。 | 已修。 |

**第 19 步 G5 独立复核（自动化部分）**：`docs/evidence/step-19/review-g5-automated.md` 结论 **pass**（0 blocker/0 high/1 medium/5 low）；M1 与 L1/L2/L5 已修（S-378–S-380），L3/L4 记录为观察项。用户已给有条件验收并指示“继续下一步”；写作细节列为 S-377。

### 第 20 步生产切换（进行中）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-382（切换） | 切换后 15:36 旧 api_server 与旧 Node 微信桥又出现。 | kevin 用户 crontab 里仍有 `kb-agent managed cron` 块：旧 health_guard（重启旧 API 并调 channels/watchdog 拉起旧桥）与 `@reboot start.sh`。 | 备份后删除该 managed block；杀掉新拉起的旧 api_server/Node 桥；确认 8766/8767 无监听、legacy_bridge.reachable=false；旧 worker 的 18 条 rag-stack cron 行保留。 | 已修。 |
| S-383（切换） | 新 `/healthz` 返回 `code:0`，不是旧 `status:ok`；新 health_guard/restart_app 若按旧口径会每 2 分钟误重启。 | 新 health_guard 初稿沿用旧 probe。 | 改为判 `"code":0`；手动运行新 guard EXIT=0、心跳写入、无重启日志。 | 已修；服务使用中。 |
| S-384（切换） | 旧 doctor 切换后报 `api:8766/app/api_server/索引` 失败并每 30 分钟告警。 | 旧 doctor 检查旧主站/API；第 20 步已停旧服务。 | 新增 `scripts/doctor.py`：保留旧 worker 检查、去掉旧主站/API 项、新增新主站/版本/知识索引/socket/旧 worker 心跳；cron 改指新 doctor。 | 已修。 |
| S-385（文档） | 手册第 20 步写 `/api/product/version`，实际规范路由为 `/api/version`（ROUTE-MAP 第 39 行）；`/api/product/settings/status` 亦非实际路由（实际 `/api/settings/status`）。 | 手册字段沿用了旧称呼，与实际路由表不一致。 | 切换验证按 `/api/version`、`/api/settings/status` 等规范路由执行；记录此差异，不改业务路由以免制造双入口。 | 记录。 |

**第 20 步切换证据**：`docs/evidence/step-20/SWITCH.md`、`backup-snapshots.txt`、`migration/`、`health-after.json`、`ask-after.json`。G6 仍未通过：微信已扫码、文字/图片通过；Word 文件待用户复验；另一台电脑入口、G6 独立复核、用户最终确认待做；正式回退演练已完成（23 秒往返）。

### 第 20 步 G6 渠道缺陷修复（2026-12-20 16:11）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-386 | 微信 Word 附件只到元数据；Agent 附件工具报「该文件类型无法由模型读取」，doc_read 按文件名找不到。 | 新 OpenClaw 适配器未落可读收件箱；kb_core 缺 AGENT_IM_INBOX；artifact_reader 不支持 Office。 | 适配器在 KB_AGENT_IM_INBOX 下按旧桥口径落盘；config 恢复目录配置；artifact_reader 支持 docx/pptx/xlsx；用户此前失败的 Word 从 monitoring 恢复并实测读回 5581 字。 | **保留（手册第 15 步计划内必需项，`11.4`/`11.5`）**；M11 主链核对见 `docs/evidence/step-20/M11-S386.md`（生产库已有该 Word 的 run artifact；im_inbox 仅为旧 doc_read 兼容副本）；F6 已修；待用户 Word 复验。 |
| S-387 | 微信语音只带 SILK 音频，Agent 回复无法翻译。 | 原 Node 桥也只透传上游 voice_item.text；新链路无本地 ASR。 | 先越界加入本地 ProductVoiceService（faster-whisper/pilk），按 G6 纠偏已删除 voice.py/test_voice.py、workflow 语音分支、build_app 初始化、依赖与 KB_ASR_* 环境；systemd 模板与线上同步并重启验证。 | **计划外；已清理（`27bb599`）；生产 active、运行/配置/依赖无 ASR 残留；本地模型目录 464M 未接入（删除需用户授权）；G6 R1 成立**。 |
| S-388 | 用户称 Web UI 仍是旧对话框、设置页无智能体设置。 | 初判只核对了新壳/设置页，没有核对写作页模板；第 16 步实际复用了旧 `agent.html`，与手册 12.1 要求的新 `writing.html` 不符。 | 用户 17:00 明确要求立即替换；由 S-397 新建 `writing.html` 重做入口，删除旧模板/旧 CSS。 | 历史：S-397 浅色版已由 S-399 按用户 17:40 纠偏撤回；当前页见 S-399。 |
| S-389（G6 回归） | 渠道修复后的首次 `./scripts/check.sh` 退出码 1：ruff `E501 Line too long (137 > 120)` 落在 `test_workflow_message_fallback.py`。 | 新增断言写在一行里，超过 ruff 行宽上限。 | 拆成 `chain` 变量与断言两行；重跑 `./scripts/check.sh` EXIT=0，**748 passed + 54 passed**（证据 `docs/evidence/step-20/check-g6.log`）。 | 已修。 |
| S-391（G6 F2） | 线上 `kb-next.service` 比仓库模板多 5 行 `KB_ASR_*`/`KB_AGENT_IM_INBOX`。 | systemd 环境改动未回写仓库模板。 | 清理 S-387 时同步：模板保留 S-386 所需 `KB_AGENT_IM_INBOX`，线上删除 `KB_ASR_*`；`diff -u` 无差异并重启。 | 已修（`27bb599`）；证据 `systemd-sync-g6.txt`、`g6-cleanup-health.txt`。 |
| S-392（G6 F3） | 设置→模型 Provider 始终显示“未设置 Key”，接口实际 `api_keys_set=true`。 | `settings-agent.js` 读不存在的 `p.api_key_set`。 | 前端改读 `p.api_keys_set`；补 `public_provider` 契约断言与静态字段检查。 | 已修（`a69eb60`）；定向 46 passed。 |
| S-393（G6 F5） | 文档写“旧 worker 15 条 cron”，无筛选口径，与实际不符。 | 切换时未按 rag-stack 行核对计数。 | 统一改为“切换前 21 条动作行，现值 22 条，保留 rag-stack 行 18 条”；SWITCH.md 补文末更正；不改 crontab。 | 已修；见 HANDOFF/施工计划 v1.18/SWITCH 第 8 节。 |
| S-394（G6 F6） | 损坏 Office 在 `mode='native'` 抛裸 `BadZipFile`。 | Office native 分支未包异常转换。 | 与 text 分支一致包装为 `ArtifactError('artifact_office_unreadable', 422)`；补 text/native 两模式断言。 | 已修（`4105190`）；全量 check 746+54 passed。 |
| S-395（G6 F7） | `ROLLBACK.md` 只有演练记录，缺可直接照抄的命令和索引保存/恢复说明。 | 演练只记录结果，runbook 未落盘。 | 补 A–G 可执行段：回退前检查、停新启旧、校验、恢复新产品、知识索引 staging/保存、长期入口/cron 回退、渠道边界；标注已演练/未演练。 | 已补；B/C/D 已演练，E/F 标注未在本轮执行。 |
| S-396（G6 R2 纠偏） | 原 G6 记录把 S-386 整体记为越界 blocker。 | 复核按现场口头判断暂停，未按手册第 15 步/计划 v1.17 分类。 | 新增 `REVIEW-CORRECTION.md`，保留原记录不改；按手册确认 S-386 计划内，R1 成立；独立 G6 重新复核。 | 纠偏说明已落盘；G6 独立复核结论待做（不写 G6 通过）。 |

### 2026-12-20 17:00 用户指令：替换旧对话窗口

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-397 | 飞牛桌面能打开知识中枢，但对话窗口仍是旧智能体；用户要求立即换掉，“这是现在我们第一件大事”。 | 第 16 步实现未按手册 12.1 把旧 `templates/agent.html` 改造成新的 `writing.html`，`/writing` 直接渲染旧页并叠加浅色 CSS；旧专用 CSS 仍在活动路径。 | 新建 `writing.html`（新顶栏、运行状态、首屏、消息/工作轨迹/工具/文件卡、输入坞、对话记录抽屉、素材面板、移动端断点）；`/writing` 改渲染新页；主壳导航/标题改“智能体”；删除旧 `agent.html` 与 `agent-embed/light/premium.css`；保留全部会话/附件/素材/SSE `role_progress`。 | 已修（`5b2f8c1`）；check **746+54**、UI audit **100 项 FAIL:0**、matrix agent **5 档 FAIL:0**、smoke_step16 EXIT=0；生产已重启到 `5b2f8c1`，模型已连接/知识库 5,818 份、console/pageerror 0；证据 `docs/evidence/step-20/NEW-AGENT-UI.md`、`agent-ui/`。**历史：该浅色“智能体”版已被 S-399 按用户 17:40 纠偏撤回。** |
| S-398 | 17:23 重新登录飞牛桌面后没有“知识中枢”图标；应用中心已安装列表显示“知识中枢 启用”，`appcenter-cli status trim.knowledgehub` = `start`（16:55 复核时是 `running`）；服务本身 active、`/writing` 可打开。 | 17:21 新页上线时 `restart_app.sh` 直接 `systemctl restart kb-next`；App Center 30 秒探活撞上 17:21:21 的 `cmd/main status` 返回 `S 3`，把应用判成停止并停止探活，状态落到 `start`；两条重启路径重启后都没有恢复 App Center 状态。 | 17:26 执行 `appcenter-cli start trim.knowledgehub` 恢复 `running`（PID 不变，幂等）；新增 `scripts/fnos_appcenter.sh`，`restart_app.sh`/`health_guard.sh` 重启成功后恢复状态；`3dcc38f` 在 `health_guard.sh` 每两分钟巡检兜底；`doctor.py` 新增“飞牛应用入口”检查。 | 已修（`458d6d5` + `3dcc38f`）；生产 `status=running`，桌面图标恢复，双击图标打开 `/writing?embed=1`（当前为恢复后的智能写作页，console/pageerror 0）；check **746+54 EXIT=0**；stub 覆盖 3 场景；LAN 地址 `https://192.168.1.18:5667` 新登录验证；**真正另一台电脑实机与用户最终确认仍待做**；证据 `docs/evidence/step-20/ENTRY-APPCENTER.md`。 |

### 2026-12-20 17:40 用户纠偏：恢复智能写作页与模型选择

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-399 | 用户 17:40 指出：①不能擅自把“智能写作”改叫“智能体”（智能体只是俗称）；②新对话窗口是浅色大改版、上面堆很多字，应该照原来的样子或 LangBot 样式；③模型选择要放在输入框下面、可选，主模型继承知识中枢系统设置，能再加其他模型，用于对话和写作。 | S-397 未按手册 12.1 复用旧 `agent.html` 和配色，另做浅色新页并改名；模型选择后端已有 `GET/POST /api/chat/models` 与 `model_uuid`/`writing_model_uuid`，但写作页始终没接入；`/api/chat/stream` 不能区分未传与显式空值，无法清掉会话模型；写作页链接 `_top` 在飞牛三层嵌套下会替换最外层桌面。 | 恢复 `5b2f8c1^` 的原 `agent.html` 与三份旧 CSS（文件仍 `writing.html`）；导航/页面/设置分组/消息角色统一“智能写作”；去掉旧更新按钮与陈旧提示，就绪时隐藏 readiness；输入框下方加模型栏（默认继承系统设置、选项来自系统设置、`管理模型` 入口 `_parent`）；请求同时传 `model_uuid`/`writing_model_uuid`；stream 用 None 表示未传、空串表示显式清空；补单测、smoke/audit/matrix 断言。 | 已修（`73e40f4` + `4241f52`）；check **747+54 EXIT=0**；smoke **49/49 PASS**；UI audit **100 项 FAIL:0**；matrix **100 行 FAIL:0**；浏览器 mock 验证选 m-extra 两个字段均 m-extra、选默认均为空串，console 0；FnOS 生产全新登录验证页面/标题/模型栏/设置入口且不再出现“智能体”；证据 `docs/evidence/step-20/WRITING-REWORK.md`、`writing-rework/`；**待用户验收**。 |

### 2026-12-20 施工纪律纠偏

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-390（纪律） | 第 20 步现场把手册 V9 未要求的本地 Whisper 当作本步修复；用户质疑后，又把手册第 15 步明确要补的微信入站文件修复误判为“越界”，并提出重画路线。 | 范围判断依赖智能体记忆与临场讨论，未把 v1.2 方案、开发手册、施工计划作为每步的强制输入；先行动、后对照。 | 施工计划 v1.17 新增 §0 开工硬闸门并改写 §2/§6/§7；AGENTS.md 写入硬闸门；HANDOFF、施工计划与台账更新口径；每步开工先写开工卡六项。 | 硬闸门与口径已提交（`58cb67d`、`837cef7`）；G6 纠偏开工卡已落盘；S-387 已清（`27bb599`）；R2 纠偏见 S-396/review-correction；G6 独立复核待做。 |

### 2026-12-20 18:12 用户后续指令：界面观感与 S-377

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-400 | 用户看恢复后的“智能写作”页后反馈“太丑、问题比较大”；但要求先继续做、把闭环做完，界面后面再详细商量。 | S-399 仅按 17:40 指令恢复原页与模型选择，没有做观感重做；用户主动把设计讨论后置。 | 本轮不改界面；等用户给出原页/LangBot 精简等方向后再处理。 | 已登记，待用户详细商量；不阻塞 S-377。 |
| S-401（S-377 第一轮） | 用户验收样张排版不严谨：成品使用默认微软雅黑 11pt/1.5 倍行距；标题“关于……”缺发文机关“安全环保部”，正文首行又重复一遍；主送机关有首行缩进，落款/成文日期没有右对齐。 | `pack` 对所有文种都传 `doc_write(style='default')`，已有 `gongwen` 版式未用；标题由 `_title_of(spec)` 从任务原话派生，与正文首行不一致；`doc_write` 没有主送机关入参，落款/日期被当普通正文段落。 | `pack` 按文种选 `gongwen`；标题取正文首行正式标题并去重；提取主送机关、落款、成文日期，分别顶格/右对齐；`gongwen` 标题改 2 号小标宋、不加粗，一级标题左对齐；打包后新增 `format_audit`，smoke 增三项格式检查；补单测。 | 已修并上线应用代码 `d06a87d`（生产重启，健康检查 200，App Center running）；check **747 passed + 57 passed**，EXIT=0；真实 pass/fail 冒烟均 PASS，format_audit pass；证据 `docs/evidence/step-20/s377/`。真实生产知识库检索、模板/五角色强化、3–5 稿用户验收仍待做。 |
| S-402（S-377 生产检索首稿） | 旧验收样张是 `retrieval=False` 的测试稿，无法证明生产写作会经过知识库；生产此前也还没有写作 case。 | 冒烟脚本硬编码 `retrieval=False`；生产默认 `retrieval=True` 但未真实跑过写作。 | 通过生产 `/api/chat/stream`（`retrieval=true`，`profile=notice`）真实跑第 1 稿，核对 route/素材/版式/终审。 | 已跑通：`libs_used=["用户提供资料","内部私有库"]`，素材 17 条（用户 1 + 内部 16），`retrieval_error` 空，`format_audit` pass；会话与 case 保留。终审 pass 但有 4 条 warn，内容/召回质量仍未完成；证据 `docs/evidence/step-20/s377/prod-kb/`、`S377-prod-kb.log`。 |

## 2026-12-20 19:31 用户范围纠偏：恢复旧知识中枢，仅保留智能体（S-403/S-404）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-403 | 用户发现知识中枢整个菜单/页面被换掉，旧“对话记录”入口消失；用户明确“只做智能体替换”，要求恢复到 2026-12-20 01:00 前旧站并保留智能体改动。 | 2026-12-20 01:36 第 16 步用户壳把整套菜单/页面做进 kb-next；15:39 第 20 步生产切换把旧 kb-app 停用；智能体核心与旧站页面未分离。 | 旧 v0.0.109 UI 以 `kb-app-legacy` 跑 8770、旧 `kb-api` 跑 8766、新智能体核心保持 8765；`kb-next-gw` 只把 `/agent`、`/writing`、`/api/chat/*`、`/api/agent/materials*`、`/api/model/status`、`/api/product/*`、`/api/writing/*`、`agent-premium.css` 路由到新核心，其余回旧站；App Center 生命周期和健康守护同时管理旧站+新智能体。 | **已实施（混合入口）**：旧首页/对话记录/旧 `/api/conversations`、`/api/stats`、`/api/models` 走旧站并经 socket 验证；新 `/api/chat/models`、`/api/model/status` 走新核心；新核心 PID 637667 未变；kb-api/kb-app-legacy/kb-next/kb-next-gw active，App Center running；旧数据未覆盖，新智能体数据已备份（`agent-restore-20261220-1915`）。浏览器可视复核未完成（Chromium 缺失）。证据 `docs/evidence/step-20/HYBRID-RESTORE.md`。 |
| S-404 | 旧站“系统设置”里旧智能体的模型服务/技能库/手机配对仍指向旧实现；新智能体的模型/渠道/流程/角色/插件/权限设置页尚未接回旧站。 | S-403 先把旧知识中枢 UI 和“智能写作”页恢复，设置层仍沿用旧站入口；新智能体设置页原属新壳，未拆出。 | 只替换旧站中属于旧智能体的设置项为新智能体设置页/入口；旧站知识生成、目录同步、图谱、评估等设置保持旧版。 | **已修复（2026-12-20 20:10）**：旧站设置加入“智能写作”六节，旧模型服务/技能库/手机与配对可见入口移除；六节以 iframe 懒加载 `/agent-settings?embed=1&only=agent#<节>`，新壳导航/顶栏/设置标签在嵌入态隐藏；旧站“保存全部”不再回写 `ai.model`。验证：kb-next check 747+57、旧站 settings_check 5 档全 ok、旧站 audit settings `FAIL: 0`、六节 iframe 6/6 且 console 0 error、网关 200、微信渠道 running。证据：`docs/evidence/step-20/s404/`。 |

## 2026-12-20 20:28 用户报障：8765 局域网入口打不开（S-405）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-405 | 用户打开 `http://192.168.1.18:8765` 连接失败。 | 第 20 步把新核心限制在 `127.0.0.1:8765`、`kb-next-gw` 只监听 Unix socket；用户熟悉的旧 LAN 直连入口没有保留。 | 复用现有 `kb-next-gw` 进程，增加可选 TCP 直连监听（`KB_GATEWAY_TCP_HOST=192.168.1.18`、`KB_GATEWAY_TCP_PORT=8765`）；局域网 8765 根路径走旧站+智能写作混合路由且不带 `/app` 前缀，核心仍 `127.0.0.1:8765`，飞牛 socket/5667 不变；不新增服务、进程、端口。 | **已修（2026-12-20 20:38）**：用户地址 `/`、`/writing`、`/agent-settings`、`/api/version`、`/api/conversations`、`/api/chat/models` 全 200；旧站菜单 `conv`/`env` 保留，Chromium console/pageerror 0；监听 `192.168.1.18:8765`（网关）与 `127.0.0.1:8765`（核心）；四服务 active、App Center running；`test_gateway.py` 1 passed、`check.sh` 747+57 EXIT=0。提交 `0e779b4`；证据 `docs/evidence/step-20/s405/`。约束：绑定当前 NAS 局域网 IP，IP 变化需同步改 systemd。 |

## 2026-12-20 21:00–21:44 第一版收口后的用户补充（S-406/S-407）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-406 | 用户指出“最近对话”栏无法收起，占着位置；要求在最近对话处加开关，一点收起、再点弹出，让对话框变大。 | 嵌入旧知识中枢时桌面端 `#top` 与 `.side-head` 被隐藏，没有可见的收起入口；收起后正文列默认仍固定 760px。 | “最近对话”标题加 `#sideToggle`，收起后主区左侧保留“最近对话”门把手 `#sideOpen`；嵌入态用独立 localStorage 状态；桌面收起时正文默认放宽到 920px；修 1024 下入口被正文拖拽条挡住和首次宽度测量过早。 | **已完成并上线（2026-12-20 21:38）**：生产 1440/1024/768/390/320、独立/嵌入页及旧壳 iframe 巡检 **11/11 PASS**；console/pageerror 0；旧抽屉行为保留；不新增进程/端口。提交 `78f3a43`、`10211ee`；证据 `docs/evidence/step-20/writing-sidebar/`。 |
| S-407 | 用户要求把模型选择等从输入框下方移到输入条回车确认前；在素材后加“技能”按钮，点击列出技能可选。 | 模型栏仍在输入框外单独一行；写作页无技能入口，发送请求不带 skill；网关未把 `/api/skills` 路由到新核心。 | 模型栏移入 `.bar` 且在发送按钮前；素材后加技能按钮、技能列表浮层、已选提示；发送携带 `skill`，`/api/chat/stream` 透传到对话/写作，`ProductSkillPreloader` 按 explicit 注入；旧写作 Workflow 自动补 skill 参数；网关转发 `/api/skills*`。 | **已完成并上线（2026-12-20 21:40）**：check **753+57** EXIT=0；生产输入条巡检（5 档×独立/嵌入、选中技能、请求携带、无溢出/报错）**10/10 PASS**；audit quick `FAIL: 0`；smoke_step16 RESULT PASS；生产 `/api/skills` 返回 12 项。提交 `bcacfe1`；证据 `docs/evidence/step-20/writing-composer/`。小屏隐藏模型文字标签/管理链接与素材/技能文字，保留图标控件。 |

## 2026-12-20 21:50–22:05 侧栏与输入框观感反馈（S-408/S-409）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-408 | 用户反馈“收起”按钮是图标，不直接；收起后小浮条不够明显，用户容易以为历史对话没了。 | S-406 只做了图标按钮和顶部小胶囊；没有把“这里还有历史对话”的信息放在收起状态。 | 收起按钮改带“收起 ‹”文字的胶囊；收起状态改全高 32px 左侧竖条，含历史时钟图标、竖排“历史对话”、最近对话条数徽标和展开箭头；竖条在布局内，不挡正文；条数随 `/api/chat/sessions` 更新。 | **已完成并上线（2026-12-20 21:55）**；用户确认竖条方案后要求保持不动。生产侧栏巡检 **11/11 PASS**（含“历史对话”文字与竖条高度）；提交 `ed98033`；证据 `docs/evidence/step-20/writing-sidebar/`。 |
| S-409 | 用户认可竖条，但要求收起按钮颜色更醒目；文字输入框与上方对话区融为一体，不易发现。 | 收起按钮是透明描边胶囊；`#box` 仅 1px 浅灰描边和淡阴影，和纸面背景区分弱。 | 收起按钮改深蓝底白字；`#box` 改 1.5px 金色描边 + 柔和外环 + 更深阴影，聚焦时切深蓝；历史对话竖条按用户要求保持不动。 | **已完成并上线（2026-12-20 22:05）**：生产 `check_writing_sidebar.py` 11/11、`check_writing_composer.py` 10/10 PASS；check **753+57**；audit quick `FAIL: 0`；截图见两组 evidence；提交 `3694f96`。 |

## 2026-12-20 23:15 智能写作多智能体改版（S-410/S-411）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-410 | 用户担心 8 个智能体串行会变慢。 | A5/A6 结构审与事实审在 LangBot Workflow 中只能顺序执行，当前引擎为单路径串行。 | 已采用：A2/A3 并行准备（单进程 asyncio）、需求/方案/证据结果复用、执行阶段不再重复检索、各角色只交短契约（除主笔外不重写全文）、每角色可选模型、访谈每题推荐答案；第二轮 22B 新增 `product.writing.review.parallel` 操作，A5/A6 保持独立输入、经 `asyncio.gather` 并发执行，门禁与两轮不变。 | **已实施；22B 已补齐 A5/A6 并发**（2026-12-21，`writing=v3`，提交 `ba72ba5`）：A5/A6 角色配置保留，旧 v2 Workflow 自动迁移并备份；`test_writing.py` 21 passed，全量等价 767+62 passed；受控 2×0.25s 实测 0.256s。真实模型耗时待 22C/22E；证据 `docs/evidence/step-22/parallel-review.md`。 |
| S-411 | v1→v2 升级会改变写作角色提示词。 | 角色责任重划（修订移到终审前、盲审、方案/证据契约），旧提示词不能直接适配新契约。 | 旧 v1 图完整留档为 `writing-workflow-v1-backup.json`（产品数据根）；迁移保留模型/只读工具/超时，提示词按新契约升级；旧 case 与执行记录保留。 | 已实施（生成备份与迁移路径在 `ensure_workflow`）。 |


## 2026-12-20 23:55 新流程首份真实成稿的标题/文件名（S-412，属 S-377 质量专项，本次只登记）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-412 | 多智能体新流程真实成稿（案例 `33c954fec48e468d85d5b60cf13cfe65`）第一段仍是任务原话“以华东公司名义写冬季安全生产培训通知2026年12月22日上午9:00在办公楼三…”，随后才出现文号占位与正文标题“华东公司关于举办2026年冬季安全生产培训的通知”；文件名也沿用任务原话。 | 方案把发文字号占位放在正文前，A4 正文首行不再是正式标题；S-401 的标题去重只取正文首行，文件名仍取 `_title_of(spec)`（spec 只有 task_text）；新方案标题未进入打包标题/文件名。 | 不在本次第 21 步顺手修（计划范围仅为访谈/8 角色/确认门/设置；S-377 写作质量专项已由用户后置）。建议下一轮 S-377：A4 固定首行方案标题，文号移出版心或由打包层统一处理；打包层优先用方案标题，文件名同样。 | 已复核：切换新提示词后最终真实样张首段为正式标题、文件名为方案标题，问题未复现（2026-12-21 00:15，会话 `49f0a995…`）；旧样张保留为历史反例，后续 S-377 可用新样张。 |

## 2026-12-21 发版完整性修复（S-413/S-414）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-413 | 旧仓 0.0.110 单独打包后，系统设置的六个“智能写作”节全部 404；新智能体、混合网关都不在包内。另一端的干净启动结果为 `SETTINGS: FAIL 5`。 | 新智能体在独立的 `kb-next` 仓，旧站设置 iframe 指向只存在于新智能体的 `/agent-settings`；生产靠 NAS 上的网关拼接，旧 FPK/macOS 打包只打旧仓，未做完整交付。 | 停发 0.0.110；保留历史用 `git subtree` 把 `kb-next` 纳入 `rag-stack/kb-next/`；FPK/macOS 安装器纳入新智能体运行时与依赖；启动器统一拉起旧 API/旧站/新智能体/混合网关（8766/8770/8771/8765）；旧 Node 通道停用；构建前后用 `deploy/check_release_integrity.sh` 拒绝缺件出包；门禁补版本一致与 FPK/macOS 启动器检查（`start_gateway` + `kb_gateway.py`）。 | **进行中（发版阻断）**：已快进合入本地 `master`（本交接 tag `handoff-lead-20261221-0330`）；本次修复版本定为 **0.0.111**，0.0.110 停发；源码、启动器、门禁与版本号已统一；2026-12-21 06:46 已完成两套全新 venv 的干净依赖安装和四组件启动验收（7 个入口 200，版本 0.0.111，设置 6 个 iframe 全加载，`/writing` 200，停止后端口释放）；07:13 在隔离栈用受控模型桩走通写前 3 角色与执行 5 角色，产出 5 个文件，下载均 HTTP 200 且 SHA-256 一致；07:30 旧站页面巡检 5 页无报错，门禁正反例 18/18 通过；剩余 FPK/macOS 重新出包安装、真实模型生稿与用户验收，未推镜像、未打正式包。 |
| S-414 | 新智能体 `KB_PROFILE=prod` 强制输出目录为 `/vol2/1000/输出文件/知识中枢输出文件`，数据根与文件登记默认值也写死 NAS 绝对路径；换机器/隔离数据根启动时 `ValueError`。 | 产品设置与文件服务把生产机路径当成硬编码默认值，安装包无法按自身数据根启动。 | 生产默认根改为发布树父目录；输出目录按环境变量→配置文件→共享盘→`<KB_ROOT>/exports` 与旧站同一套解析；文件服务生产默认根同步推导；保留生产显式环境变量路径。 | **已修（`0684d43`）**：新增可移植输出目录用例；`tests/product/test_dev_core.py`、`test_product_files.py` 共 **29 passed**；隔离数据根下 prod profile 成功启动；2026-12-21 06:46 已在全新 venv 的干净安装与四组件启动中复验。 |

## 2026-12-21 干净安装受控写作：标题/文件名兜底（S-415，已修）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-415 | 隔离栈受控写作的任务原话带逗号和“发给各生产单位：…”补充要求时，生成的标题把补充从句拼入：`关于举办2026年冬季安全生产培训的通知发给各生产单位：2026年12月22日上`；Word 文件已生成，但 `pack` 报“交付文件不存在”，未登记任何交付物。 | `pack._title_of` 的“要求从句”判定未覆盖“发给…”，标题含全角冒号；`pack._docx` 用 `r'(/[^\s：]+\.docx)'` 从中文摘要中取路径，遇到文件名里的冒号匹配失败，返回整段中文摘要；`_pack_pass` 把摘要当路径调 `_register_file`，交付失败。此外 S-412 旧样张还可能出现任务原话、文号占位和重复标题。 | 已修（2026-12-21 22A，提交 `cbcbfa0`）：标题按已确认方案 `plan.title` > 正文正式标题 > 任务原话兜底；`_title_of` 把“发给/报送/抄送”等当要求从句并去“以…名义”引子；`_settle_title` 清除正文开头任务原话、发文字号占位和重复标题；`_safe` 过滤全角冒号，`_output_path` 支持文件名全角冒号；产品层传 `prep` 给打包；A4 提示词要求首行写正式标题并同步 Workflow JSON。 | **已修（22A，`cbcbfa0`）**：`test_writing_gongwen_pack.py` 8 passed，写作定向 35 passed，真实 S-415 案卷 `661ce0c…` 与 S-412 旧案卷 `33c954f…` 复验标题/文件名正确、首段无任务原话/文号、`format_audit` pass；证据 `docs/evidence/step-22/title-fallback.md`。 |

## 2026-12-21 干净安装页面巡检：文档库目录缺失（S-416，已修）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-416 | 空数据根干净安装后打开“文档管理”，页面显示“读取失败：目录不存在”；浏览器实测 `GET /api/fs/list?path=` 返回 400，console.error 1 条。 | 旧站 `fileops.ROOT = config.WORKDOCS_DIR = sources/workdocs`；FPK `_ensure_dirs` 只建 `sources` 不建 `sources/workdocs`，FPK/源码 `run.sh` 与 macOS `env.mac.sh` 也未创建；干净安装/隔离数据根下该目录不存在。 | `deploy/fpk/cmd/package` 建 `${PKGVAR}/sources/workdocs`；`deploy/fpk/payload/run.sh`、`deploy/install.sh`、`mac/env.mac.sh` 启动前建 `workdocs`；完整性门禁新增 `workdocs` 检查，正反例 18/18；重跑旧站页面巡检。 | **已修（代码快照 `4584210`）**：重启后 `sources/workdocs` 自动创建，`/api/fs/list?path=` 返回 200；`verify_pages.py` 检查首页与 5 个页面，console/pageerror/HTTP>=400 均为 0；`pages.json`、`verify-pages.log` 见 `docs/evidence/release-integrity/clean-install/`。macOS 脚本只做源码/门禁检查，未在 Mac 实机执行。 |

## 2026-12-21 发布树验收样张缺失（S-417，已修）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-417 | 在 `rag-stack/kb-next` 发布树运行 `test_writing_gongwen_pack.py` 时，`test_format_audit_catches_the_accepted_sample_defects` 因缺少验收样张报“未找到可检查的 Word 文件”；发布树的新克隆无法跑通 `check.sh`。 | 测试依赖的 `docs/evidence/step-19/user-acceptance/notice/关于2026年冬季安全生产培训的通知_定稿.docx` 在原工作区存在，但 `.gitignore` 含 `*.docx`，subtree 合并时未纳入版本库。 | 从原仓库原样补入发布树并强制纳入版本库（sha256 `233859c14cf6bc20f6106a45c30846a362e6f528fea9f4cc17c5305b00b35657`）。 | **已修（提交 `4d1a51c`）**：`test_writing_gongwen_pack.py` **8 passed**；证据 `docs/evidence/step-22/title-fallback.md`。 |

## 2026-12-21 智能写作第二轮 22D/22F 与真实运行（S-421–S-424、S-426、S-428）

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-421 | 访谈第 1 轮时“确认并开始写作”按钮已出现。 | `#prepBar .prep-btns{display:flex}` 覆盖 `hidden`。 | 加 `.prep-btns[hidden]{display:none}`；巡检补 `prep`/`confirm` 两态。 | **已修（`33608fa`；巡检 `18794a6`）**：62 项 pass，见 `docs/evidence/step-22/writing-ui/README.md`。 |
| S-422 | 真实并发双审报“并发双审缺少 Workflow 运行时”。 | 并发操作拿不到当前 Workflow 的 runtime/message。 | `workflow_context.py` contextvar，`call_application_operation` set/reset，`review_parallel` 取当前 Workflow 传入。 | **已修（`33608fa`）**：真实 A5/A6 completed，证据 `docs/evidence/step-22/real-run/failed-review-20261221-1041/timing.json`。 |
| S-423 | 终审未通过仍显示“全部完成 · 8/8”。 | 打包失败结果未回传，流水线只按 8 角色是否执行完判断。 | `run()` 增加 `outcome`；`apply_run_end` 失败优先；页面显示“未通过 · 已完成 8/8”与未通过文件。 | **已修（`18794a6`）**：失败案 `b4b79f85...` 与界面 `failed` 态验证，证据 `writing-ui/README.md`、`real-run/README.md`。 |
| S-424 | 每次写作都出现 `LangBotModelBridge._invoke` 未 await 警告，规格同步模型补全永远跳过。 | `spec.py` 在事件循环线程同步调用 bridge，bridge 抛错并丢弃协程。 | 未修，只在根仓台账登记（计划外；会增加一次模型调用）。 | **已知未修**。 |
| S-426 | 22C 隔离实例模型请求间歇 500，22C 仅完成 1/5。 | 未定位；同输入手动/聊天/直连成功，生产日志无同类错误。 | 用户 11:37 确认切生产；11:40 生产已切到合并源码，22C 5 稿在直连环境补跑。 | **生产已闭环 / dev 环境问题保留**，证据 `docs/evidence/step-22/production-22c/README.md`。 |
| S-428 | 22C 生产工作方案两轮终审失败：缺“技术路线”、缺两张表、正文残留内部批注；其余 4 份已通过。 | 写前提示词允许替换 profile 章节、要求 Markdown 表格、把编写口径和未确认假设写进 `must_include`；`_brief` 把开放问题/风险交给主笔。 | A1/A2 提示词硬约束；`_brief` 剔除开放问题/风险/检索清单；`PREP_AGENT_VERSION=20261221-3` 迁移旧默认；补测试。 | **已修并验证（`6cefdb5`）**：生产复跑工作方案 `0142737170fb4a3bb39b6e6a57bb777e` 通过；`check.sh` 781+62 EXIT=0；失败案 `production-22c/failed-plan-eef01b0b/`。 |

> S-425（数据根冒烟依赖已删 dev 目录）和 S-427（自动快照带入 dev 输出）属于测试工具/仓库边界，完整记录见根仓 `docs/ISSUES.md`。
