# 第 16 步独立复核（第 2 轮）

复核者：`step16-verifier`（只读复核；复核对象 `e23501c`，当前 HEAD；除本文件外未改仓库文件、未提交、未触碰生产 `rag-stack` 数据或服务、未打 fpk）。

复核依据：`docs/evidence/step-16/review.md`（首轮 needs_revision，2 blocker / 2 high / 7 medium / 5 low）、`docs/evidence/step-16-rework/README.md`、`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md` 12.1 与 `docs/施工计划-第二步智能体改版.md`。

## 结论

**VERDICT: pass**（0 blocker / 0 high / 0 medium / 4 low，均为非阻塞残余）。

首轮 B1、B2、H1、H2 和 M1–M7 均有可复现的实现与验证证据；本轮独立复跑得到与作者一致的 **定向 36 passed、smoke 44/44、check 715+54 EXIT=0、UI matrix/audit 各 65 项 FAIL:0**，并在临时 unix socket 网关下实际验证了 `/writing`、`/api/chat/session` 与 `universe.js` 的单前缀。L1–L5 的代码/测试/文档处置基本落地；仅余下文 4 条低风险残余。

| 首轮项 | 第 2 轮结果 | 复核落点 |
|---|---|---|
| B1 `/writing` 丢弃 `text`/`role_progress` | **已修复 / 验证通过** | `templates_user/agent.html:948-996` 增加角色进度与 `text` 消费；`tools/ui/audit.py:141-166` 注入事件并断言 `.role-row`、`.err` 与正文可见；UI audit 通过 |
| B2 `X-Forwarded-Prefix` 双重前缀 | **已修复 / 验证通过** | `web_user/prefix.py:45-56` 只做服务端改写（页面/用户壳静态资源）；`templates_user/agent.html` 去掉 `B/API`，`static_user/universe/universe.js:115-119` 去掉 `appBase()`；真实临时网关实测无 `/kb/kb/` |
| H1 写作分支不读会话资料区 | **已修复 / 验证通过** | `product/webchat.py:1476-1503` 按 `material_sid`/uuid 读取 `kb_core.materials.context_block` 合并进 `materials`；`test_webchat.py:516` 通过 |
| H2 聊天页技能选择/导入与死链 | **已修复 / 验证通过** | `agent.html` 已删除技能选择/导入 DOM 与 JS；全仓模板无 `/api/skills/import`、`?page=extlib`、`settings#dirsync` 调用；smoke 与 UI audit 断言无 `skillBtn/skillPanel` |
| M1 `GET /api/config` 泄露旧字段 | **已修复 / 验证通过** | `knowledge_settings.py:216-230` 与 `routes_shell.py:378,391` 按 `SPEC` 投影；定向测试读取注入的 `ai.model`、`inbox_dir`、未知键后均不透出 |
| M2 docx 预览缺 mammoth 必 500 | **已修复 / 验证通过** | `web_user/doc_preview.py:38-73` python-docx 降级；定向测试与独立直接调用 `doc_preview.render()` 均通过（段落/表格） |
| M3 资料区 20MB 与全局 10MB 冲突 | **已修复 / 验证通过** | `api/http/controller/main.py:16,68,88` 全局 30MB 与中文错误；`routes_materials.py:20,114` 保留 20MB 单份校验；常量关系测试通过 |
| M4 完整 boot 丢基础契约 | **已修复 / 验证通过** | `routes_shell.py:167-255` 补齐 `/api/product/status`、`about` 的 edition/commit/third_party、`version` 字段与 404 JSON；smoke 对应检查通过 |
| M5 通配 CORS / 缺安全头 | **已修复 / 验证通过** | `controller/main.py:63-68` 移除 `quart_cors`；`routes_shell.py:99-106` 补 4 个安全头并移除 ACAO；smoke `security_headers` 通过 |
| M6 设置缺采集/目录同步节 | **已修复 / 按范围落地** | `templates_user/main.html:389,433-438,469` 增加“采集与同步”说明节并纳入设置标题映射；ROUTE-MAP 同步记录。实际 `/api/dirsync*` 仍未挂载，与施工计划第 28 行旧 worker 保留口径一致 |
| M7 未知 `?page=` 静默落 dashboard | **已修复 / 验证通过** | `templates_user/main.html:361-377,509-515` 新增不可用页并显示原始请求 page；UI 两套巡检含 `unavailable` 页，`?page=extlib` 通过 |
| L1 检索参数/响应与最小壳、`/api/ask` 重复注册 | **已修复** | `routes_knowledge.py:51-104` 补 `min_sim/min_bm25/nocache`、`index_size`、`X-KB-Cache`；`:137` 改为按 POST 检查；独立最小壳路由检查 `/api/ask` 仅一条 POST |
| L2 包数据未含用户壳资源 | **已修复** | `pyproject.toml:75-79` 加入 `templates_user/**`、`static_user/**`；本轮未构建 wheel |
| L3 空断言与关键覆盖缺口 | **已修复** | `test_step16_user_shell.py` 新增前缀/配置/上传上限/docx/安全头/404 测试；`test_webchat.py` 新增写作资料测试；UI audit 注入 B1 事件 |
| L4 一致性与健壮性残余 | **基本修复** | `--host` 帮助、根 `main.py` 文档、`ensureSession` 的 `source` 字段、配置写 RLock、前缀误伤文档预览均已修；异常文本回显仍保留，见下 |
| L5 暂缓清单对照说明 | **已补** | ROUTE-MAP 顶部与“采集与同步”设置节说明落盘 |

## 独立复跑结果（实际执行）

均在临时 `KB_ROOT`/LangBot 根与临时端口执行；顺序运行，未并发重载；生产 `8765` 未操作。

1. 定向测试：

   ```bash
   cd /vol2/@appdata/trim.knowledgehub/kb-next
   .venv/bin/python -m pytest -q tests/product/test_step16_user_shell.py \
     tests/product/test_dev_core.py tests/product/test_webchat.py
   ```

   结果：**36 passed, 10 warnings in 4.63s**（EXIT=0）。覆盖 B1 事件/页面断言、B2 `/writing` 与 `universe.js` 前缀、H1 写作资料、M1/M2/M3 回归及最小壳路由。

2. 真实 boot 冒烟：

   ```bash
   .venv/bin/python tools/smoke_step16.py --json
   ```

   结果：**pass=true，44/44 checks**，临时 boot 根 `/tmp/kb-next-step16-pqu6f82q`，启动耗时 13.38s；`writing_handles_text`、`writing_handles_role_progress`、`writing_prefix_no_double`、`universe_prefix_no_double`、`config_no_legacy_model`、`product_status_200`、`about_third_party`、`about_commit`、`security_headers` 均为 true。与作者证据一致。

3. 全量检查：

   ```bash
   ./scripts/check.sh
   ```

   结果：**EXIT=0，715 passed + 54 passed**（51.01s + 4.67s），与作者证据一致。

4. UI 巡检（临时 18766 服务，临时 LangBot 根，dev 知识根 + 只读模型路径）：

   ```bash
   /vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/matrix.py \
     --url http://127.0.0.1:18766/ --out /tmp/kb16r2-ui-matrix
   /vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/audit.py \
     --url http://127.0.0.1:18766/ --out /tmp/kb16r2-ui-audit
   ```

   结果：matrix **pass=true，rows=65，failures=0，FAIL:0**；audit **pass=true，pages_checked=65，failures=0，FAIL:0**。audit 实际注入 `role_progress`（含 failed）与 `text` 事件，断言 `writing_text_event`、`writing_role_progress`；同时确认新壳未知 page 为“入口暂缓”。

5. 临时真实网关（不是仅用请求头模拟）：

   启动 `gateway/kb_gateway.py /tmp/kb16r2-gw.sock --prefix /kb`，`PRODUCT_PORT=18766`，通过 `curl --unix-socket` 访问：

   - `/kb/writing` → 200，HTML 内为 `fetch('/kb/api/chat/stream'`、`href="/kb/?page=docs"`，无 `/kb/kb/`；
   - `/kb/nebula/universe/universe.js` → 200，`apiGet('/kb/api/nebula/meta')`，无 `/kb/kb/`；
   - `POST /kb/api/chat/session` → 200，返回产品会话 JSON。

   结论：B2 的核心“页面 API 与星图 JS”在真实网关下为单前缀。另核对了 `/agent`、`/?page=graph`、`/nebula`、`/neural`、`/nebula/mock` 的 302：Location 为相对地址，在 `/kb/...` 基准下解析后仍保留 `/kb`。

6. 其他针对性核验：

   - **M6**：用 Playwright 打开 `http://127.0.0.1:18766/?page=settings#dirsync`，`#pageTitle` 为“系统设置”，`.set-panel.on[data-set="dirsync"]` 可见，按钮“采集与同步”可见，console errors 为空；`/api/config` 响应仅含 `ai/conversation/graph/schedule/upload` 且 `ai` 无 `model`。
   - **M2**：用仓库 `.venv` 直接生成 docx 并调用 `doc_preview.render()`，标题/段落/表格均进入 HTML，未再触发 `ModuleNotFoundError`。
   - **L1**：用最小 `create_app` 检查 `/api/ask` 仅一条规则（`POST` + `OPTIONS`），无重复 POST。
   - **路由地图**：`.venv/bin/python scripts/map_routes.py --out /tmp/kb16r2-rm.md` 输出 routes=197，与 `docs/ROUTE-MAP.md` `diff` 为空。
   - **生产隔离**：复核前后 `8765` 仍由 PID 1794 的旧 `rag-stack` 0.0.109 提供服务；未重启/改库/改配置，未打 fpk，未提交。

## 残余发现（均非阻塞）

### Low

1. **`agent.html` 残留无害样式/属性**
   - 位置：`src/langbot/templates_user/agent.html:292`（`#skillBar` CSS）、`:529`（`.top-link.extlib` CSS）、`:572-573,592`（`data-path` 属性）、`:1518`（“模型服务”旧注释）。
   - 现状：对应 DOM、JS、`/api/skills/import*` 调用均已删除，运行时无入口、无网络请求；仅剩死 CSS/属性/注释。建议后续清一次，不影响功能。

2. **新增 `settings-dirsync` 页未进入自动化 UI 巡检**
   - 位置：`tools/ui/matrix.py:39-44`、`tools/ui/audit.py:44-50` 仍为原 13 页清单，未列 `/?page=settings#dirsync`。
   - 本轮已用 Playwright 手工验证该节可见且无 console error；因题目期望仍为各 65 项，未改脚本。建议后续增加该页（会变成 70 项）后保留手工结论作为佐证。

3. **异常文本回显仍保留（首轮已记录为可接受项）**
   - 位置示例：`src/langbot/pkg/product/web_user/routes_knowledge.py:68`（`str(exc)[:160]`）、`routes_shell.py:390`（配置写入异常）。
   - 现状：本地单用户、仅绑定 `127.0.0.1` 时可接受；S-336 已明确记录。若未来对外部署，建议改为统一错误码并仅写日志。

4. **复验结论索引需在收尾提交补链接**
   - 位置：`docs/evidence/step-16/README.md:3`、`docs/HANDOFF.md:26` 目前只链接首轮 `review.md`，仍写“复验结论尚未出具”。
   - 本文件已落盘 pass 结论；按本题限制，复核者只写本文件、不改其他文档。建议 lead 在收尾提交中把 `review-2.md` 补入 README/HANDOFF；这是文档索引收尾项，不构成第 17 步的阻塞条件。

## 对 M6 范围的说明（非缺陷）

M6 的“采集与同步”节为明确的暂缓说明，不恢复 `/api/dirsync*` 实际配置能力；这与 `docs/PLAN-知识中枢重大改版技术方案-v1.2-评审稿.md:28,236` 中旧知识维护 worker（含目录同步）继续留在旧仓库、第 20 步前不迁移的口径一致。若 lead 希望本轮就恢复 dirsync 的实际读写，那是范围扩展，不在首轮 M6 的可选修法内。

## 是否建议进入第 17 步

**建议进入。** 首轮两项 blocker（B1、B2）、两项 high（H1、H2）及 M1–M7 的可见/契约缺口均已关闭，独立复跑数字与作者证据一致，生产未改动；剩余 4 条均为低风险清理/测试覆盖/文档索引项，可在第 17 步开工前或后续提交中顺带处理。
