# 第 5 步独立验收 · 26 个 Host 工具接入

日期：2026-12-19 16:39（Asia/Shanghai）
验收人：verifier（独立验收专员，未改实现代码、未提交 git）
依据：`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md` 第 5 章、附录 A；`docs/施工计划-第二步智能体改版.md` 第 5 步；`docs/HANDOFF.md`

## 结论

**是否通过：通过（第 5 步 Host 工具接入与文件产物登记交付；无 blocker）。**

判定说明：

- 六项检查里，第 1（26 工具/schema）、4（进度）、5（ToolManager host 路由）、6（无 8765/8766/MCP 自调用）全部实测通过。
- 第 2 项（逐项调用/错误口径）核心通过：26 个工具全部可列出、可调用；10 个错误口径探针全部返回 `ERROR:`；返回 `ERROR:` 的 3 个真实失败（模板×2、图片 OCR）均如实。但严格按"失败必须如实返回 `ERROR:`、不得包装成功"的字面口径，有 2 项 **high** 级偏差（H-1 `doc_revise`/`doc_long_write` 无模型端口、H-2 `doc_render` 渲染失败），两者都来自 `kb_core` 既有工具语义（旧 `rag-stack` 相同），不是本步改动引入。
- 第 3 项（文件登记）通过：6 次成功文件写入全部登记（artifact_id/路径/大小/sha256 可复核）；另有 1 项 **medium**（M-1 同路径就地改写后旧记录陈旧）。
- 本专员判断 H-1/H-2/M-1 不阻断第 6 步开工，但 **H-1/H-2 必须最迟在 G2（第 6 步）关门**，M-1 在第 14 步持久化字节前解决。若队长要求第 5 步按验收清单第 2 条字面全过，则结论应改为"不通过，补修 H-1/H-2 后复核"。
- 第 5 项另有一个环境前提（M-3）：当前 venv 仍无法真实执行 `ToolManager.initialize()`（缺 `xxhash`，且 `mcp` 在 `core.app` 未先导入时循环导入）；host 接线用替身 loader 隔离验证通过，真实 boot 属第 6 步前置。

## 验收环境与基线

| 项 | 值 |
|---|---|
| 仓库 | `/vol2/@appdata/trim.knowledgehub/kb-next` |
| HEAD | `a4b0c16` 第 5 步（t1）：HostToolLoader 接入 26 个知识中枢工具 |
| 含 | `e3c3235`（t2 ProductFileService）、`64f6944`（第 4 步基线） |
| 工作区（验收时） | `M pyproject.toml`、`M uv.lock`（验收期间被并发加入 sqlalchemy/regex/mcp/aiocqhttp，未提交）；`?? docs/evidence/step-5/`（本报告） |
| Python | 3.12.16（`.venv`） |
| 依赖实测 | sqlalchemy 2.1.10 OK、regex 2026.12.19 OK、mcp OK、langbot_plugin OK；**xxhash MISSING**（见 `git-state.txt`） |
| 写入隔离根 | `kb-next-dev/step-5-verify-c57yi2nt`（主脚本）、`kb-next-dev/step-5-kbroot-writable-a6e5ousv`、`kb-next-dev/step-5-netfail-qji59q6s` |
| 真实检索测试根 | 只读复用 `kb-next-dev/step-4-kb-root`（107122 块），模型只读复用旧仓库 `rag-stack/models/` |

所有调用都在独立进程、临时 `KB_ROOT/KB_DATA_DIR/KB_SOURCES_DIR/KB_OUTPUT_DIR/KB_AGENT_HOME/LANGBOT_DATA_ROOT` 下执行，`kb_core` import 前固定路径；旧 `rag-stack/data` 未参与写入。

## 命令与输出摘要

| 命令 | 结果 | 证据 |
|---|---|---|
| `./scripts/check.sh` | exit 0；ruff `All checks passed!`；`OK: 69 个 kb_core 文件`；`OK: 扫描 78 个产品面文件`；`58 passed`（product+native）；`51 passed`（kb_core+legacy） | `check.txt` |
| `.venv/bin/python -m pytest tests/product/test_host_tools.py tests/product/test_product_files.py -q` | `27 passed`（11 + 16） | `targeted-tests.txt` |
| `.venv/bin/ruff check` host.py / files.py / 两个测试 | `All checks passed!` | `targeted-tests.txt` |
| `.venv/bin/ruff check src/langbot/pkg/provider/tools/toolmgr.py` | 3 条 `I001`（import 排序）；基线 `e3c3235` 同样 3 条，非本步引入；`check.sh` 的 ruff 范围不含 `provider/tools` | `targeted-tests.txt` |
| `.venv/bin/python docs/evidence/step-5/verify_host_tools.py` | exit 0；26/26 工具、31 次调用、schema 0 失配、10 个错误探针、进度、路由、文件登记、socket 记录全部写入 JSON | `verify_host_tools.json`、`verify_host_tools.log` |
| `.venv/bin/python docs/evidence/step-5/verify_kb_data_root.py` | exit 0；测试知识根 `kb_search` 命中 5 条；`kb_stats` 10356 文档/107122 块；0 次网络连接 | `verify_kb_data_root.json`、`verify_kb_data_root.log` |
| `.venv/bin/python docs/evidence/step-5/verify_network_failure_path.py` | exit 0；模拟断网时 web_search/std_check 均为 `registry_status=ok`（非 `ERROR:`），内容含 error/offline 字段 | `verify_network_failure_path.json` |
| `git status --short` | 仅 `M pyproject.toml`、`M uv.lock`、`?? docs/evidence/step-5/`；无工具产生的散落文件 | `git-state.txt` |

## 六项检查逐项结果

### 1) 26 个工具名称、参数 schema 全部一致且可列出 —— 通过

- 附录 A 清单 26 个；`registry.names()` 26 个、`HostToolLoader.get_tools()` 26 个；`missing_from_registry=[]`、`extra_in_registry=[]`、`missing_from_loader=[]`、`extra_in_loader=[]`。
- 逐工具比较 `name`、`description`、`parameters`、`required`、`default`：`mismatches=[]`；`parameters` 是深拷贝（不共享引用）。
- `ToolManager.get_tool_catalog` 26 个 host 条目全部 `source='host'`、`source_name='知识中枢'`、`parameters` 与 registry 相等；`get_all_tools` 含 26 个 host 工具且 schema 一致。
- `get_tool_schema` / `get_tool_detail` 返回与 registry 一致。
- 26 个工具权限/超时（registry 值）：read 13 个、write 13 个；无 danger 工具；详见下表与 `verify_host_tools.json→checks.schema.per_tool`。
- 权限与附录 A 对照：25/26 一致；`doc_check` 附录 A 标 `read`，但 registry 与旧 `rag-stack/tools/doc_check.py` 均为 `write`，本步保持旧语义未改（见 L-4）。

### 2) 逐项实际调用与错误口径 —— 通过（含 H-1/H-2 两项 high 既有偏差）

- 主脚本共 31 次 Host 调用：28 次 `ok`、3 次 `ERROR:`；26 个工具至少各调用 1 次（`doc_read` 覆盖 docx/pdf/pptx/xlsx/图片，`profile_get` 调 2 次）。
- 真实失败均如实 `ERROR:`：
  - `doc_template_outline` / `doc_from_template` → `ERROR: 没有找到模板「fangan」。可用：`（第 9 步模板未迁入，符合预期）
  - `doc_read` 图片 → `ERROR: 图片识别失败（OCR 不可用）：ModuleNotFoundError: No module named 'ocr_engine'`（先发 OCR 进度，再失败）
- 错误口径 10 个探针（`checks.error_wording`）全部符合：

| 探针 | 返回 |
|---|---|
| 未知工具 | `ERROR: 没有名为 not_a_tool 的工具` |
| 缺必填参数 | `ERROR: 缺少必填参数 sections` |
| 未知参数 | `ERROR: 未知参数 unexpected；可用参数：（无）` |
| 类型错误 | `ERROR: 期望字符串，收到 ['不是字符串']` |
| ToolError | `ERROR: 没有要记的内容：至少给一项（如 org_full="××有限公司"）` |
| 不存在的文件 | `ERROR: 路径不在可读范围内：…` |
| registry 未捕获异常 | `ERROR: RuntimeError: 验收用未捕获异常` |
| ToolResult `needs_approval`（error 为空） | `ERROR: needs_approval` |
| ToolResult `error='权限不足'` | `ERROR: 权限不足` |
| ToolResult `ok` | `ok-content` |

- 真实知识根：`kb_search('网络安全等级保护', top_k=5)` 命中 5 条（首条来源《2022山西新能源等保测评项目审批及备案申请表.docx》，相关度 58%）；`kb_stats` 返回"已入库文档 10356 份，切分 107122 个检索块；…知识页 6186 个"；`kb_list_folders` 返回"知识库还没有分类目录。"（该副本 sources 为空）。全程 0 次 socket 连接。
- 写工具只写测试根：所有 `created_files_under_test_root` 均在 `kb-next-dev/step-5-verify-*` 内；`kb_ingest` 写入测试根 `inbox/对话/手动/`；`profile_set` 写入测试根 `data/agent/`；`product_files` 索引在测试根 `langbot-data/`。
- Skill/模板/规范（第 9 步才迁入）：`skill_list`/`skill_load`/`skill_read_file`/`doc_rules`/`doc_template_list` 均如实返回空库/不存在文案（status ok，未伪装有内容）；`doc_template_outline`/`doc_from_template` 返回 `ERROR:`；未覆盖项见下。
- 外部网络：`std_check` 联网核到 `GB/T 22239-2019` 现行；`web_search` 返回必应 RSS 条目（本次标题相关性差，但确有外部返回，非成功伪装）。断网模拟见 M-2。

### 3) 文件产物登记 —— 通过（含 M-1 medium）

- `app.product_files` 由 HostToolLoader 懒创建并缓存（`ProductFileService.from_env()`），根在测试根 `langbot-data/product_files/`。
- 6 次成功文件写入全部登记（6 条记录，均 `artifact_id=art_<32hex>`、路径存在、大小与磁盘一致、位于测试根）；索引 `index.json` 版本 1、记录数 6。
- `doc_write`、`pdf_write`、`ppt_write`、`xlsx_write`、`diagram_make`、`doc_add_image` 均产生登记；`doc_add_image` 对同一 docx 就地插图后登记了新版本（63522 字节）。
- 未产出文件的文件类工具：`doc_render`（渲染器不可用，无产物）、`doc_revise`（无模型端口，未改稿）、`doc_long_write`（`need_only`，无文件）、`doc_from_template`（模板未迁入，ERROR）。这些不是"有产物却漏登记"。
- 每个调用都对比了调用前后测试根/输出根文件：输出根内没有出现未登记的产物。
- 陈旧记录（M-1）：`doc_write` 登记的旧 docx（38727 字节）在被 `doc_add_image` 覆盖后，记录 `path` 不变但磁盘为 63522 字节、sha256 不匹配；索引中同时存在新旧两条同路径记录，新记录校验通过。6 条记录中 5 条在验收结束时可校验通过，1 条为旧版本。

登记记录（详见 `verify_host_tools.json→checks.file_registration`）：

| artifact_id（前缀） | 文件 | 登记大小 | 结束校验 | 来源工具 |
|---|---|---:|---|---|
| `art_...`（旧记录） | `outputs/step5-verify-doc_20261219_163647.docx` | 38727 | ✗ 磁盘已 63522（M-1） | `doc_write` |
| `art_...` | `outputs/step5-verify-pdf_20261219_163647.pdf` | 32975 | ✓ | `pdf_write` |
| `art_...` | `outputs/step5-verify-ppt_20261219_163648.pptx` | 29966 | ✓ | `ppt_write` |
| `art_...` | `outputs/step5-verify-xlsx_20261219_163649.xlsx` | 5309 | ✓ | `xlsx_write` |
| `art_...` | `outputs/figures/step5-verify-diagram.png` | 27801 | ✓ | `diagram_make` |
| `art_...`（新记录） | `outputs/step5-verify-doc_20261219_163647.docx` | 63522 | ✓ | `doc_add_image` |

### 4) 进度回调可观察 —— 通过

- 真实工具 `doc_long_write`（need_only）发出进度 `先确认需求…`：`query.variables['_host_tool_progress']` 与 `ap.product_tool_progress` 均收到，且回调线程 ≠ 事件循环线程。
- 真实工具 `doc_read`（图片）发出 `正在识别图片里的文字（OCR，约 10-60 秒）`：两个通道均收到；随后工具因 OCR 不可用返回 `ERROR:`。
- 异步回调：`product_tool_progress` 为 async 函数时，进度被回投事件循环并收到（`progress_async_callback.ok=true`）。
- 回调异常隔离：query 回调抛 `RuntimeError` 时，product 回调仍收到进度，工具结果未变（仍为工具自身的 `ERROR:`，不含回调异常）。
- 线程池：默认 4、`KB_TOOL_WORKERS=2` 时峰值并发 2、shutdown 后 `_executor=None`（t1 测试覆盖，本次 `tests/product/test_host_tools.py` 复跑通过）。

### 5) ToolManager host 源路由且不破坏其他 loader —— 通过（真实 initialize 见 M-3）

- `get_all_tools`：30 个工具 = 26 host + 4 个替身来源（native/plugin/skill/platform），host 无缺失、schema 与 registry 一致；既有来源仍在。
- `get_tool_catalog`：31 条（26 host + native/plugin/skill/mcp/platform 替身）；host 条目 source/source_name/parameters 全对；plugin/mcp/platform 替身条目仍在。
- `get_tool_by_name`：`kb_search` 命中 host；`native_verify_echo` 仍命中 native；未知工具返回 `None`。
- `get_tool_by_source`：host/native/plugin/platform 均按 `source_ref` 命中；host 未知工具返回 `None`。
- `bind_query_tool_sources`：31 个 source_ref，26 个 host 工具均为 `{'source':'host','source_id':None}`；plugin/platform ref 正确。
- `execute_func_call`（source_ref 分支，走真实 `pipeline.activity` 导入）：`profile_get` 成功；错参返回 `ERROR:`；`doc_write` 生成文件、`product_files` +1、`query.variables['_host_tool_files']` 1 条且可在 service 查到；source_ref 指向不存在的 host 工具抛 `ToolNotFoundError`；source_ref 指向 plugin 仍由 plugin loader 执行（`STUB:plugin:...`）。
- fallback 分支（无 source_ref）：`profile_get` 命中 host；`native_verify_echo` 仍落 native；`pdf_write` 经 host 成功并登记。
- `shutdown`：host executor 置 `None`，所有替身 loader 的 `shutdown` 被调用。
- `initialize` 接线（替身隔离）：`HostToolLoader` 被构造并初始化、5 个替身 loader 均初始化、初始化后 26 工具、关闭正常。
- 真实 `ToolManager.initialize()`：**当前环境无法执行**（见 M-3）。没有证据表明这是本步 host 代码导致；`toolmgr.py` 相对基线的 diff 只有 26 行新增（host 构造/初始化、目录、查找、source_ref、fallback、shutdown）。

### 6) 无 8765/8766/MCP 自调用 —— 通过

- 主脚本拦截 `socket.socket.connect` / `connect_ex`：31 次调用 + 错误探针期间共 2 次连接，均为外部 443：`111.203.12.45:443`（`std_check` 查 samr.gov.cn）、`202.89.233.101:443`（`web_search` 查必应）；本机 8765/8766 尝试 0 次。
- 真实知识根脚本：`kb_search`/`kb_stats`/`kb_list_folders` 全程 0 次 socket 连接。
- 源码扫描：`host.py` 只有模块 docstring 提到"不经过 …8765/8766"；无 `mcp` import、无 `/mcp`、无 `httpx/requests/aiohttp`；`files.py` 同样只有 docstring 提到旧 8766/MCP；无 HTTP 客户端 import。
- `ToolManager` 中已有的 mcp 分支是既有代码；本步只新增 `source == 'host'` 分支。

## 26 工具逐项表

"默认值"列出 registry 声明的默认值（与 HostToolLoader/ToolManager 实际输出逐项相等）；"实测调用"为本次独立脚本结果（测试根/真实知识根）。

| # | 工具 | 权限 | 必填 | 默认值 | 实测调用结果 | 登记 |
|---:|---|---|---|---|---|---|---:|
| 1 | `kb_search` | read | query | top_k=5, max_chars=400 | 空测试根：ok「知识库里没有找到…」；测试知识根：ok 命中 5 条（首条相关度 58%） | 0 |
| 2 | `kb_ingest` | write | content, title | folder='对话/手动' | ok「已存入知识收件箱：…/inbox/对话/手动/…」 | 0 |
| 3 | `kb_stats` | read | — | — | 空根：ok 0 文档/0 块；测试根：ok 10356 文档/107122 块/6186 知识页 | 0 |
| 4 | `kb_list_folders` | read | — | — | ok「知识库还没有分类目录。」 | 0 |
| 5 | `doc_read` | read | path | max_chars=12000, max_pages=50, max_rows=200 | docx/pdf/pptx/xlsx 均 ok；图片：先发 OCR 进度，再 `ERROR: 图片识别失败（OCR 不可用）…` | 0 |
| 6 | `doc_write` | write | sections, title | subtitle='', author='', date_text='', doc_no='', style='default', toc=True, cover=True, header_text='', filename='' | ok「已生成 Word 文档：…/outputs/…docx」 | 1 |
| 7 | `doc_long_write` | write | topic | title='', subtitle='', target_words=6000, outline_only=False, need_only=False, fresh=False, author='', date_text='', style='', filename='' | need_only=True：ok（发出进度「先确认需求…」；无模型端口，返回泛化确认单「我理解你要写的是一份**文件**。」，见 H-1） | 0 |
| 8 | `doc_revise` | write | instruction, path | — | ok「按这条要求看，原稿不需要改动（或模型没给出有效修改）。」（无模型端口，见 H-1） | 0 |
| 9 | `doc_render` | write | path | out_dir='' | ok「排版预检没跑起来：…既没有 dsh 渲染器也没有 LibreOffice…」（无渲染器，见 H-2） | 0 |
| 10 | `doc_from_template` | write | template, title | subtitle='', author='', date_text='', filename='' | `ERROR: 没有找到模板「fangan」。可用：`（第 9 步模板未迁入） | 0 |
| 11 | `doc_template_list` | read | — | — | ok「模板库为空。」（第 9 步） | 0 |
| 12 | `doc_template_outline` | read | name | — | `ERROR: 没有找到模板「fangan」。可用：`（第 9 步） | 0 |
| 13 | `doc_add_image` | write | docx_path | image_path='', kind='', spec=None, title='', after='', caption='', width_cm=None | ok「已插入到…（插在「第一章 概述」之后…）」 | 1 |
| 14 | `doc_check` | write | path | doc_type='', fix=False, verify_citations=False, verify_standards=False | ok「质检结果：100 分（阻塞 0/严重 0/一般 0/提示 0）…」 | 0 |
| 15 | `doc_rules` | read | — | topic='' | ok「写作规范库为空（writing/rules 下没有文件）。」（第 9 步） | 0 |
| 16 | `pdf_write` | write | sections, title | subtitle='', author='', date_text='', filename='' | ok「已生成 PDF：…pdf」 | 1 |
| 17 | `ppt_write` | write | slides, title | subtitle='', org='', date_text='', filename='' | ok「已生成 PPT：…pptx」 | 1 |
| 18 | `xlsx_write` | write | sheets | filename='' | ok「已生成 Excel：…xlsx」 | 1 |
| 19 | `diagram_make` | write | kind, spec | title='', filename='' | ok「已生成图：…/outputs/figures/…png」 | 1 |
| 20 | `skill_list` | read | — | — | ok「技能库为空（skills/ 目录下没有 .md）。」（第 9 步） | 0 |
| 21 | `skill_load` | read | skill_id | — | ok「没有「zhidu」这个技能。可用：。…」（第 9 步） | 0 |
| 22 | `skill_read_file` | read | path, skill_id | — | ok「没有「zhidu」这个技能。」（第 9 步） | 0 |
| 23 | `std_check` | read | — | limit=8 | ok 联网核验 `GB/T 22239-2019` → state=现行；断网模拟见 M-2 | 0 |
| 24 | `web_search` | read | query | top_k=5 | ok 必应 RSS 返回条目（本次标题相关性差）；断网模拟见 M-2 | 0 |
| 25 | `profile_get` | read | — | — | ok 初始 `{"profile": {}}`；写入后返回测试档案 | 0 |
| 26 | `profile_set` | write | — | org_full='', org_short='', doc_prefix='', author='', department='', contact='', phone='', style='', terms='', standards='', banned='', replace=False | ok「已记住：单位全称=第5步验收测试单位；…」 | 0 |

## 问题清单（按级别）

### blocker

无。

### high

| ID | 问题 | 证据 | 归属与建议 |
|---|---|---|---|
| H-1 | 模型端口未注入时，`doc_revise` 把 `ModelPortNotConfigured` 吞掉，返回 status=ok 的「原稿不需要改动（或模型没给出有效修改）」；`doc_long_write`（need_only）返回泛化的「我理解你要写的是一份**文件**。」。两者都无法让调用方区分"真的不用改/需求为空"与"模型不可用"，与验收清单第 2 条"失败如实返回 ERROR、不得包装成功"不符。 | `verify_host_tools.json→calls`（doc_revise、doc_long_write）；`kb_core/tools/doc_revise.py:147-160` 宽 `except`；`long_doc.py` 解析需求失败同样静默。旧 `rag-stack/tools/doc_revise.py` 同为该语义（基线既有）。 | 非本步改动引入。建议第 6 步注入 `model_port` 时（G2 前）让 `ModelPortNotConfigured` 明确抛 `ToolError`，或在工具层返回可判别的失败；`doc_long_write` 的正文生成路径本步未覆盖，第 6/13 步补验。 |
| H-2 | `doc_render` 在渲染器不可用时返回 status=ok 的「排版预检没跑起来：…」而非 `ERROR:`；且其返回文本从不包含生成的 PDF 路径，即使渲染成功 Host 也无法从返回内容提取并登记产物（`doc_render` 在 `OUTPUT_FILE_TOOLS` 中，但实际永远登记不到）。 | `verify_host_tools.json→calls[doc_render]`（本机既无 dsh 渲染器也无 LibreOffice）；`kb_core/tools/doc_render.py:277-298,323-327`（`format_report` 无 PDF 路径，`doc_render` 忽略 `ok=False`）；旧 `rag-stack/tools/doc_render.py` 同语义；t1 交接也已列此风险。 | 非本步改动引入。建议：渲染失败时抛 `ToolError`/返回可判定失败，成功时在返回文本或 `ToolResult.data` 中带 `pdf` 路径（Host 已能从 `data` 提取）；或明确从 `OUTPUT_FILE_TOOLS` 说明范围。

### medium

| ID | 问题 | 证据 | 归属与建议 |
|---|---|---|---|
| M-1 | `ProductFileService` 为 metadata-only；同一路径被就地改写时（`doc_add_image` 覆盖 `doc_write` 的 docx），旧记录仍指向同一 `path`，但其 `size/sha256` 与磁盘不一致，按 path 读取旧 artifact 会拿到新字节。 | `verify_host_tools.json→checks.file_registration.record_checks`：旧记录 38727/磁盘 63522、sha 不匹配；新记录正确。`product/files.py` `put_path` 按 (path, sha, size) 去重，不会淘汰旧记录。 | 设计边界内，但第 14 步 `ArtifactService` 持久化字节前需处理：同 path 新内容时标记/替代旧记录，或消费端按 sha 校验。建议第 14 步前解决，并在第 5 步文档注明。 |
| M-2 | 外网失败时的错误口径：模拟 `_fetch` 抛 `ConnectionError` 后，`web_search` registry `status=ok`、返回 JSON（含 `error` 字段）；`std_check` registry `status=ok`、`offline=true` 且 `all_current=true`。内容如实说明断网，但 Host 不会返回 `ERROR:`，`all_current=true` 易被误读为"已核实现行"。 | `verify_network_failure_path.json`；本次真实网络可用时两者调用成功（见 26 工具表）。旧 `rag-stack` 同语义（`web_search`/`std_check` 返回 dict，registry 字典无 `ok:false` 即成功）。 | 非本步改动引入。建议后续让 `web_search` 失败返回 `ok:false`/抛 `ToolError`；`std_check` 断网时不要设 `all_current=true`（或改为 `verified=false`）。本次"允许外部失败但要如实记录"已在内容层满足，记录为遗留口径。 |
| M-3 | 真实 `ToolManager.initialize()` 在当前 venv 不能执行：`xxhash` 缺失；安装 `mcp` 后直接导入 `loaders.mcp` 触发 LangBot 既有循环导入（`mcp` → `core.app` → `agent` → `runner.resource_builder` → `mcp`，仅在 `core.app` 未预先导入时）；验收期间 `pyproject.toml`/`uv.lock` 被并发加入 sqlalchemy/regex/mcp/aiocqhttp（未提交）。 | `verify_host_tools.json→checks.tool_manager_initialize_real`（`ImportError: cannot import name 'MCP_TOOL_LIST_RESOURCES'...`）；`git-state.txt`（xxhash MISSING、未提交依赖 diff）；`verify_host_tools.json→checks.tool_manager_initialize_wiring_stubbed`（替身验证通过）。 | 第 6 步（LangBot boot / G2）前置环境，不是第 5 步 host 逻辑；建议在 G2 前补齐并提交依赖、按真实 boot 顺序复验 `initialize()`。 |

### low

| ID | 问题 | 证据 | 归属与建议 |
|---|---|---|---|
| L-1 | 图片 OCR 路径不可用：`doc_read` 延迟 `import ocr_engine`，kb-next 无此模块；图片读取先发进度再返回 `ERROR:`。 | `verify_host_tools.json→calls` 图片调用；`kb_core/tools/doc_read.py:303-306`。 | kb_core 抽离时未迁入 `ocr_engine`（旧仓库工具依赖）；非第 5 步范围，建议在迁移旧工具依赖时补。 |
| L-2 | `scripts/check.sh` 的 ruff 范围不含 `src/langbot/pkg/provider/tools`；`toolmgr.py` 有 3 条 `I001`（import 排序）。 | `targeted-tests.txt`：基线 `e3c3235` 的 toolmgr.py 同样 3 条；`host.py`/`files.py`/两份测试 `All checks passed!`。 | 既有问题，非本步引入。建议后续把 provider/tools 纳入 lint 并单独清理。 |
| L-3 | t1 交接摘要称 fallback 优先序为 `native→host→plugin→skill→platform→mcp`；实际代码为 `native→host→plugin→mcp→skill`，platform 没有 fallback 分支（均与基线一致，本步只在 native 后插入 host）。 | `toolmgr.py:783-822`（当前）与 `git show e3c3235:...toolmgr.py` 对比；`verify_host_tools.json→checks.tool_manager_routing`。 | 文档口径更正即可，不影响实现。 |
| L-4 | 附录 A 把 `doc_check` 的权限标为 `read`，而 `kb_core` registry 与旧 `rag-stack/tools/doc_check.py`（1041 行）均为 `permission=PERM_WRITE`；附录 A 自身又要求「保持旧工具语义」。 | `verify_host_tools.json→checks.schema.per_tool.doc_check.permission='write'`；旧仓库 `rag-stack/tools/doc_check.py:1041` `PERM_WRITE`。 | 文档口径不一致，非遗漏实现。建议把附录 A 的 `doc_check` 权限改为 write，或在第 9/17 步权限矩阵中确认。 |

### 未覆盖项 / 需第 9 步或后续步骤补验

- 第 9 步资源未迁入：8 套模板（`doc_template_list` 为空；`doc_from_template`/`doc_template_outline` 返回 `ERROR:`）、12 个 Skill（`skill_list` 为空；`skill_load`/`skill_read_file` 返回不存在文案）、写作规范（`doc_rules` 为空）。按计划第 9 步验收。
- 模型依赖路径未覆盖（无 `model_port`）：`doc_long_write` 正文生成、`doc_revise` 实际改稿与改稿/对比稿产物；`doc_long_write` 仅验证 `need_only=True` 可调用。第 6/13 步补验。
- 渲染成功路径未覆盖：`doc_render` 本机无渲染器/LibreOffice，未产出 PDF，无法验证其成功返回与文件登记（见 H-2）。
- `doc_from_template` 8 模板逐个生成未覆盖（模板未迁入）。
- `doc_read` 图片 OCR 成功路径未覆盖（无 `ocr_engine`）；已覆盖 docx/pdf/pptx/xlsx 与图片失败路径。
- `doc_check` 仅验 `fix=False, verify_*=False` 的干净样本；`fix=True`、引用核实、标准核验路径未覆盖（非第 5 步重点）。
- `kb_search` 真数据根仅验一条查询（「网络安全等级保护」）；空根与真根的行为均已记录。
- `doc_add_image` 的 `kind+spec` 现场画图路径未单测（本次用 `image_path` 路径成功）；`doc_write` 的 `toc/cover` 等参数默认值以 schema 核对为准。

## 证据文件

| 文件 | 内容 |
|---|---|
| `verify.md` | 本报告 |
| `check.txt` | `./scripts/check.sh` 完整输出（exit 0） |
| `targeted-tests.txt` | 第 5 步定向 pytest / ruff（含基线对比） |
| `git-state.txt` | 验收时 HEAD、工作区、未提交依赖 diff、关键包可用性 |
| `verify_host_tools.py` / `.json` / `.log` | 主验收脚本与完整结果（26 工具 schema、31 次调用、错误探针、进度、文件登记、路由、socket） |
| `verify_kb_data_root.py` / `.json` / `.log` | 真实测试知识根（step-4-kb-root）的 kb_search/kb_stats/kb_list_folders |
| `verify_network_failure_path.py` / `.json` | 模拟断网的 web_search/std_check 返回口径 |
| `docs/evidence/step-4/smoke.*` | 第 4 步已有测试知识根与模型路径来源（复用） |

## 复现命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next
./scripts/check.sh                                   # → check.txt
.venv/bin/python -m pytest tests/product/test_host_tools.py tests/product/test_product_files.py -q
.venv/bin/python docs/evidence/step-5/verify_host_tools.py
.venv/bin/python docs/evidence/step-5/verify_kb_data_root.py
.venv/bin/python docs/evidence/step-5/verify_network_failure_path.py
```

> 主脚本与补充脚本均在 `kb-next-dev/` 下新建临时测试根；不写 `rag-stack/data`，不 commit。
