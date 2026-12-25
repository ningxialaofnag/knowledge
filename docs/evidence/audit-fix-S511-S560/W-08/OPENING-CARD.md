# W-08 开工卡（S-512）

1. **当前步骤/门禁**：A 批第 8 条 W-08 / S-512：确认后在成稿前失败仍被标 `body_written=True`，旧版本正文退成确认卡。按单条施工规则先写失败回归（红）再最小修复（后绿）；前置 W-07 已完成（HEAD `c1cba97f` 仅登记 W-07 复核残余 S-564/S-565）；不开始 W-09 或其他审计项。
2. **依据条款与审计定位**：
   - 铁律（2026-12-20）：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；范围外问题只登记 `docs/ISSUES.md`，不顺手修；没有用户明确命令不改文件/配置/服务/端口，不加独立进程/服务/端口，不换壳；涉及生产/线上先报范围等确认。
   - 2026-12-25 21:05 用户指令：本机 `/Users/kevin/知识中枢` 的 `sync-055` 是唯一开发主线；NAS 及 NAS 上 DSH 不再开发、不再改代码或配置，只作为生产部署环境。
   - 2026-12-25 用户要求：按 `docs/audit/2026-12-25-writing-system-audit.md` 的审计项逐条修复；`docs/修复任务清单-审计S511-S560.md` 第 58 行 W-08 / S-512：任务“只有非空正文/交付物（或有效 case draft）才置 `body_written`；模型前失败回退；版本只取明确正文”；完成判据“成稿前异常后状态回 awaiting_confirm、`body_written=False`，不会再归档确认卡为旧正文；正常交付不变”。
   - 审计报告 S-512 位置：`docs/audit/2026-12-25-writing-system-audit.md:33`；`docs/ISSUES.md` S-512 行。证据要点：`writing_prep.py` 的 `finish` 以 `confirmed_at` 且 `status in ('completed','failed')` 即置 `body_written=True`；`has_written_body`（`writing_prep.py:1085-1091`）同口径；普通失败没有专门回退（只有 readiness 走 `reopen_after_readiness`）；`_body_for_version`（`writing_prep.py:2896-2922`）在无 `last_body`/case draft 时取最后一条 assistant 文本，会把确认卡方案当正文归档；`webchat.py` 确认后异常分支在 `:1657-1685`（`writing_not_ready`）与 `:1709-1720`（readiness / 普通 finish）。
   - `kb-next/AGENTS.md` 开工硬闸门六项、范围外只登记、改一处不扩散；任务清单系统语义第 5 条“失败必须真实：未成稿不标已写正文”、第 6 条“不新增服务/端口/框架/存储，不改 schema”。
3. **本步批准范围（拟改文件，只修 W-08 / S-512）**：
   - `kb-next/src/langbot/pkg/product/writing_prep.py`：`confirm`（扩展 `_confirm_retry` 快照以保留原版本正文/交付物/任务上下文）、新增回退辅助、`reopen_after_readiness`、`finish`（仅按非空 `last_body`/有效交付物/有效 case draft 置 `body_written`；成稿前普通失败回退 `awaiting_confirm`）、`has_written_body`、`_body_for_version`（移除 assistant 对话兜底，只认 `last_body` 与有效 case draft）。
   - `kb-next/src/langbot/pkg/product/webchat.py`：仅确认后的普通失败/`writing_not_ready` 分支，确保本次未启动/未产出时不用旧 `writing_pipeline` 冒充本轮正文，并在 prep 回退为 `awaiting_confirm` 时把本次 run 的 pipeline 同步回确认态（不改路由、事件格式与 API）。
   - 新增 W-08 回归测试 `kb-next/tests/product/test_writing_prep_body.py`；仅当既有断言固化错误行为时才适配既有测试，且不删断言、不掩盖缺陷，并在 README 写明理由。
   - 本任务证据 `docs/evidence/audit-fix-S511-S560/W-08/`（`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`、`README.md`）。
4. **本步明确不做**：
   - 不开始 W-09 或任何其他审计项；计划外发现只报告，不顺手修。
   - 不改 W-04 并发/`run_id`/单写者、W-05 损坏 meta 处理、W-06 访谈失败回滚、W-07 换包重建语义与既有接口/状态名/数据库 schema。
   - 不把真正已有正文的失败/版本历史弄丢，也不为了让 `body_written=False` 而清空已有 `last_body`、`base_draft`、`versions`、`outputs`。
   - 不改服务、NAS 生产、配置、版本号、打包或发布；不 `git commit/push`；不重启服务。
   - 不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`（待主代理复核后统一更新）。
5. **验收方法/命令**：
   - 先红：新增回归在修复前运行并保存 `test-red.txt`；覆盖 A) 确认后工作流在产出前抛普通异常（含 `writing_not_ready`）→ `status=awaiting_confirm`、`body_written=False`、`route_plan` 解冻、可再次确认重试，重试成功只交付一次；B) 失败后新请求/换包/归档不会把确认卡 assistant 文本存成版本正文，且旧版本真实正文与 `versions/version_no` 不丢、不退成确认卡；C) 真正完成且有非空正文/有效交付物/有效 case draft 时 `body_written=True` 且版本正文取明确正文（case draft 优先，不是交付摘要）；D) 纯空白正文不算；E) 旧会话（无 `_confirm_retry`/无 `body_written` 字段/仅有 `last_body` 或有效 outputs）兼容；F) `finish` 重复/异常路径不把真实正文和 `body_written=True` 倒退，非 write 任务失败保留上一版正文；G) `has_written_body`、`_body_for_version` 口径与 `finish` 一致，确认卡永不成为版本正文。
   - 后绿：同一回归在修复后全部通过。
   - 定向：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing_prep_body.py tests/product/test_writing_prep.py tests/product/test_writing_prep_route.py tests/product/test_writing_prep_rollback.py tests/product/test_writing_switch.py tests/product/test_writing_switch_contract.py tests/product/test_writing_tasks.py tests/product/test_writing_meta_coordination.py tests/product/test_writing_readiness.py tests/product/test_webchat.py tests/product/test_need_brief.py -q`
   - 写作核心契约回归：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing.py tests/product/test_writing_quality.py tests/product/test_writing_review.py tests/product/test_writing_prompt_contract.py tests/product/test_writing_multi_skill.py tests/product/test_writing_readiness.py tests/product/test_writing_route.py tests/product/test_writing_switch.py tests/product/test_writing_switch_contract.py -q`
   - Lint：`cd kb-next && .venv/bin/ruff check src/langbot/pkg/product/writing_prep.py src/langbot/pkg/product/webchat.py tests/product/test_writing_prep_body.py`
   - 全量：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（W-07 后基线 1249+103，exit 0）。
6. **计划外/待确认事项**：无其他待确认；开工前已核对当前分支 `sync-055`，HEAD `c1cba97f`，工作区干净，W-01～W-07 已提交且 W-08 证据目录不存在。如发现无法在本范围安全完成，立即停手报告。
