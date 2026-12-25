# W-06 开工卡（S-534）

1. **当前步骤/门禁**：A 批第 6 条 W-06 / S-534：访谈/方案模型失败仍消耗轮次并丢掉本轮回答。按单条施工规则先写失败回归（红）再最小修复（后绿）；前置 W-04 已完成；不开始 W-07 或其他审计项。
2. **依据条款**：
   - 铁律（2026-12-20）：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；范围外问题只登记 `docs/ISSUES.md`，不顺手修；没有用户明确命令不改文件/配置/服务/端口，不加独立进程/服务/端口，不换壳；涉及生产/线上先报范围等确认。
   - 2026-12-25 21:05 用户指令：本机 `/Users/kevin/知识中枢` 的 `sync-055` 是唯一开发主线；NAS 及 NAS 上 DSH 不再开发、不再改代码或配置，只作为生产部署环境。
   - 2026-12-25 用户要求：按 `docs/audit/2026-12-25-writing-system-audit.md` 的审计项逐条修复；`docs/修复任务清单-审计S511-S560.md` 第 51 行 W-06 / S-534：任务“访谈/方案模型失败才回滚本轮：不增有效轮次、不丢用户回答、允许同轮重试”；完成判据“失败后轮次不变且回答可重试；成功才提交；接近 max_rounds 与访谈回归通过”；前置 W-04 已完成。
   - 审计报告 S-534 位置：`docs/audit/2026-12-25-writing-system-audit.md:168`（`writing_prep.py:1651-1660` 调模型前 `answer_rounds += 1` 并持久化、`:1729` 失败无回滚；`_interview_turn` 的 `dialogue/brief` 在模型成功后才更新；`_plan_and_evidence` 失败只恢复 `status/ready`，`:1875-1891`）。
   - `kb-next/AGENTS.md` 开工硬闸门六项、范围外只登记、改一处不扩散；任务清单系统语义第 4 条“状态与历史”、第 6 条“不新增服务/端口/进程/框架/存储，不改 schema”。
3. **本步批准范围（只修 W-06 / S-534）**：
   - `kb-next/src/langbot/pkg/product/writing_prep.py`：`run_message`、`_interview_turn`、`_plan_and_evidence` 相关状态提交/失败回滚与重试路径；有效轮次（`answer_rounds`）仅在访谈/方案/证据整轮成功后提交；失败时回滚到失败前状态，保留本轮用户回答和同一轮可重试标记，轮次不变；保留现有 `interviewing/planning/awaiting_confirm` 状态名、数据结构与 API/SSE 事件，不新增表或服务；如新增 prep 状态字段必须前进兼容旧会话并有测试。
   - 新增 W-06 回归测试：`kb-next/tests/product/test_writing_prep_rollback.py`，以及必要的相关既有测试适配（仅当既有断言固化错误行为，不删断言/不掩盖缺陷）。
   - 本任务证据 `docs/evidence/audit-fix-S511-S560/W-06/`（`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`、`README.md`）。
4. **本步明确不做**：
   - 不改 W-04 已提交的并发/`run_id`/单写者语义，不改 W-05 已提交的损坏 `meta_json` 告警/原文保留/拒写保护语义。
   - 不开始 W-07 或任何其他审计项（含 W-38 / S-548 前端 loading 恢复）；计划外发现只报告，不顺手修。
   - 不新增表/schema/迁移/服务/端口/进程/存储/框架；不重建/清空/改写任何既有会话数据；不改正常访谈的轮数阈值与方案/证据成功语义。
   - 不改服务、NAS 生产、配置文件、版本号、打包或发布；不 `git commit/push`。
   - 不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`（待主代理复核后统一更新）。
5. **验收方法/命令**：
   - 先红：新增回归在修复前运行并保存 `test-red.txt`；覆盖 A) `_interview_turn` 模型异常时 `answer_rounds` 不增、状态可继续访谈、本轮回答持久化且重读/重启后仍在可重试、重试成功只增 1 轮且 brief/dialogue 含该回答；B) `_interview_turn` 成功但 `_plan_and_evidence`/方案/证据抛模型异常时不消耗有效轮次、本轮回答保留可重试、重试成功只提交一次、状态/错误/可继续性正确；C) 接近 `max_rounds`（如 `answer_rounds=max_rounds-1`）失败不触发强制收尾/`ready`，成功后才按原规则 `ready`/`awaiting_confirm`；D) 正常成功与达到 `min/max_rounds` 的既有访谈回归、既有 plan/evidence 草稿与 ready 逻辑保持。
   - 后绿：同一回归在修复后通过；并检验失败后重试不重复回答/不重复轮次/不丢状态（对话、brief、transcript 与 meta 一致）。
   - 定向：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing_prep.py tests/product/test_writing_prep_route.py tests/product/test_writing_prep_rollback.py tests/product/test_need_brief.py tests/product/test_writing_tasks.py tests/product/test_writing_meta_coordination.py tests/product/test_webchat.py -q`
   - 写作核心契约回归：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing.py tests/product/test_writing_quality.py tests/product/test_writing_review.py tests/product/test_writing_prompt_contract.py tests/product/test_writing_multi_skill.py tests/product/test_writing_readiness.py tests/product/test_writing_route.py -q`
   - Lint：`cd kb-next && .venv/bin/ruff check src/langbot/pkg/product/writing_prep.py tests/product/test_writing_prep_rollback.py`
   - 全量：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（W-05 后基线 1228+103，exit 0）。
6. **计划外/待确认事项**：无。开工前已核对：当前分支 `sync-055`，HEAD `2cba9672`，工作区干净（W-01～W-05 已提交）。
