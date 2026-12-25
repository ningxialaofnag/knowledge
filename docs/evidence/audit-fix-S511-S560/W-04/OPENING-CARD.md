# W-04 开工卡（S-533）

1. **当前步骤/门禁**：A 批第 4 条 W-04 / S-533：`writing_prep` 与 `writing_pipeline` 各自锁/整份读改写同一会话 `meta_json`，互相覆盖；pipeline 事件无 run_id，旧 run 事件可改当前状态。按单条施工规则先红后绿；尚未过关，不开始 W-05/W-06。
2. **依据条款**：
   - 铁律（2026-12-20）：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；范围外问题只登记 `docs/ISSUES.md`，不顺手修；没有用户明确命令不改文件/配置/服务/端口，不加独立进程/服务/端口，不换壳；涉及生产/线上先报范围等确认。
   - 2026-12-25 21:05 用户指令：本机 `/Users/kevin/知识中枢` 的 `sync-055` 是唯一开发主线；NAS 及 NAS 上 DSH 不再开发、不再改代码或配置，只作为生产部署环境。
   - 2026-12-25 用户要求：按 `docs/audit/2026-12-25-writing-system-audit.md` 的审计项形成任务清单，一条一条修复；`docs/修复任务清单-审计S511-S560.md` 的 W-04 / S-533：任务“统一会话 meta 的写锁/CAS，pipeline 事件带 run_id，禁止旧事件覆盖当前”；完成判据“prep 与 pipeline 并发探针不丢 route/skills/versions；旧 run 事件被拒绝；单写者口径有测试”；前置：无。
   - `kb-next/AGENTS.md` 开工硬闸门与范围条款（开工卡六项、范围外只登记、改一处不扩散）；系统语义第 4 条“状态与历史”与第 6 条“不新增服务/端口/进程/框架/存储，不重写现有状态机”。
3. **本步批准范围（只修 W-04）**：
   - `kb-next/src/langbot/pkg/product/conversations.py`：在 `ProductConversationStore` 提供 per-conversation 的 meta 原子读改写入口（统一 asyncio 锁 + 回调），覆盖所有相关 `meta_json` 写路径。
   - `kb-next/src/langbot/pkg/product/writing_prep.py`：`_persist` 改为经 store 的统一读改写入口写 `writing_prep`，不再自行 get→整份 meta 覆盖。
   - `kb-next/src/langbot/pkg/product/writing_pipeline.py`：pipeline 状态增加/保留 `run_id`；`begin_*`、写入事件、完成/失败回写传播 run_id；旧 run 事件明确拒绝。
   - `kb-next/src/langbot/pkg/product/webchat.py`：`_persist_pipeline` / `_update_pipeline` 经 store 统一入口；`_stream_writing` 为每次运行生成并贯穿 run_id；prep 阶段 pipeline 更新同样带 run_id，旧流事件忽略。
   - 相关现有测试中的内存替身：补齐统一 `update_meta` 入口；新增 W-04 回归（新文件或现有写作测试），旧测试若固化“跨 run 合并”错误契约则按产品契约改写并保留并发样例与说明。
   - 本任务证据 `docs/evidence/audit-fix-S511-S560/W-04/`（`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`ruff.txt`、`full-check.txt`、`README.md`）。
   - 复核补充（主代理 2026-12-25 指出）：`webchat.py` confirm 分支 readiness 失败回填必须绑定本次流自己的 `pipeline_run_id`，旧 run A 不得在 B 已开始后把 B 的 pipeline 改回 `awaiting_confirm`；新增“A 回填时 B 已为当前 run”失败回归与正常 readiness 回填回归；证据增加 `readiness-red.txt` / `readiness-green.txt`。
4. **本步明确不做**：
   - 不改 W-01～W-03 已提交行为；不开始 W-05（损坏 meta 隔离/告警）、W-06（访谈失败回滚）或任何其他审计项。
   - 不新增表/schema/服务/端口/进程/存储/框架；不改数据结构字段名与对外 API/事件类型契约；不做跨进程锁，只做本进程 asyncio 单写者并如实说明限制。
   - 不改历史/现有会话数据；旧数据无 run_id 只做读取/前进兼容，不清空、不重建库。
   - 不改服务、NAS 生产、配置文件、版本号、打包或发布；不 `git commit/push`。
   - 不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`（待主代理复核后统一更新）。
   - 不修 S-533 之外的审计项；发现计划外缺陷只报告，不顺手改。
5. **验收方法/命令**：
   - 先写失败回归（红）并保存 `test-red.txt`：prep `_persist` 与 pipeline 事件/更新并发交错后 route_plan / requested_skills & 选中集合 / versions / 其他已有 meta 字段不丢；带 run_id 的旧 run/过期事件被拒绝且当前 run 事件正常合并；旧数据无 run_id 可读、下一次运行后旧事件被拒绝；统一 store 入口为唯一 meta 写路径（替身拦截 `update(meta=...)`）。
   - 定向：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing_meta_coordination.py tests/product/test_writing_pipeline.py tests/product/test_product_conversations.py tests/product/test_webchat.py tests/product/test_writing_prep.py tests/product/test_writing_prep_route.py tests/product/test_writing_switch.py tests/product/test_writing_tasks.py tests/product/test_need_brief.py tests/product/test_step13_models.py tests/product/test_step14_legacy.py -q`
   - 写作核心契约回归：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing.py tests/product/test_writing_quality.py tests/product/test_writing_review.py tests/product/test_writing_prompt_contract.py tests/product/test_writing_multi_skill.py tests/product/test_writing_readiness.py tests/product/test_writing_route.py -q`
   - Lint：`cd kb-next && .venv/bin/ruff check src/langbot/pkg/product/conversations.py src/langbot/pkg/product/writing_prep.py src/langbot/pkg/product/writing_pipeline.py src/langbot/pkg/product/webchat.py tests/product/test_writing_meta_coordination.py tests/product/test_writing_pipeline.py tests/product/test_webchat.py`
   - 全量：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（基线 1200+103，exit 0）。
   - 复核补充定向：`cd kb-next && .venv/bin/python -m pytest tests/product/test_writing_meta_coordination.py -q -k "readiness_backfill"`（修复前 1 failed / 1 passed，修复后 2 passed）。
   - 关键红/绿/全量数字保存到 W-04 目录对应日志与 `README.md`。
6. **计划外/待确认事项**：无。开工前已核对：当前分支 `sync-055`，HEAD `d021ad83`，工作区干净（W-01～W-03 已提交）。
