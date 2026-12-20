# 第 5 步独立验收（第二轮复验）· 26 个 Host 工具接入

日期：2026-12-19 16:56（Asia/Shanghai）
验收人：verifier（独立验收专员；未改实现代码、未 git commit，只写 `docs/evidence/step-5/`）
依据：`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md` 第 5 章、附录 A；`docs/施工计划-第二步智能体改版.md` 第 5 步；队长派发的复验任务 t6
上一轮报告：`round1/verify.md`（HEAD `a4b0c16` 时点，含当时 H-1/H-2/M-1/M-2/M-3 的原始发现）
第三轮复核（收口复验，t7）见文末「第三轮复核（收口复验）」小节。

## 结论

**是否通过第 5 步：通过（建议放行，无 blocker、无 high 遗留）。**

- H-1、H-2、M-1、M-2 四项收口复核 **全部通过**；第一轮报告的 high（H-1/H-2）与 medium（M-1/M-2）均已关闭，并有独立探针证据。
- 26 个工具的名称/描述/parameters/默认值/权限/路由 **无回归**；`./scripts/check.sh` 全绿（`68 passed` + `51 passed`，ruff/compileall/两项扫描通过，exit 0）。
- 新增 1 项 **medium（M-4）**：产物登记的 `mtime >= 调用开始` 守卫对文件系统粗粒度时间戳敏感，偶发漏登记（复现 190 次 1 次；定向测试 30 次里 1 次失败），会让 `test_step5_fixes.py::test_doc_render_success_report_contains_pdf_and_host_registers_it` 偶发红，`check.sh` 因而有约 2–3% 概率偶发失败。建议在最终合入前修掉（`_as_output_file` 加容差，一行改动），**不阻断第 6 步开工**。
- M-3（真实 `ToolManager.initialize()` 不能执行：缺 `xxhash` + `mcp` loader 循环导入）仍是第 6 步前置，未在本轮关闭（依赖提交 `f4398b5` 只补了 sqlalchemy/regex/mcp/aiocqhttp）。

### 四项收口一览

| 项 | 要求 | 复核结果 | 证据 |
|---|---|---|---|
| H-1 | 无模型端口时 `doc_revise`、`doc_long_write(need_only)` 返回 `ERROR:`；模型正常无改动仍 ok | **通过**：`ERROR: 模型调用失败，改稿没有完成：ModelPortNotConfigured…` / `ERROR: 模型端口尚未配置，无法解析需求并生成确认单：…`；`ScriptedPort('{"changes": []}')` → ok「原稿不需要改动（或模型没给出有效修改）。」；有效规格 → ok 确认单 | `verify_round2_fixes.json→H-1` |
| H-2 | 渲染失败返回 `ERROR:`；成功报告含 PDF 路径且 Host 能登记 | **通过**：本机无渲染器真实调用 → `ERROR: 排版预检没跑起来：…`；失败路径不登记；skipped 文案保留；成功路径报告含 `PDF 文件：<abs path>`，Host 登记 1 条（size/sha/路径与磁盘一致、`current=true`）——但受 M-4 偶发影响 | `verify_round2_fixes.json→H-2`；`verify_render_registration_flake.*` |
| M-1 | 同路径覆盖后旧记录 `superseded_by` 指向新记录、list/get 可查、`status.active` 正确、并发语义 | **通过**：A→B→C 链、幂等、回退生成新记录、旧链不被改写、跨会话槽位隔离、重开持久化、list 分页；Host `doc_write`→`doc_add_image` 就地覆盖旧记录指向新记录；线程/双实例/跨进程（14 独立 + 8 条共享链）全部保持「每槽位单 active、单根线性链」 | `verify_round2_fixes.json→M-1`；`verify_host_tools.json→file_registration` |
| M-2 | 断网时 `web_search`/`std_check` 返回 `ERROR:`；JGJ 不收录、GB/T 查无不误报断网 | **通过**：断网模拟 → `ERROR: 联网检索失败…` / `ERROR: 联网核验失败：标准核验：联网不通，1 个标准号未核实`；JGJ `offline=false, network_failed=0, unverified=true, all_current=false`、note「平台不收录…（不是网络故障）」；GB/T 查无 `state=查无`、不 ERROR、`all_current=false`、doc_check 记 `std_not_found`；真实网络 GB/T 22239-2019 → 现行 | `verify_round2_fixes.json→M-2`；`verify_network_failure_path.json` |

## 验收环境与基线

| 项 | 值 |
|---|---|
| 仓库 | `/vol2/@appdata/trim.knowledgehub/kb-next` |
| HEAD | `3673465` 第 5 步收口（H-1/H-2/M-2）：模型端口与网络失败如实报错，doc_render 回传产物路径 |
| 含 | `e07d54e`（M-1 superseded）、`f4398b5`（依赖锁文件）、`a4b0c16`（HostToolLoader）、`e3c3235`（ProductFileService）、`64f6944`（第 4 步基线） |
| 工作区（验收全程） | 仅 `?? docs/evidence/step-5/`（本报告与证据）；`src/`、`tests/`、`pyproject.toml`、`uv.lock` 干净（`git-state-round2.txt`） |
| Python | 3.12.16（`.venv`） |
| 依赖（实测） | sqlalchemy 2.1.10 OK、regex 2026.12.19 OK、mcp OK、aiocqhttp OK、langbot_plugin OK、python-docx 1.2.0、PyMuPDF(fitz) 2.3、Pillow 13.0.0；**xxhash 缺失**；`langbot.pkg.provider.tools.loaders.mcp` 直接导入仍循环导入，`toolmgr` 可导入（见 M-3） |
| 写入隔离根 | `kb-next-dev/step-5-verify-ja72narh`（主脚本）、`step-5-round2-xh0cja9i`（收口探针）、`step-5-verify-*` / `step-5-netfail-*` / `step-5-render-flake-*`；均不写 `rag-stack/data`、不写生产路径 |
| 真实检索测试根 | 只读复用 `kb-next-dev/step-4-kb-root`（10356 文档 / 107122 块 / 6186 知识页） |

所有调用在独立进程、临时 `KB_ROOT/KB_DATA_DIR/KB_SOURCES_DIR/KB_OUTPUT_DIR/KB_AGENT_HOME/LANGBOT_DATA_ROOT` 下执行；`kb_core` import 前固定路径。

## 命令与输出摘要

| 命令 | 结果 | 证据 |
|---|---|---|
| `./scripts/check.sh` | exit 0；`All checks passed!`；`OK: 69 个 kb_core 文件`；`OK: 扫描 78 个产品面文件`；**68 passed**（product+native）；**51 passed**（kb_core+legacy） | `check-round2.txt` |
| `.venv/bin/python -m pytest tests/product/test_step5_fixes.py tests/product/test_host_tools.py tests/product/test_product_files.py tests/kb_core/test_tools_registry.py -q` | 首次 41 passed；保存的那次 `1 failed, 40 passed`；复跑 12 次全 41 passed；30 次循环 29×41 passed + 1 次失败（`test_step5_fixes.py::test_doc_render_success_report_contains_pdf_and_host_registers_it`，`KeyError: '_host_tool_files'`）→ 见 M-4 | `targeted-tests-round2.txt` |
| `.venv/bin/ruff check` host.py / files.py / test_step5_fixes.py / test_product_files.py / test_host_tools.py | `All checks passed!` | `targeted-tests-round2.txt` |
| `.venv/bin/ruff check src/langbot/pkg/provider/tools/toolmgr.py` | 3 条既有 `I001`（`check.sh` 的 ruff 范围不含 `provider/tools`；与第一轮基线相同） | `targeted-tests-round2.txt` |
| `.venv/bin/python docs/evidence/step-5/verify_host_tools.py`（重跑，第二轮） | exit 0；26/26 工具、31 次调用（25 ok / 6 ERROR）、schema 0 失配、10/10 错误探针、文件登记 6 条（5 current + 1 superseded，全部 ok）、路由全 True、0 次 8765/8766 | `verify_host_tools.json/.log` |
| `.venv/bin/python docs/evidence/step-5/verify_round2_fixes.py` | exit 0；29 个场景：**26 个判定通过 + 3 个观察项**（模型返回不可解析内容×2、部分断网口径×1）；0 个 8765/8766 连接 | `verify_round2_fixes.json/.log` |
| `.venv/bin/python docs/evidence/step-5/verify_kb_data_root.py` | exit 0；真实测试知识根 `kb_search` 命中 5 条（首条 58%）、`kb_stats` 10356 文档 / 107122 块 / 6186 知识页、`kb_list_folders` 空目录 | `verify_kb_data_root.json/.log` |
| `.venv/bin/python docs/evidence/step-5/verify_network_failure_path.py`（重跑） | exit 0；模拟断网：`web_search`/`std_check` 均 `registry_status=error`、Host 返回 `ERROR:` | `verify_network_failure_path.json/.log` |
| `.venv/bin/python scripts/extract_kb_core.py --target <临时目录>` + 逐文件对比 | exit 0；抽取 54 个文件；临时目标 58 个 `.py` 与 `src/kb_core` **58/58 字节一致**、different=[]、missing=[]；`src/kb_core` `git status` 前后为空 | `extract-idempotency-round2.txt` |
| `.venv/bin/python docs/evidence/step-5/verify_render_registration_flake.py` | exit 0；190 次调用中第 189 次复现未登记：`started_at - pdf_mtime = +2.30ms`、`extract_paths=[]` | `verify_render_registration_flake.json/.log` |
| mtime 时钟探针 | `/tmp` 4000 次紧贴写：1 次 `st_mtime` 比写前 `time.time()` 早 2.70ms；`kb-next-dev`(btrfs) 0/4000 | `verify_mtime_clock_probe.txt` |

> 说明：`verify_host_tools.py` 本轮为配合 M-1 语义做了最小增强：登记校验区分 current / superseded（新增 `current`、`superseded_by`、`successor_exists`、`size_matches_disk` 字段与 `current_records_ok`、`superseded_records_linked`）；其余检查项未改。第一轮脚本与输出原样保存在 `round1/`。

## 逐项复核

### 1) H-1：模型端口不可用与「无改动」

`verify_round2_fixes.json→sections['H-1']`（经 `HostToolLoader.invoke_tool`，真实 registry 调用链）：

| 场景 | 结果 |
|---|---|
| `doc_revise`，`model_port._PORT=None` | `ERROR: 模型调用失败，改稿没有完成：ModelPortNotConfigured: kb_core 模型端口尚未注入；产品层请调用 kb_core.model_port.set_port()` ✅ |
| `doc_long_write(need_only=True)`，`_PORT=None` | `ERROR: 模型端口尚未配置，无法解析需求并生成确认单：kb_core 模型端口尚未注入；…` ✅（`query.variables` 无文件登记） |
| `doc_revise`，`ScriptedPort('{"changes": []}')`（模型正常、无改动） | ok：「按这条要求看，原稿不需要改动（或模型没给出有效修改）。」✅ |
| `doc_long_write(need_only=True)`，`ScriptedPort(<有效规格 JSON>)` | ok：确认单「我理解你要写的是一份**招标文件**：机房巡检机器人采购。…R1. 预算180万元…」✅ |

观察项（见 L-6）：模型**可达**但返回不可解析内容时，`doc_long_write(need_only, topic='一份文件')` 仍返回 ok 的泛化确认单「我理解你要写的是一份**文件**。」（`parse_need` 返回字段全空的 dict，`if not spec` 不触发）；`doc_revise` 则返回带说明的「原稿不需要改动（或模型没给出有效修改）」。不属本轮验收条件，记为 low。

### 2) H-2：`doc_render` 失败口径、PDF 路径与登记

`verify_round2_fixes.json→sections['H-2']`；本机 `_renderer()=None`、`_soffice()=None`。

| 场景 | 结果 |
|---|---|
| 真实环境（无渲染器） | `ERROR: 排版预检没跑起来：排版预检没跑起来（既没有 dsh 渲染器也没有 LibreOffice，无法渲染），本次只按结构判版式` ✅（旧口径为 ok）；无登记 |
| 失败路径（只把 `render_pdf` 置为失败，其余走真实 `render_and_inspect`/`format_report`/Host） | `ERROR: 排版预检没跑起来：…`，且 `query.variables` 无 `_host_tool_files` ✅ |
| skipped（`.txt`） | 非 ERROR，文案保持「这份格式不需要渲染预检。」；不登记 ✅ |
| 成功路径（只替换 `render_pdf`：用 fitz 生成可读 PDF；其余真实 `render_and_inspect`→`inspect_pdf`→`format_report`→Host 登记） | ok；报告首行「渲染成 PDF：1 页，105 字，渲染引擎 probe-fitz」，第二行 `PDF 文件：…/outputs/h2-render-ok.pdf` ✅；Host 登记 1 条 `art_9f058f9f…`：path=真实 PDF、size 855=磁盘、sha256=`3b01e359…`=磁盘、role=output、current=true ✅ |

`tests/product/test_step5_fixes.py` 的成功路径测试与上述行为一致，但存在 M-4 的偶发漏登记（见下）。

### 3) M-1：同路径覆盖的版本链

`verify_round2_fixes.json→sections['M-1']`（独立 `ProductFileService` 根与 Host 路径分别验证）：

**Service 语义**

| 场景 | 结果 |
|---|---|
| A→B 覆盖 | 旧记录 `superseded_by=b.id`、`superseded_at == b.created_at`；新记录无 `superseded_by`；`get` 新旧均可查、未知返回 None；`list` 2 条；`status.count=2, active=1` ✅ |
| 同内容重复登记 | 返回当前 active `b.id`，不新增（count 2/active 1）✅ |
| A→B→C | `b.superseded_by=d`、`a.superseded_by` 仍为 `b` 且 `superseded_at` 不变；`count=3, active=1` ✅ |
| 内容回退到 A | 生成新记录 E（不是复活旧 A）：`d→e`、`a→b` 不变；唯一 active = E；`count=4, active=1` ✅ |
| 不同 conversation 同路径 | 互不 supersede（`count=5, active=2`）✅ |
| 重新打开索引 | `superseded_by` 与 `status(5/2)` 保持 ✅ |
| list 过滤/分页 | 含 superseded；`limit=2, offset=1` 返回 2 条；会话过滤正确 ✅ |

**Host 路径**：`doc_write` 生成 docx（旧记录 38498 字节）→ `doc_add_image` 就地插图（磁盘 39099 字节）→ 旧记录 `superseded_by` 指向新记录、新记录 size/sha 与磁盘一致、`current` 唯一；`query.variables['_host_tool_files']` 含 2 条同路径记录（旧→新）✅

**并发语义**

| 场景 | 结果 |
|---|---|
| 两个 `ProductFileService` 实例各 10 文件并发 | 新增 20 条全部在、无丢失、无异常 ✅ |
| 同槽位 6 线程×3 次覆盖（测试侧串行化写+put） | 18 条、18 个不同 ID、1 个 active、1 个根、链长 18 覆盖全部、链尾=active 且与磁盘 size/sha 一致 ✅ |
| 同槽位 6 线程×4 次**无外部锁**竞争 | 18 条、1 active、1 根、链覆盖全部；结束态 active 与磁盘一致 ✅（结构不变量成立；单次竞争的 active 可能落后于磁盘，下一次 `put_path` 会修正——设计说明见 `product/files.py` docstring） |
| 跨进程 2 个子进程（各 7 个独立文件 + 共享文件 4 次覆盖） | 14 个独立路径全部登记且 active；共享路径 8 条记录、1 active、1 根、链长 8 覆盖全部；`total_records=22`；子进程 returncode 0 ✅ |

### 4) M-2：断网与「不误报断网」

`verify_round2_fixes.json→sections['M-2']`；`(P0)` 表示模拟条件。

| 场景 | 结果 |
|---|---|
| 断网（`_fetch` 抛 `ConnectionError`）`web_search` | `ERROR: 联网检索失败，未能查到资料：无法访问搜索服务（网络不通或被挡），不要据此判断信息不存在，直接说明「未能联网核实」: ConnectionError`；registry `status=error` ✅ |
| 断网 `std_check(code='GB/T 22239-2019')` | `ERROR: 联网核验失败：标准核验：联网不通，1 个标准号未核实`；`verify()`：`offline=true, network_failed=1`；registry `status=error` ✅ |
| 断网 `doc_check(verify_standards=true)` | `verified=false`、note「标准核验：联网不通，1 个标准号未核实」、issues 0（不误判引用错误）✅ |
| JGJ 59-2011（平台不收录） | `offline=false, network_failed=0, unverified=true`、state=未核、note「标准核验：1 个标准号平台不收录，未核实（不是网络故障）」；Host 非 ERROR；`all_current=false`；doc_check `verified=false` ✅ |
| GB/T 99999-2020 查无（`_lookup_gb` 返回空 rows + source） | `offline=false, network_failed=0, unverified=false`、state=查无、note 不含「联网不通」；Host 非 ERROR；`all_current=false`；doc_check `verified=true`（核验完成）且 issue=`std_not_found` ✅ |
| 现行（`_lookup_gb` 返回现行行） | Host 非 ERROR、`all_current=true`、note「1/1 个标准号均为现行」；doc_check `verified=true`、issues 0 ✅ |
| 真实网络 `GB/T 22239-2019` | state=现行（国家标准全文公开系统），Host 非 ERROR、`all_current=true` ✅ |
| 部分失败（1 现行 + 1 断网）观察项 | `verify()`：`network_failed=1, offline=false, unverified=false`，note「1/2 个标准号均为现行（另有 1 个因网络失败未核实）」；Host 整体 `ERROR: 联网核验失败：标准核验：1/2 …`。口径偏严格但如实，记观察项（L-7） |

### 5) 回归：26 工具、登记、进度、路由、自调用

`verify_host_tools.json`（第二轮重跑，测试根 `kb-next-dev/step-5-verify-ja72narh`）：

- **26 工具/schema**：`registry.names()` 26、`HostToolLoader.get_tools()` 26；`missing_from_registry=[]`、`missing_from_loader=[]`、`extra_in_loader=[]`、`mismatches=[]`；`parameters`/必填/默认值与 registry 逐项相等；`ToolManager.get_all_tools` 30（26 host + 4 替身来源）、`get_tool_catalog` 31 条且 26 条 host 的 `source='host'`/`source_name='知识中枢'`/parameters 全对。
- **31 次调用**：25 ok / 6 `ERROR:`。6 个 ERROR 全部是如实失败：`doc_template_outline`、`doc_from_template`（第 9 步模板未迁入）、`doc_revise`（无模型端口）、`doc_render`（无渲染器）、`doc_long_write`（无模型端口）、`doc_read` 图片（`ocr_engine` 缺失）。`suspicious_ok_results` 只剩空库文案（skill/规则/模板/空知识根检索），无「失败被包装成 ok」。
- **10/10 错误口径探针**通过（未知工具、缺必填、未知参数、类型错误、ToolError、路径越界、未捕获异常、needs_approval 无文案、ToolResult error、ToolResult ok）。
- **文件登记**：6 条记录（5 current + 1 superseded）。`record_checks` 全部 `ok`：current 记录 path/size/sha 与磁盘一致；历史 docx 记录（38727）`superseded_by` 指向新记录（63522，与磁盘一致），`superseded_records_linked=true`、`current_records_ok=true`、`all_records_ok=true`；`created_but_unregistered=[]`（无「有产物却漏登记」）；`doc_render` 失败无产物、未登记。`status.count=6, active=5`。
  注：本轮偶发的 M-4 会让「成功文件写入」极少数情况下漏登记（`all_records_ok` 会变 false），本次重跑未触发。
- **进度**：真实工具 `doc_long_write`、`doc_read`(图片) 两路回调（query.variables 与 `ap.product_tool_progress`）均收到、线程≠事件循环；async 回调回投成功；回调异常隔离通过。
- **ToolManager host 路由**：`get_tool_by_name`/`get_tool_by_source`/`get_tool_schema`/`get_tool_detail`/`bind_query_tool_sources`/`execute_func_call`（source_ref 分支 host 成功、错参 ERROR、生成 docx 并登记、未知 host 抛 `ToolNotFoundError`；fallback 分支 host/native 正确）全 True；其余来源（native/plugin/skill/platform/mcp 替身）保留。真实 `initialize` 仍被 M-3 阻塞；替身接线验证通过。
- **无自调用**：主脚本 31 次调用期间 socket 连接 2 次，均外部 443（`111.203.12.45:443` samr、`202.89.233.100:443` 必应），本机 8765/8766 尝试 0；收口探针 2 次外部 443、0 次本机；真实知识根脚本 0 次 socket；源码扫描 host.py/files.py 无 `mcp` import、无 HTTP 客户端 import、8765/8766 仅 docstring 出现。
- **真实知识根**：`kb_search('网络安全等级保护', top_k=5)` 5 条命中（首条 58%）；`kb_stats` 10356 文档 / 107122 块 / 6186 知识页；`kb_list_folders`「知识库还没有分类目录。」；全程 0 次网络连接。
- **抽取脚本幂等**：见上表；`src/kb_core` 前后无改动。

## 剩余问题清单（按级别）

### blocker / high

无（第一轮 H-1、H-2 已关闭）。

### medium

| ID | 问题 | 证据 | 建议 |
|---|---|---|---|
| **M-4（新增）** | `HostToolLoader._as_output_file` 用 `os.stat(real).st_mtime < started_at`（`started_at = time.time()`）判定「产物是本次调用写的」。文件系统 mtime 走粗粒度时钟，工具在调用开始后的同一时间戳 tick 内写出文件时，`st_mtime` 可比 `started_at` 早数毫秒 → 被误判为「调用前已存在」而拒绝登记。表现为：成功文件工具**偶发漏登记**；`test_step5_fixes.py::test_doc_render_success_report_contains_pdf_and_host_registers_it` 偶发 `KeyError: '_host_tool_files'`（定向测试 30 次 1 次；独立复现 190 次 1 次，`started_at - pdf_mtime = +2.30ms`；`/tmp` 4000 次紧贴写 1 次 mtime 落后 2.70ms）。 | `verify_render_registration_flake.json`、`verify_mtime_clock_probe.txt`、`targeted-tests-round2.txt`；代码 `src/langbot/pkg/provider/tools/loaders/host.py:83-95` | 给判定加容差，例如 `if os.stat(real).st_mtime < started_at - 0.05: return None`（或 `st_mtime_ns` 与 `int((started_at - 0.05) * 1e9)` 比较）；改后复跑该测试 200 次验证。t1 既有代码，非 3673465 引入；不阻断第 6 步，但建议合入主线前修掉，否则 `check.sh` 偶发红。 |
| M-3（既有，仍未关闭） | 真实 `ToolManager.initialize()`/LangBot boot 仍失败：`xxhash` 缺失；`langbot.pkg.provider.tools.loaders.mcp` 在 `core.app` 未预先导入时循环导入（`ImportError: cannot import name 'MCP_TOOL_LIST_RESOURCES' … circular import`）。`f4398b5` 只补了 sqlalchemy/regex/mcp/aiocqhttp（均 OK），未补 xxhash、未修循环导入。 | `git-state-round2.txt`；`verify_host_tools.json→tool_manager_initialize_real`（`ok=false`，同第一轮错误） | 第 6 步（LangBot boot/G2）前置：补 `xxhash` 依赖并提交锁文件，修 mcp loader 循环导入；按真实 boot 顺序复验 `initialize()`。 |

### low（沿用第一轮，仍未关闭）

| ID | 问题 | 说明 |
|---|---|---|
| L-1 | 图片 OCR 路径不可用：`doc_read` 图片先发进度再 `ERROR: 图片识别失败（OCR 不可用）：ModuleNotFoundError: No module named 'ocr_engine'` | kb-next 未迁入 `ocr_engine`；非第 5 步范围。本轮主脚本复现一致。 |
| L-2 | `scripts/check.sh` 的 ruff 范围不含 `src/langbot/pkg/provider/tools`；`toolmgr.py` 3 条 `I001`（既有） | `targeted-tests-round2.txt`；本轮改动文件 ruff 全过。 |
| L-3 | t1 交接描述的 fallback 顺序（native→host→plugin→skill→platform→mcp）与实际代码（native→host→plugin→mcp→skill，platform 无 fallback）不一致 | 文档口径问题，基线既有。 |
| L-4 | 附录 A 把 `doc_check` 标为 `read`，registry 与旧实现均为 `write` | 文档口径不一致，本步保持旧语义。 |
| L-5（新） | `doc_render` 失败文案重复前缀：`ERROR: 排版预检没跑起来：排版预检没跑起来（…），本次只按结构判版式` | `format_report` 拼 `problems[].text`，而 `render_and_inspect` 的 text 本身以「排版预检没跑起来」开头；纯文案，不影响判定。 |
| L-6（新，观察项） | 模型可达但返回不可解析内容（非端口未配置）且 topic 无文种关键词时，`doc_long_write(need_only)` 仍返回 ok 的泛化确认单（例如「我理解你要写的是一份**文件**。」）：`parse_need` 返回字段全空但非空的 dict，`if not spec` 不触发。`doc_revise` 在同情况下返回「原稿不需要改动（或模型没给出有效修改）」（文案已说明）。 | `verify_round2_fixes.json→H-1` 两个 `*_unparsable_observation`；建议后续用「spec 关键字段为空」判定失败，而非依赖 `not spec`。不属本轮 H-1 验收条件。 |
| L-7（新，观察项） | 部分标准联网失败（如 1 个核到现行、1 个断网）时 `std_check` 整体返回 `ERROR:`，尽管有可用结果；文案如实给出「1/2 … 另有 1 个因网络失败未核实」。 | 口径偏严格但安全；记录备查，不要求本轮修改。 |

## 证据文件

| 文件 | 内容 |
|---|---|
| `verify.md` | 本报告（第二轮结论、基线、逐项复核、剩余问题） |
| `round1/` | 第一轮报告与原始证据快照（`verify.md`、`check.txt`、`targeted-tests.txt`、`git-state.txt`、`verify_host_tools.*`、`verify_kb_data_root.*`、`verify_network_failure_path.*`） |
| `check-round2.txt` | `./scripts/check.sh` 第二轮完整输出（exit 0） |
| `targeted-tests-round2.txt` | 定向 pytest / ruff / 偶发失败复盘（M-4） |
| `extract-idempotency-round2.txt` | 抽取脚本重跑与 58 文件逐字节对比、`src/kb_core` git 状态 |
| `git-state-round2.txt` | 第二轮 HEAD、提交、工作区、依赖与真实 boot 导入状态 |
| `verify_host_tools.py` / `.json` / `.log` | 主回归脚本（本轮为 M-1 语义增强登记校验）与第二轮完整结果 |
| `verify_round2_fixes.py` / `.json` / `.log` | H-1 / H-2 / M-1 / M-2 收口探针与结果（29 场景：26 通过 + 3 观察项） |
| `verify_render_registration_flake.py` / `.json` / `.log` | M-4 偶发漏登记复现（190 次 1 次，含 `started_at`/mtime 差值） |
| `verify_mtime_clock_probe.txt` | 文件系统 mtime 粗粒度时钟探针（`/tmp` 1/4000 落后 2.70ms） |
| `verify_kb_data_root.py` / `.json` / `.log` | 真实只读测试知识根（`step-4-kb-root`）的 kb_search/kb_stats/kb_list_folders |
| `verify_network_failure_path.py` / `.json` / `.log` | 第一轮断网脚本重跑（现在返回 `ERROR:`/`registry_status=error`） |

## 复现命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next
./scripts/check.sh > docs/evidence/step-5/check-round2.txt 2>&1
.venv/bin/python -m pytest tests/product/test_step5_fixes.py tests/product/test_host_tools.py \
  tests/product/test_product_files.py tests/kb_core/test_tools_registry.py -q
.venv/bin/python docs/evidence/step-5/verify_host_tools.py
.venv/bin/python docs/evidence/step-5/verify_round2_fixes.py
.venv/bin/python docs/evidence/step-5/verify_render_registration_flake.py
.venv/bin/python docs/evidence/step-5/verify_network_failure_path.py
.venv/bin/python docs/evidence/step-5/verify_kb_data_root.py
# 抽取幂等（写临时目标，不动 src/kb_core）：
T=/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-5-extract-check-$(date +%H%M%S)
.venv/bin/python scripts/extract_kb_core.py --target "$T"
diff -r "$T" src/kb_core   # 只应输出手写文件仅存在于 src/kb_core；生成的 58 个 .py 全部一致
```

> 探针脚本均在 `kb-next-dev/` 下新建临时根；不写 `rag-stack/data`、不写生产路径、不 commit。`docs/evidence/step-5/` 为未跟踪证据目录。

---

# 第三轮复核（收口复验）

日期：2026-12-19 17:05（Asia/Shanghai）
验收人：verifier（独立验收专员；未改实现代码、未 git commit，只写 `docs/evidence/step-5/`）
依据：队长派发的收口复核任务 t7；第 5 步验收要求
起点 HEAD：`0968a95`。复核进行期间队长又提交了 `d6ca6fb`（L-4 手册）与 `3c2c37a`（ISSUES 台账），最终 HEAD 为 `3c2c37a`；两者只改 `docs/`（`git diff --stat 0968a95..HEAD` = `docs/ISSUES.md` +18、手册 ±1），不影响被测代码。

## 结论

**通过。M-4、M-3、L-2、L-5、L-6 五项全部关闭；`./scripts/check.sh` exit 0，全绿（`69 passed` + `53 passed`）；第 5 步无 blocker / high / medium 遗留。**

- **M-4（已关闭）**：`host.py` 加 `_MTIME_TOLERANCE_SECONDS = 0.05`，判定改为 `st_mtime < started_at - 0.05`；新增粗粒度用例（早 10ms 登记、早 1s 不登记）通过；目标用例连续 **200 次 0 失败**（195s，上一轮 190 次 1 次失败）。
- **M-3（已关闭，真实 boot 留第 6 步 G2）**：直接 `import langbot.pkg.provider.tools.loaders.mcp` 与 `import xxhash` 成功（xxhash 4.1.0）；0fe5763 新增的 19 个运行依赖全部可 import；最小 stub（`persistence_mgr` / `workspace_service`）下 `ToolManager.initialize()` 6 个 loader（native/host/plugin/mcp/skill/platform）全部初始化，`shutdown()` 成功。**真实 LangBot boot 不在本轮冒充，按 S-189 留第 6 步 G2。**
- **L-2（已关闭）**：`scripts/check.sh:19` ruff 范围已含 `src/langbot/pkg/provider/tools`；ruff 0.17.8 对 `check.sh` 同范围与 `provider/tools` 均 `All checks passed!`，`toolmgr.py` 的既有 `I001` 已清零。
- **L-5（已关闭）**：真实 `render_and_inspect`→`format_report` 失败路径经 Host 返回 `ERROR: 排版预检没跑起来（既没有 dsh 渲染器也没有 LibreOffice，无法渲染），本次只按结构判版式`，「排版预检没跑起来」出现 **1 次**；回归断言 `count == 1` 通过。
- **L-6（已关闭）**：经 Host 实测（`verify_round3_fixes.py`，7/7 场景通过）：模型返回不可解析内容 → `ERROR: 没能解析出需求规格…`；字段全空规格 dict → 同样 ERROR 且不再出现确认单；约束-only 规格 → 非 ERROR、确认单含「不超过 2000 字」；有效规格 → ok；无模型端口 → 保持 `ERROR: 模型端口尚未配置…`。
- **回归**：定向 pytest `test_step5_fixes.py` + `test_host_tools.py` + `test_product_files.py` + `test_tools_registry.py` + `test_long_doc_need_only.py` 共 **44 passed**；26 个 Host 工具相关用例无回归。

### 逐项复核表

| 项 | 提交 | 要求 | 复核结果 | 证据 |
|---|---|---|---|---|
| M-4 | `61f737e` | mtime 容差 50ms；目标用例 200 次 0 失败；新增粗粒度用例 | **通过**：容差常量与比较已落地；`test_extract_output_files_tolerates_coarse_mtime_clock` PASSED；200 次循环 `runs=200 fails=0` | `m4-repeat-200-round3.txt`、`targeted-tests-round3.txt`、`git-state-round3.txt` |
| M-3 | `0fe5763` | mcp 直接导入、xxhash/运行依赖可 import、最小 stub 全 loader 成功 | **通过**：`import ...loaders.mcp; import xxhash` → `ok 4.1.0`；19 个新增依赖 `OK` 且版本可查；`INIT OK 6 loaders: native=…, host=…, plugin=…, mcp=…, skill=…, platform=…`、`SHUTDOWN OK`；`core.app` 可导入 | `m3_toolmgr_init.py/.log`、`deps-import-round3.txt` |
| L-2 | `dbda1a3` | check.sh ruff 范围含 provider/tools，ruff 全过 | **通过**：`check.sh` 第 19 行含该目录；ruff 同范围 `All checks passed!`（exit 0）；`--select I001 toolmgr.py` 通过 | `ruff-round3.txt`、`check-round3.txt` |
| L-5 | `0968a95` | 失败文案有且仅有一个前缀 | **通过**：Host 实测 `prefix_count=1`、`starts_with_error_prefix=true`；`format_report` 直测单问题原样返回、无前缀多问题加一个总前缀；产品测试断言 `count == 1` | `verify_round3_fixes.json→L-5`、`targeted-tests-round3.txt` |
| L-6 | `0968a95` | 空规格 need_only 报 ERROR；约束-only 规格可返回确认单 | **通过**：Host 实测不可解析/全空 dict 均 `ERROR: 没能解析出需求规格`，约束-only 返回确认单且含约束；新测试文件 2 passed | `verify_round3_fixes.json→L-6`、`targeted-tests-round3.txt` |

### 命令与输出摘要（第三轮）

| 命令 | 结果 | 证据 |
|---|---|---|
| `./scripts/check.sh`（HEAD `3c2c37a`） | exit 0；`All checks passed!`；`OK: 69 个 kb_core 文件`；`OK: 扫描 78 个产品面文件`；**69 passed**（product+native，6.46s→复跑 5.51s）；**53 passed**（kb_core+legacy） | `check-round3.txt` |
| 目标用例 200 次循环（`test_doc_render_success_report_contains_pdf_and_host_registers_it`） | `runs=200 fails=0 elapsed=195s` | `m4-repeat-200-round3.txt` |
| `.venv/bin/python -c "import langbot.pkg.provider.tools.loaders.mcp; import xxhash; print('ok')"` | `ok 4.1.0`，exit 0 | 本报告；`deps-import-round3.txt` |
| `.venv/bin/python docs/evidence/step-5/m3_toolmgr_init.py` | `INIT OK 6 loaders …`；`SHUTDOWN OK`；exit 0 | `m3_toolmgr_init.log` |
| 定向 pytest 5 个文件 | 44 passed（6 warnings） | `targeted-tests-round3.txt` |
| `.venv/bin/python docs/evidence/step-5/verify_round3_fixes.py` | exit 0；**7/7 场景通过**（L-5 2 + L-6 5） | `verify_round3_fixes.json/.log` |
| `.venv/bin/ruff check`（同 check.sh 范围、`provider/tools`、`--select I001 toolmgr.py`） | 均 `All checks passed!`，exit 0 | `ruff-round3.txt` |

### 仍开放项核对（`docs/ISSUES.md` @ `3c2c37a`）

| 项 | ISSUES 条目 | 本轮核对 | 登记准确性 |
|---|---|---|---|
| L-1（OCR 缺 `ocr_engine`） | S-194：未修；不阻塞第 6 步 | `.venv/bin/python -c "import ocr_engine"` → `ModuleNotFoundError`；相关代码本轮未改 | **准确**，仍开放 |
| L-3（fallback 顺序口径） | S-195：以代码为准 `native→host→plugin→mcp→skill`，platform 无 fallback | `toolmgr.py` 无 source_ref 的 fallback 分支（`execute_func_call`）顺序确为 native→host→plugin→mcp→skill，无 platform 分支 | **准确**（文档口径已澄清） |
| L-4（`doc_check` 权限） | S-196：已修（`d6ca6fb`） | 手册附录 A 第 1716 行已为 `write`；`src/kb_core/tools/doc_check.py:1044` 为 `PERM_WRITE` | **准确**，已关闭 |
| L-7（部分网络失败整体 ERROR） | S-197：已评估；保留严格口径，非缺陷 | 相关 `std_check` 代码自 `3673465` 后未改；第二轮证据（1 现行 + 1 断网 → 整体 `ERROR`，文案如实给出未核实数）仍适用 | **准确**，保留 |

M-3：S-189 明确「真实 boot 复验并入第 6 步 G2」，与本轮最小 stub 证据边界一致，无夸大。

### 观察项（不登记）

- L-5 的 `format_report` 仅在「单一问题且该问题文本以『排版预检没跑起来』开头」时原样返回；当前 `render_and_inspect` 失败路径恒返回单一问题，故 Host 可见失败文案一定只有一个前缀。多问题且首条带前缀的组合当前不可达，不构成缺陷。

### 新增证据文件（第三轮）

| 文件 | 内容 |
|---|---|
| `check-round3.txt` | 第三轮 `./scripts/check.sh` 完整输出与退出码 |
| `targeted-tests-round3.txt` | 定向 pytest（44 passed）、L-6 用例、L-5 用例、粗粒度 mtime 用例 |
| `m4-repeat-200-round3.txt` | M-4 目标用例 200 次循环结果（fails=0）与命令/HEAD |
| `m3_toolmgr_init.py` / `m3_toolmgr_init.log` | M-3 最小 stub `ToolManager.initialize()`/`shutdown()` 6 loader 探针与输出 |
| `deps-import-round3.txt` | 0fe5763 新增运行依赖与 `core.app` 的 import/版本核对 |
| `ruff-round3.txt` | ruff 版本、check.sh 范围、`provider/tools`、`I001` 直跑结果 |
| `git-state-round3.txt` | 第三轮 HEAD/提交/手册 L-4 行/依赖清单/`uv.lock` xxhash |
| `verify_round3_fixes.py` / `.json` / `.log` | L-5 / L-6 经 HostToolLoader 的独立探针（7/7）与原始结果 |

### 复现命令（第三轮）

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next
./scripts/check.sh
for i in $(seq 1 200); do .venv/bin/pytest tests/product/test_step5_fixes.py::test_doc_render_success_report_contains_pdf_and_host_registers_it -q >/dev/null || exit 1; done
.venv/bin/python -c "import langbot.pkg.provider.tools.loaders.mcp; import xxhash; print('ok')"
.venv/bin/python docs/evidence/step-5/m3_toolmgr_init.py
.venv/bin/python -m pytest tests/product/test_step5_fixes.py tests/product/test_host_tools.py \
  tests/product/test_product_files.py tests/kb_core/test_tools_registry.py \
  tests/kb_core/test_long_doc_need_only.py -q
.venv/bin/python docs/evidence/step-5/verify_round3_fixes.py
.venv/bin/ruff check src/langbot/pkg/product src/langbot/pkg/provider/tools src/kb_core gateway tests tools
```

> 第三轮全部写入仍只落在 `docs/evidence/step-5/` 与 `kb-next-dev/step-5-round3-*` 临时根；未改实现代码、未 commit。
