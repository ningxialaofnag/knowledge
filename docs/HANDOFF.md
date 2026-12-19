# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 17:10**（产品版本 0.1.0-dev.1；第 5 步通过，标签 `handoff-lead-20261219-1710`）

## 当前状态

- **第 5 步通过（26 个 Host 工具 + 文件产物登记）**：`HostToolLoader` 把 `kb_core` 26 个工具接入 `ToolManager` 的 host 源；`ToolManager.initialize()` 的 6 个 loader（native/host/plugin/mcp/skill/platform）在最小 stub 下全部初始化并 shutdown；`ProductFileService` 登记 `doc_render` 等文件产物。
- 独立验收三轮通过：最终代码 HEAD `3c2c37a`，H-1/H-2/M-1/M-2/M-3/M-4 与 L-2/L-4/L-5/L-6 全部关闭，无 blocker/high/medium 遗留。`./scripts/check.sh` exit 0：**69 passed**（product+native）+ **53 passed**（kb_core+legacy）；ruff 全过、`check_no_flask` 69 个 `kb_core` 文件、`check_no_cloud` 78 个产品面文件均 0 违规；M-4 目标用例连续 200 次 0 失败。
- 26 工具实调（独立根）：26/26 可列出，31 次调用（25 ok / 6 ERROR），schema 0 失配，10/10 错误探针、路由全 True、0 次 8765/8766 自调用；真实知识根 `kb_search` 命中 5 条、`kb_stats` 10356 文档 / 107122 块 / 6186 知识页。详见 `docs/evidence/step-5/verify.md`。
- 旧 `rag-stack` 0.0.109 仍在生产运行（8765 `status=ok`、8766 `health ok`、kb-app/kb-api/kb-gw 均 active）；旧仓库 `2a6838e`、工作区干净；本步未改旧业务代码/数据/服务/入口，未打 fpk，未推镜像。

## 本步交付（第 5 步）

| 项 | 结果 |
|---|---|
| Host 工具源 | `src/langbot/pkg/provider/tools/loaders/host.py`：`HostToolLoader` 暴露 26 个 `kb_core` 工具；名称/描述/参数/权限/路由取自 registry，执行经 `ToolManager` 统一入口 |
| 工具管理器 | `ToolManager` 接入 host 源；无 source_ref 的 fallback 顺序按代码为 `native→host→plugin→mcp→skill`（platform 无 fallback 分支）；进度/结果/错误口径统一 |
| 文件产物登记 | `src/langbot/pkg/product/files.py`：`ProductFileService` 元数据登记（不复制字节），按 `(path, role, conversation_id)` 槽位；内容变化追加新记录并将旧 active 标 `superseded_by`；索引原子写 + `RLock` + `flock` |
| 依赖 | `pyproject.toml`/`uv.lock` 补齐宿主运行依赖（sqlalchemy/regex/mcp/aiocqhttp/xxhash 等）；`mcp` loader 循环导入消除（常量移到 `loaders/constants.py`） |
| 测试 | 新增 `tests/product/test_host_tools.py`、`test_product_files.py`、`test_step5_fixes.py`，补 `tests/kb_core/test_long_doc_need_only.py` 与 registry 测试 |
| 证据 | `docs/evidence/step-5/`：`verify.md`（三轮）、`verify_host_tools.json/.log`、`verify_round2_fixes.*`、`verify_round3_fixes.*`、`check-round3.txt`、`m4-repeat-200-round3.txt`、`m3_toolmgr_init.log` 等 |

## 本步实测修掉的缺陷

- **S-185（H-1）**：无模型端口时 `doc_revise`/`doc_long_write(need_only)` 报 `ERROR`，不再吞异常返回成功。
- **S-186（H-2）**：`doc_render` 渲染失败报 `ERROR` 且不登记；成功报告带真实 PDF 路径并交给文件登记。
- **S-187（M-1）**：同槽位同路径内容变化后旧记录标 `superseded_by`，每槽位单 active。
- **S-188（M-2）**：`web_search`/`std_check` 断网报 `ERROR`；平台不收录/查无与断网分开。
- **S-189（M-3）**：直接导入 mcp loader 不再循环导入，补 `xxhash` 等依赖；最小 stub 下 `ToolManager` 6 个 loader 全部初始化成功。
- **S-190（M-4）**：产物登记 `mtime` 守卫加 50ms 容差；目标用例 200 次 0 失败。
- **S-191（L-2）**：`check.sh` ruff 范围纳入 `provider/tools`，清理 I001/超长行。
- **S-192（L-5）** / **S-193（L-6）** / **S-196（L-4）**：失败文案单前缀、空规格报错、手册 `doc_check` 权限改 `write`。
- 逐条见 `docs/ISSUES.md`（S-185–S-197）与 `docs/evidence/step-5/verify.md`。

## 当前已知 / 偏差

- **S-194（L-1）**：`doc_read` 的图片 OCR 仍报 `ModuleNotFoundError: ocr_engine`，新核心未迁入旧 `ocr_engine`；不阻塞第 6 步，待后续资料/知识入口步骤迁移或给明确降级文案。
- **S-195（L-3）**：fallback 顺序以代码为准 `native→host→plugin→mcp→skill`，platform 无 fallback 分支（文档已澄清）。
- **S-197（L-7）**：部分标准联网失败时 `std_check` 整体 `ERROR` 属保留的严格口径，文案列明未核实项。
- **S-189**：真实 LangBot boot 复验按约定留第 6 步 G2；本步只证明最小 stub 下 `ToolManager` 可初始化。
- `kb_core.model_port` 仍为空：`/api/ask` 继续走诚实的抽取式降级；需要模型的 `doc_revise`/`doc_long_write` 现在如实报错，第 13 步注入模型后恢复。
- 第 4 步边界仍有效：产品核心同进程初始化 `kb_core`、停 8766 可用、无 8765/8766 自调用；`BuildAppStage` 的 `ap.kb` 等第 6 步产品入口切换到 LangBot boot 才实际执行。
- 旧后台解析/向量化 worker 仍未迁入；`kb_ingest` 只落收件箱。
- 第 9 步的 Skill/模板/规则/写 profile 原文件未迁；第 10/11 步前 `/api/v1/*`、`/mcp` 只是未挂载，不是已清退。
- `check_no_cloud.py` 第 5 步仍只扫描产品面。

## 下一步

**第 6 步**：主 Agent 内核收编 —— 内置 Runner、NativeHostAPI、Invoker 分流；禁用插件运行时仍能对话并调用知识工具。门禁 **V4 + G2 七项**：同进程 / 无 RPC / 无 8765-8766 自调用 / 工具 / 模型 / 账本 / 可回退。
验收以 `docs/施工计划-第二步智能体改版.md` 与手册 v1.2 第 6 章为准；S-189 的真实 boot 复验并入本步 G2。
