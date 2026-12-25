# W-09 / S-513 开工卡

## 铁律与当前批准范围

- 只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；范围外只登记，不顺手修、不换架构。
- 本步批准范围：仅 **W-09 / S-513**（写入状态租约/恢复、finish 幂等可重试、显式取消/放弃）。
- 不提交 git、不推送、不重启服务；不改 NAS、配置、版本、发布；不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`（由主代理复核后统一更新）。

## ① 当前步骤/门禁

- 计划：`W-09`（S-513，高），前置 `W-04` 已完成。
- 开工 HEAD：`a6df8fee`（W-08/S-512），分支 `sync-055`，工作区干净。
- 本步只做这一条；先红后绿，跑定向/写作回归/ruff/全量门禁。

## ② 依据条款与审计定位

- `docs/修复任务清单-审计S511-S560.md` W-09 行：写入状态带 run_id/started_at 租约；启动/下一次请求对账恢复；finish 幂等且可重试；有取消/放弃路径。完成判据：模拟崩溃/重启/超时后可恢复，不能永久 writing 锁死；正常完成只落一次；并发不重复写。
- `docs/audit/2026-12-25-writing-system-audit.md` S-513：`writing_prep.py` confirm 先落 `status='writing'`，`run_message`/`adjust_route`/`request_switch` 与 webchat 非 chat 路由拒绝；唯一回写是 webchat finally 且异常只记日志；无超时/租约/启动清扫/取消入口。
- `docs/ISSUES.md` S-513 行：确认先落 writing；只有 SSE finally 回写；无租约、超时、reaper、启动对账。
- 保护既有语义：W-04 的会话 meta 单写者/update_meta 与 pipeline run_id 隔离；W-08 的成稿前失败回确认卡、`body_written` 只认明确正文、版本只取明确正文；技能包确认后冻结语义。

## ③ 批准范围（拟改文件）

- `kb-next/src/langbot/pkg/product/writing_prep.py`：confirm 写入 `status='writing'` 时持久化本次 `run_id/started_at/lease_seconds/lease_until`（租约=既有 `run_timeout_seconds()` + 清理缓冲）；租约过期对账恢复（state 回确认卡并保留旧正文/旧版本/解冻路线，pipeline 同步回确认态并轮换 run_id）；`finish` 按当前 run 幂等且可重试，迟到/重复/旧 run 不推进不降级；显式 `cancel` 取消/放弃；`view` 暴露租约与取消提示；run_message/adjust_route/request_switch/confirm 进入前对账。
- `kb-next/src/langbot/pkg/product/webchat.py`：启动 `initialize` 调用过期写作对账；`stream_events`/`history` 读取前按会话对账；confirm 流程把本次 run_id 贯通到 `_stream_writing`/pipeline/finish；旧 run 结果不写回当前会话；新增 `POST /api/chat/prep/cancel`（复用现有 prep 路由风格）与运行中任务取消注册表。
- `kb-next/src/langbot/templates_user/writing.html`：writing 状态显示“取消写作”按钮与提示，取消后刷新确认卡/提示；不新增页面/框架。
- `kb-next/tests/product/test_writing_lease.py`：新增 W-09 回归（失败回归先写、修复前保存红）。
- `docs/evidence/audit-fix-S511-S560/W-09/*`：`test-red.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`、`README.md`（及必要的补修红绿证据）。
- 若测试需要，可最小调整现有测试夹具（只增兼容断言/不改弱既有断言）。

## ④ 明确不做

- 不做 W-10 请求幂等键/去重，不做 W-37 新对话隔离，不做其他审计项。
- 不改 `run_timeout_seconds` 的产品设置默认值/配置；不新增服务、端口、表、框架、依赖。
- 不改变正常写作的 A1–A8 流程、门禁、质量判定与交付物语义。
- 不重写状态机，不删除或弱化既有断言/保护；不清理历史数据。
- 不真实调用模型；不提交、不重启、不滚动发布、不改 NAS/配置/版本。

## ⑤ 验收命令

- 先红：`cd /Users/kevin/知识中枢/kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing_lease.py -q`（修复前保存 `test-red.txt`）
- 定向绿：新回归 + `test_writing_prep*.py`、`test_writing_switch*.py`、`test_writing_meta_coordination.py`、`test_webchat.py`、`test_need_brief.py`、`test_writing_tasks.py`、`test_writing_readiness.py`
- 写作核心契约回归：`tests/product/test_writing.py`、`test_writing_quality.py`、`test_writing_review.py`、`test_writing_prompt_contract.py`、`test_writing_multi_skill.py`、`test_writing_route*.py`、`test_writing_skill_injection.py` 等核心写作测试
- `ruff check` 变更 Python 文件；若改前端跑既有 UI/静态检查
- `cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（W-08 基线 1259+103，exit 0）

## ⑥ 计划外/待确认

- 计划外新发现只报告，不改；如无法在本范围内安全完成则停下说明。
- 已知既有但不在本步范围：W-10 请求幂等、W-37 旧流跨会话隔离、S-510 自动重启本身。
