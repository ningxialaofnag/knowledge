# W-05 开工卡（S-536）

1. **当前步骤/门禁**：A 批第 5 条 W-05 / S-536：`meta_json` 损坏或为合法 JSON 非对象时，读取静默当 `None`/`{}`，下一次 prep/pipeline 写入清掉整份旧状态。按单条施工规则先写失败回归（红）再最小修复（后绿）；尚未过关，不开始 W-06 或其他审计项。
2. **依据条款**：
   - 铁律（2026-12-20）：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；范围外问题只登记 `docs/ISSUES.md`，不顺手修；没有用户明确命令不改文件/配置/服务/端口，不加独立进程/服务/端口，不换壳；涉及生产/线上先报范围等确认。
   - 2026-12-25 21:05 用户指令：本机 `/Users/kevin/知识中枢` 的 `sync-055` 是唯一开发主线；NAS 及 NAS 上 DSH 不再开发、不再改代码或配置，只作为生产部署环境。
   - 2026-12-25 用户要求：按 `docs/audit/2026-12-25-writing-system-audit.md` 的审计项逐条修复；`docs/修复任务清单-审计S511-S560.md` 的 W-05 / S-536：任务“损坏/非对象 `meta_json` 不再静默清空；显式告警/隔离原值，拒绝覆盖”；完成判据“写入损坏 JSON 后读取有告警、原文可恢复，后续状态写入不抹掉旧数据；合法旧数据迁移不坏”；前置 W-04 已完成。
   - 审计报告 S-536 位置：`docs/audit/2026-12-25-writing-system-audit.md:178`（`conversations.py:67-73`、`writing_prep.py:1331-1334`、`webchat.py:390-395`）。
   - `kb-next/AGENTS.md` 开工硬闸门六项、范围外只登记、改一处不扩散；任务清单系统语义第 4 条“状态与历史”、第 6 条“不新增服务/端口/进程/框架/存储，不改 schema”。
3. **本步批准范围（只修 W-05 / S-536）**：
   - `kb-next/src/langbot/pkg/product/conversations.py`：集中 `meta_json` 解析/诊断；读取失败输出显式 warning（同一损坏状态不重复刷屏），序列化结果提供稳定的 `meta_status`/`meta_damaged` 标识；在统一 store 写边界（`update_meta`、`update(meta=...)`、`ensure` 创建校验）拒绝覆盖损坏原值并保留数据库原文；提供只读原文恢复入口 `get_meta_raw`；不改变 W-04 单写者锁与 run_id 语义。
   - 相关消费方（`webchat.py` / `writing_prep.py`）如需要只做最小适配，确保非 dict `meta` 不写回；生产 meta 写入仍统一走 `ProductConversationStore.update_meta`。
   - 新增 W-05 回归测试（真实 `ProductConversationStore` + SQLite），覆盖损坏 JSON、合法非对象（list/string/number/true/null）、读取告警去重与原文可恢复、所有状态写入被拒且原文仍在、仅改标题/模型仍可工作、合法 dict 旧数据及 NULL/空串会话不受影响。
   - 本任务证据 `docs/evidence/audit-fix-S511-S560/W-05/`（`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`ruff.txt`、`full-check.txt`、`README.md` 等）。
4. **本步明确不做**：
   - 不改 W-01～W-04 已提交行为（尤其 W-04 的 per-conversation 锁、`update_meta` 单写者、pipeline `run_id` 拒绝旧 run 的语义）。
   - 不开始 W-06（访谈失败回滚）或任何其他审计项；计划外发现只报告，不顺手修。
   - 不新增表/schema/迁移/服务/端口/进程/存储/框架；不重建/清空/改写任何既有会话数据；不做自动“修复/重建” meta（损坏时只告警、保留原文、拒绝写入）。
   - 不改服务、NAS 生产、配置文件、版本号、打包或发布；不 `git commit/push`。
   - 不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`（待主代理复核后统一更新）。
5. **验收方法/命令**：
   - 先红：新增回归在修复前运行并保存 `test-red.txt`；损坏 JSON 与 list/string（另覆盖 number/true/null）通过 `get`/`list`/`ensure` 读取有 warning + `meta_status`/`meta_damaged` + `get_meta_raw` 取回原文；修复前旧逻辑无告警/无状态且写入会清空原文，测试失败。
   - 后绿：同一回归在修复后通过；随后 `prep._persist`、`webchat._persist_pipeline`、`webchat._update_pipeline`、`store.update_meta`、`store.update(meta=...)` 对损坏原值均抛 `ProductConversationMetaDamagedError`（`code='conversation_meta_damaged'`），DB `meta_json` 字节/字符串不变；`update(title=...)`、`update(model_uuid=...)`、`touch` 仍成功且不动原文。
   - 定向：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_conversation_meta_damage.py tests/product/test_product_conversations.py tests/product/test_writing_meta_coordination.py tests/product/test_writing_pipeline.py tests/product/test_webchat.py tests/product/test_writing_prep.py tests/product/test_step14_legacy.py -q`
   - 写作核心契约回归：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing.py tests/product/test_writing_quality.py tests/product/test_writing_review.py tests/product/test_writing_prompt_contract.py tests/product/test_writing_multi_skill.py tests/product/test_writing_readiness.py tests/product/test_writing_route.py -q`
   - Lint：`cd kb-next && .venv/bin/ruff check src/langbot/pkg/product/conversations.py tests/product/test_conversation_meta_damage.py`
   - 全量：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（W-04 后基线 1209+103，exit 0）。
6. **计划外/待确认事项**：无。开工前已核对：当前分支 `sync-055`，HEAD `d494cf49`，工作区干净（W-01～W-04 已提交）。
