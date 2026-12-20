# 第 17A/17B 步独立复核（设置六节）

- 复核日期：2026-12-20
- 复核者：`step17-verifier`（只读；未改业务代码、未提交、未打 fpk、未推镜像）
- 复核对象：`kb-next` HEAD `9cb792d`（第 17B 步），前一提交 `d5784ab`（第 17A 步）
- 工作区：`/vol2/@appdata/trim.knowledgehub/kb-next`（复核前后 `git status --porcelain` 为空）
- 生产保护：生产 `8765` 全程未动，复核结束时 `GET http://127.0.0.1:8765/api/about` 仍为 200；未使用生产 `rag-stack` 数据；未监听/占用 `5300`
- 临时环境：`/tmp/kb-next-verify-dev`（复制 `kb-next-dev/langbot-data` 的临时数据根）+ 临时端口 `127.0.0.1:18765`。测试按顺序执行，结束后已停止进程并确认 `18765` 关闭

## 结论

**pass**

| 级别 | 数量 |
|---|---:|
| blocker | 0 |
| high | 0 |
| medium | 2 |
| low | 5 |

建议：**允许进入第 18 步（扩展中心）**。第 17A/17B 的核心验收项均经独立复跑成立；未发现越权写入、密钥回显、第二后台/React 控制台或假称“已实现扩展安装”的问题。进入第 18 步前或同批建议先处理 M1/M2 与 L1–L5（均不阻塞第 18 步开工），其中 M2 的 schema 契约与 L1 的过期文案应在扩展中心 UI 开工前修正。

## 一、独立复跑命令与结果

所有命令均在 `kb-next` 工作目录执行，逐项顺序运行，无并发。

### 1. 设置冒烟（真实 boot + Quart test client，临时根）

```bash
.venv/bin/python tools/smoke_settings.py --json
```

结果：`EXIT=0`，`pass=true`，**28/28 checks 全 true**，临时根 `/tmp/kb-next-step17a-3a20kwxq`，boot 11.73s，覆盖 schema 六节、policy、provider/密钥不回显、模型与默认模型、对话助手读写/未知工具拒绝/非法轮数拒绝、流程五角色/锁定/角色读写与还原/策略、扩展只读清单且无 Skill 正文、渠道与入站、policy 写入、`/admin/` 与 `/api/v1` 404。

核对 JSON：含调试字段 `root`、`kb_root`、`model_create_status`、`model_create_payload`（第 34、35、37–38 行）；`--json` 的 stdout 混有日志文本，严格解析应以 `--out` 文件为准。检查项本身是真实 HTTP/服务断言，未发现“空断言/伪装检查”。

### 2. 全量静态检查与回归

```bash
./scripts/check.sh
```

结果：`EXIT=0`；`715 passed, 11 warnings`（product + native_agent）+ `54 passed, 4 warnings`（kb_core + legacy），与作者声明一致。

### 3. UI 审计（320/390/768/1024/1440 × 20 页）

```bash
/vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/audit.py \
  --url http://127.0.0.1:18765/ --out /tmp/verify-ui-audit
```

结果：**100 项（20 页 × 5 档）`== FAIL: 0 ==`**，`audit.json` 中 `pass=true`、`failures=[]`、`pages_checked=100`；含六个智能体设置页，均检查 `settings_tab`（当前面板唯一）与 `no_console_errors`。

### 4. UI 矩阵/越界巡检（同上 100 项）

```bash
/vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/matrix.py \
  --url http://127.0.0.1:18765/ --out /tmp/verify-ui-matrix
```

结果：**100 行（20 页 × 5 档），`FAIL: 0`**，`pass=true`、`failures=[]`；所有行 `off=0 errors=0`。

### 5. 额外 API 实测（临时 dev 服务，curl）

| 项目 | 命令/请求 | 结果 |
|---|---|---|
| schema 六节与版本 | `GET /api/product/settings/schema` | 200；sections=`models,chat,channels,workflow,extensions,policy`；version=`1.0.0`；field_ownership 16 条 |
| 对话助手读取 | `GET /api/product/settings/chat-agent` | 200；`agent.branch=chat`；固定 Agent UUID；返回 instructions/tools/model/context/rounds/timeout/effects，无密钥 |
| 对话助手写提示词 | `PUT /api/product/settings/chat-agent` `{"instructions":…+"[verify]"}` | 200；再 GET 已持久化；复核后还原为原文 |
| 未知工具拒绝 | `PUT …/chat-agent` `{"tools":["definitely-not-a-tool"]}` | 400 |
| 非法轮数拒绝 | `PUT …/chat-agent` `max_tool_iterations` = 0 / 101 / `"x"` | 全部 400 |
| 测试接口（不存在模型） | `POST …/chat-agent/test` 不存在的 model_uuid | 400，未发起外部模型请求 |
| 流程读取 | `GET /api/product/settings/workflow` | 200；`workflow.locked=true`；角色固定五项 `draft,initial,detailed,final,revise`；含 recent_runs（executions/cases/total） |
| 角色写入/还原 | `PUT /api/product/settings/workflow` 改 draft 提示词，再还原 | 均 200；还原后与原始逐字相等；不改其他角色/骨架 |
| 未知角色拒绝 | `PUT …/workflow` `{"role":"hacker"}` | 400 |
| 仅非白名单字段 | `PUT …/workflow` `{"role":"draft","graph":…,"nodes":…}` | 400（无可保存字段） |
| 合法字段+未知字段 | `PUT …/workflow` `{"role":"draft","instructions":…,"graph":…}` | 200，graph 未生效（但未知字段被静默忽略，见 L3） |
| 扩展只读列表 | `GET /api/product/settings/extensions`（无 body） | 200；12 个内置 Skill，无 `body` 字段；plugins=[]、`plugin_runtime_enabled=false`；note 明写安装/升级/启停/角色挂接在第 18 步 |
| 权限隐藏字段 | `PUT /api/product/settings/policy` `{"values":{"hidden_field":"…","model_key":"…"}}` | 400 `unknown_setting`；读回值中不存在这些键 |
| 旧入口不可达 | `GET /admin/`、`/api/v1`、`/api/v1/agents`、`/mcp` | 全部 404 |
| 写操作审计 | 读取临时根 `langbot-data/logs/settings-audit.jsonl` | 仅 `time/actor/action/object/fields`；fields 只有字段名（如 `instructions`、`model_uuid`、`tools`、`timeout_seconds`、`inbound_allowlist_json`），无字段值/密钥 |

### 6. 浏览器交互（Playwright，1440×900；保存后还原）

- 对话助手：修改提示词并点击“保存对话助手”→ 状态“对话助手已保存”，GET 确认已落库；随后还原。
- 写作角色：修改 draft 提示词并点击“保存 起草”→ 状态“角色已保存”，GET 确认已落库；随后还原。
- 权限与出站：点击“保存权限与出站”→ 状态“权限与出站已保存”，值未变化；随后确认 policy 与原值一致。
- 浏览器 `console_errors: []`（含 pageerror）；三处保存均无报错。
- 五个宽度（320/390/768/1024/1440）实测：12 个设置标签均存在，点击六个智能体标签均能切换到唯一 `.set-panel.on`；六个面板逐项越界计数与 `document.scrollWidth - innerWidth` 均为 0；移动端标签换行可点。

## 二、逐项核对表

| # | 核对项 | 结果 | 证据/说明 |
|---|---|---|---|
| 1 | 六节存在且能读写：模型、对话助手、渠道、流程与角色、插件与 Skill、权限与出站；入口为 `/` 的“系统设置” | 通过（扩展节按计划只读） | `main.html:404-417` 六个 tab 与 `467-591` 六个面板；schema 六节；API 实测；UI tabs 12 个、六节可切换。扩展节为只读已装清单，安装/启停/挂接明确标注第 18 步 |
| 2 | 写操作只走产品 API 与单一写入路径；密钥/令牌不回显；`/admin/`、`/api/v1`、`/mcp` 不可达；无 LangBot React/5300 | 通过 | 设置写路由集中在 `product/settings/*`；模型写走 `ProductModelService`、渠道走 `ProductChannelService`、流程角色走 `ProductWritingService.update_role`、对话助手走 `agent_service.update_agent`（仅固定 chat Agent）；provider 响应只返回 `api_key_set`，渠道只返回 `token_set`；`/admin/`、`/api/v1*`、`/mcp` 均 404；`5300` 无监听；未发现旧 `/api/models*` 写入口 |
| 3 | 对话助手 API：GET/PUT、测试；固定 chat Agent，不创建任意 Agent，不改写作角色 | 通过 | `chat_agent_api.py:237-281` 仅 GET/PUT 固定 `ensure_default_chat_agent()` 结果与 test；PUT 白名单字段为 instructions/model_uuid/tools/max_tool_iterations/timeout_seconds/context；未知工具、非法轮数拒绝；实测写对话助手前后写作五角色未变化 |
| 4 | 流程与角色：固定五角色骨架，不允许增删节点/改顺序；角色读写、统一模型、审改轮次/运行超时、最近执行与 case | 通过（含 1 低风险契约偏差） | `workflow_api.py:91-128` 返回 locked 与五角色；角色写经 `update_role` 并执行 `validate_writing_skeleton` 与图校验；`roles/<role>` 只接受五个角色；统一模型由 UI 逐角色调用同一 PUT（只改 model_uuid）；`policy` 写 `max_audit_rounds`/`run_timeout_seconds`；`recent_runs` 含 executions 与 case（含 failed stage/deliverables）。`/api/product/settings/runs` 独立路径未提供，见 L2 |
| 5 | 插件与 Skill：只读已装清单 + 明示第 18 步；如实标注且与计划边界一致 | 通过（schema 契约有偏差，见 M2） | `extensions_api.py:61-97` 仅 GET；UI `main.html:570` 与 API note 均明写本地/Release 安装、启停、角色挂接在扩展中心（第 18 步）；浏览器实测显示“插件运行时当前未启用…”，未假称可安装。但 `schema.py:279-288` 仍把该节 entries 标成 `writable: true`（仅契约不一致，无实际写路由） |
| 6 | 写操作审计只记动作/对象/字段名，不含值/密钥；覆盖模型/渠道/policy/对话助手/流程 | 通过 | `audit.py:17-33` 只写 time/actor/action/object/fields；模型/渠道/policy/对话助手/流程均调用；实测日志无值/密钥。审计失败不阻断保存（设计如此，注释已说明） |
| 7 | 多端 UI：六节在 320/390/768/1024/1440 可用、无越界、无 console error；移动端与设置标签导航正常 | 通过 | 独立复跑 audit 100/100 PASS、matrix 100/100 FAIL:0；额外在五档宽度逐一点击六节并统计越界均为 0；标签 12 个可点击切换；保存交互 console error 0 |

## 三、发现明细

### Medium

**M1｜第 17 步新增设置 API 无自动化单测进入 `check.sh` 回归**
- 位置：`scripts/check.sh:23-24`（仅跑 `tests/product tests/native_agent` 与 `tests/kb_core tests/legacy`）；`tests/product/` 无 `test_step17*`；`tools/smoke_settings.py` 未被 `check.sh` 调用。
- 影响：对话助手/流程/扩展/审计的回归目前只靠人工执行的外部冒烟与作者证据；后续改设置代码时 `check.sh` 仍会全绿但可能破坏六节行为。
- 复现：`ls tests/product | grep -i step17` → 无；`grep -n smoke_settings scripts/check.sh` → 无。
- 最小修法：新增 `tests/product/test_step17_settings.py`，至少覆盖：chat-agent 未知工具/非法轮数 400、未知角色 400、只读 extensions 无写路由、policy 未知键 400、`audit.record` 只写字段名；或将 `tools/smoke_settings.py` 作为 `check.sh` 的可选/独立步骤显式执行。不需要改产品行为。

**M2｜`schema` 把扩展节的“已安装/启停/版本/角色挂接”标成可写，实际本步只有 GET**
- 位置：`src/langbot/pkg/product/settings/schema.py:279-288`（`extensions` 节 `installed`/`enabled`/`version`/`roles` 均 `writable: True`）；实现 `src/langbot/pkg/product/settings/extensions_api.py:61` 只有 GET。
- 影响：手册 12.2 要求“页面用 schema 做只读态”，当前 schema 与第 17 步真实现状/第 18 步边界不一致；前端或后续开发者按 schema 会误以为可写。UI 文案已如实标注为第 18 步，故不构成假称已安装，但契约不应与实现相反。
- 复现：`curl -s http://127.0.0.1:18765/api/product/settings/schema | python3 -c 'import sys,json; d=json.load(sys.stdin); print([e for e in d["schema"]["sections"] if e["id"]=="extensions"][0])'` 与 `extensions_api.py` 路由比对。
- 最小修法：第 17 步证据阶段将该节 entries 的 `writable` 改为 `False`（或加 `planned_in: 18` 并在 `public_schema` 中说明），与第 18 步实现时再改回；同步更新 `docs/FIELD-OWNERSHIP.md` 的阶段说明与测试断言（如需要）。

### Low

**L1｜设置页与“关于”页保留“下一步/第 17 步接入”的过期文案**
- 位置：`src/langbot/templates_user/main.html:402`（“模型、渠道、流程等智能体设置将在下一步接入。”）、`:386`（“第 16 步用户壳只保留…”）、`:596`（“将在第 17 步作为系统设置内的新节接入”）。
- 影响：六节已上线，页面顶部和关于页却仍说“将接入”，与真实状态矛盾，影响真实性观感。
- 复现：打开 `http://127.0.0.1:18765/?page=settings` 与 `#about` 查看上述文案。
- 最小修法：改为“智能体设置已接入系统设置；安装/启停扩展在第 18 步扩展中心”，或直接删除过期句。

**L2｜手册 4.8 的 `GET /api/product/settings/runs` 未提供**
- 位置：`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md:776` 列有该路径；实现只在 `src/langbot/pkg/product/settings/workflow_api.py:68-73,110-113` 把最近执行与 case 合并在 `GET /api/product/settings/workflow` 的 `recent_runs` 中。
- 影响：功能（最近执行/失败原因/交付物）已可用且 UI 正常，但产品 API 表与实现有一处路径不兼容，外部调用方按手册会 404。
- 复现：`curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18765/api/product/settings/runs` → 404；`GET /api/product/settings/workflow` 的 `recent_runs` 有数据。
- 最小修法：二选一——在 workflow_api 增补只读 `GET /api/product/settings/runs` 返回同一 `recent_runs`（或将手册 4.8 该行改为 `/api/product/settings/workflow` 的 `recent_runs`），并同步 FIELD-OWNERSHIP/验收说明。

**L3｜对话助手/流程 PUT 对“合法字段 + 未知字段”静默忽略而非拒绝**
- 位置：`src/langbot/pkg/product/settings/chat_agent_api.py:144-181`（只按已知键分支处理，未校验 body 其他键）；`src/langbot/pkg/product/settings/workflow_api.py:145`（仅从 `_ROLE_FIELDS` 取字段，其余忽略；`:147` 空字段才 400）。
- 影响：不会越权改骨架（实测 `graph`/`nodes` 不生效），但不符合手册 12.2 “拒绝未知字段/整行覆盖”。客户端拼错字段名时返回 200，可能误以为已保存。
- 复现：`PUT /api/product/settings/workflow`，body `{"role":"draft","instructions":"<原文>","graph":{"nodes":[{"id":"evil"}]}}` → 200，graph 被忽略；`policy` 对未知键则正确返回 400（`store.py:37-39`）。
- 最小修法：在两个 PUT 入口预先校验 `set(body) - allowed_keys`，非空即 400 `unknown_field`；`chat_agent_api` 允许键为 `instructions,prompt,model_uuid,tools,max_tool_iterations,timeout_seconds,context`；workflow 允许 `role` + `_ROLE_FIELDS`。

**L4｜17B 冒烟证据与 17A 完全重复，且 JSON 带调试字段**
- 位置：`docs/evidence/step-17b/smoke.json:2`（time `2026-12-20 11:44:09`）与 `:34`（root `/tmp/kb-next-step17a-g4bxh1ut`）与 `docs/evidence/step-17a/smoke.json` 逐字节相同；`docs/evidence/step-17b/README.md` 声称 17B 完成后的 28/28 结果。另有 `root`/`kb_root`/`model_create_status`/`model_create_payload` 调试字段（37–38 行）。
- 影响：不影响功能；但 17B 的“最终副本”没有独立运行痕迹，且证据含本机临时路径/模型 UUID 等非必要调试信息。复核者已在 HEAD 上重跑得到 28/28，结论成立。
- 复现：`diff docs/evidence/step-17a/smoke.json docs/evidence/step-17b/smoke.json` → 无差异。
- 最小修法：在最终 HEAD 上重跑 `tools/smoke_settings.py --out docs/evidence/step-17b/smoke.json`，或复制一份带新时间/新临时根的独立结果；`smoke_settings.py` 的 `result` 去掉 `model_create_status`/`model_create_payload`（或只写入 stdout），并让 `--json` 只输出 JSON（日志走 stderr）。

**L5｜设置标签没有 `hashchange` 处理，同文档内仅改 hash 的跳转不切换面板**
- 位置：`src/langbot/templates_user/main.html:896-901`（`setSettingsTab` 用 `history.replaceState`，全文件无 `hashchange` 监听）。
- 影响：正常点击标签正常；但直接在同一页面把地址栏 hash 改为 `#agent_flow` 或浏览器前进/后退到不同 hash 时不会自动切换/加载。属于边角导航问题，UI audit 每页新建页面故未覆盖。
- 复现：打开 `/?page=settings#agent_chat` 后在同一文档执行 `location.hash='#agent_flow'`（或 Playwright 仅改 hash 的 goto），面板仍停留 chat。
- 最小修法：在 `main.html` 增加 `window.addEventListener('hashchange', () => setSettingsTab((location.hash||'#general').slice(1)))`（仅当在 settings 页时），并确保 `KB_AGENT_LOAD` 会被调用。

## 四、对第 18 步的建议

**建议进入第 18 步（扩展中心）**。第 17 步的六节框架、读写边界、固定流程骨架、扩展节只读边界、审计与多端 UI 均已独立复跑通过，且没有把“安装/升级/启停/角色挂接”冒充为已完成。第 18 步开始前建议先落一个小的收尾提交：修 M2（schema 扩展节 writable）、L1（过期文案）、L3（未知字段拒绝）、L5（hashchange），并补 M1 的 step17 API 单测；L2（`/runs` 契约）与 L4（证据重跑/去调试字段）可同批处理。上述均为非阻塞项，不改变本步 pass 结论。
