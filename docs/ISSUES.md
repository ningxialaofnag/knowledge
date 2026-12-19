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
| S-206 | 第 7 步 Web 写作分支和默认路由 Workflow 的写作分支还没有真实默认写作 Workflow 可调；`writing_runner=None` 时返回 `writing_not_ready`，路由 Workflow 写作分支只回提示。微信 Bot 绑定/实发也尚未开始。 | 手册明确把默认写作 Workflow 归第 8 步、微信渠道接入归第 15 步；第 7 步只做入口、路由、SSE 映射和产品 operation。 | 第 8 步注入真实 `writing_runner` 并更新路由 Workflow 写作目标；第 15 步绑定微信 Bot 并跑真实收发。 | 按计划边界（不阻塞第 7 步）；第 7 步已用替身验证 `role_progress`/`file`/`text`/`run_end` 映射与 transcript 不重复。 |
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
