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
