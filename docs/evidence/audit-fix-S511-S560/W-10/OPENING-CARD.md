# W-10 / S-514 开工卡

## 铁律与当前批准范围

- 只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；范围外只登记，不顺手修、不换架构。
- 本步批准范围：仅 **W-10 / S-514**（请求幂等键、锁内查已处理消息/状态版本、重复提交返回原结果、不重复推进访谈）。
- 不提交 git、不推送、不重启服务；不改 NAS、配置、版本、发布；不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`（由主代理复核后统一更新）。

## ① 当前步骤/门禁

- 计划：`W-10`（S-514，高），前置 `W-08`、`W-09` 已完成。
- 开工 HEAD：`9930198c`（W-09/S-513），分支 `sync-055`，工作区干净。
- 本步只做这一条；先红后绿，跑定向/写作回归/ruff/静态检查/全量门禁。

## ② 依据条款与审计定位

- `docs/修复任务清单-审计S511-S560.md` W-10 行：请求加幂等键并在锁内查已处理消息/状态版本，重复提交返回原结果，不重复推进访谈；完成判据：双击、并发、网络重试探针只调用 A1 一次、transcript 不翻倍、不把确认卡打回 interviewing；旧客户端兼容。
- `docs/audit/2026-12-25-writing-system-audit.md` S-514：`webchat.py` stream 入口先读状态再开 SSE；`writing_prep.py` 用 `asyncio.Lock` 串行但不识别重复消息；无 `client_msg_id`/请求去重/版本 CAS。第二个请求拿到锁后把第一个已完成轮次当作“新一轮回答”。复现：初始 `answer_rounds=0`，并发两次相同 `run_message(... skills=[...])` → A1 调 2 次、`answer_rounds=2`、transcript 4 条、状态退回 interviewing；若第一个已 `awaiting_confirm`，第二个会清 `route_plan/skills` 并重新提问。
- `docs/ISSUES.md` S-514 行：同请求并发/重试会跑两轮访谈、写两份 transcript，甚至把确认卡打回 interviewing；无幂等键/请求去重，仅 `asyncio.Lock` 串行；方向：客户端 request_id + 锁内查已处理/状态版本；重复请求返回原结果。
- 保护既有语义：W-04 的会话 meta 单写者/update_meta 与 pipeline run_id 隔离；W-06 的失败回滚本轮并保留 `pending_turn` 回答/附件供同轮重试；W-08 的成稿前失败回确认卡、`body_written` 只认明确正文、版本只取明确正文；W-09 的 writing 租约/旧 run 隔离/取消语义；技能包确认后冻结语义。

## ③ 批准范围（拟改文件）

- `kb-next/src/langbot/pkg/product/writing_prep.py`：新增 `client_msg_id`（可选、会话内作用域）规范化与请求指纹（文本/技能/附件）；在 `run_message` 会话锁内先查 `processed_messages`，命中则校验指纹后重放原结果，指纹不一致明确拒绝；未命中且执行成功时把本轮结果（文本/状态/route_plan）与指纹随最终状态一次落库（有界保留、不批量迁移旧会话）；失败/异常不写入成功记录，保留 W-06 `pending_turn` 以便同键重试；维护进程内同会话同键执行中登记，供并发重复请求等待后重放。
- `kb-next/src/langbot/pkg/product/webchat.py`：`/api/chat/stream` 接受可选 `client_msg_id`（缺省/空串保持旧行为）；`stream_events` 在进入 pipeline/访谈前检查同键已处理记录并重放（不改 state/route_plan/skills/transcript，不重新 begin_prep/覆盖 pipeline run_id），执行中重复请求等待首个结果后重放失败/成功；API 冲突返回明确 409。
- `kb-next/src/langbot/templates_user/writing.html`：发送写作消息时生成并随 payload 携带 `client_msg_id`（同一会话/当前状态/同文本/同技能附件得到稳定同键，供两标签页同键去重；无需新依赖/页面）；不改旧页面发送流程。
- `kb-next/tests/product/test_writing_request_idempotency.py`：新增 W-10 回归（失败回归先写、修复前保存红）。
- `docs/evidence/audit-fix-S511-S560/W-10/*`：`test-red.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`ui-static.txt`、`full-check.txt`、`README.md`（及必要的补修红绿证据）。
- 若测试需要，可最小调整现有测试夹具（只增兼容断言/不改弱既有断言）。

## ④ 明确不做

- 不做其他审计项（W-11 及以后），不做 W-37 新对话隔离/旧流跨会话隔离，不做 S-533/S-510 等。
- 不新增服务、端口、表、框架、依赖；不改 `run_timeout_seconds` 默认值/配置；不真实调用模型。
- 不改变正常写作的 A1–A8 流程、门禁、质量判定与交付物语义；不重写状态机。
- 不删除或弱化既有断言/保护；不清理/批量迁移历史会话状态。
- 旧客户端不传 `client_msg_id` 保持原有行为；不因为幂等键把失败永久缓存成成功或丢 `pending_turn`。
- 不提交 git、不重启服务、不滚动发布、不改 NAS/配置/版本/发布、不改三份状态文档。

## ⑤ 验收命令

- 先红：`cd /Users/kevin/知识中枢/kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing_request_idempotency.py -q`（修复前保存 `test-red.txt`）
- 定向绿：新回归 + `test_writing_prep*.py`、`test_writing_route*.py`、`test_writing_lease.py`、`test_writing_meta_coordination.py`、`test_webchat.py`、`test_need_brief.py`、`test_writing_tasks.py`、`test_writing_readiness.py`、`test_writing_multi_skill.py`
- 写作核心契约回归：`tests/product/test_writing.py`、`test_writing_quality.py`、`test_writing_review.py`、`test_writing_prompt_contract.py`、`test_writing_route*.py`、`test_writing_skill_injection.py` 等核心写作测试
- `ruff check` 变更 Python 文件；改前端跑写作页静态检查（标记 + 内联脚本 `node --check`；本地无可用服务时不重启/不另起，记录未跑动态 UI 巡检）
- `cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（W-09 基线 1279+103，exit 0）

## ⑥ 计划外/待确认

- 计划外新发现只报告，不改；如无法在本范围内安全完成则停下说明。
- 已知既有但不在本步范围：W-11 `need_brief.constraints`、W-37 旧流/跨会话隔离、S-510 自动重启本身。
