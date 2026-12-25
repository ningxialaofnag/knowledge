# W-11 / S-515 开工卡

> **铁律（最高优先级）**：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；范围外问题只报告/登记，不顺手修、不扩范围、不换架构；不改配置/服务/端口/版本/发布，不新增依赖或存储。
> **本步批准范围**：仅 W-11 / S-515；主线 `/Users/kevin/知识中枢`（`sync-055`，开工 HEAD `92748be3`）。不提交 git、不推送、不重启服务、不改 NAS/配置/版本/发布，不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`（由主代理复核后统一更新）。

## ① 当前步骤 / 门禁

- 步骤：W-11 / S-515（高），前置 W-07 已完成。
- 门禁：先红后绿；定向测试 + 写作核心契约回归 + ruff 变更文件 + `UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（W-10 后基线 1297+103，exit 0）。不真实调用模型、不装依赖。

## ② 依据条款与审计定位

- `docs/修复任务清单-审计S511-S560.md` W-11 行：`need_brief.constraints` 合入/渲染到 brief、方案/证据/写手提示及确认卡，并迁移旧状态；前置 W-07；完成判据「字数额度/口径/禁止项/时限在确认卡和后续实际 payload 都可见；去重；旧会话缺约束有明确处理」。
- `docs/audit/2026-12-25-writing-system-audit.md` S-515 段：`writing_prep.py:2050-2057` 只同步 genre/audience/format；`_plan_and_evidence` 的 `plan_context`/`evidence_context` 只有 brief/profile/user_materials；`writing.py:1116-1131` `_brief` 只渲染 brief/plan/evidence。
- `docs/ISSUES.md` S-515 行：A1 输出的 `need_brief.constraints` 未进入 brief/方案/证据/写手提示。
- `kb-next/AGENTS.md` 开工硬闸门与根 `AGENTS.md` §0；`docs/修复任务清单-审计S511-S560.md` §0 不可改乱的系统语义（A1–A8 门禁、状态历史前进兼容、不新增存储/框架）。
- 不得回退：W-07 换包重建、W-08 正文/版本、W-09 租约/取消、W-10 请求幂等语义。

## ③ 批准范围（拟改文件）

- 源码：`kb-next/src/langbot/pkg/product/writing.py`（约束归一/合并/写手 brief 渲染与 prepared payload）、`kb-next/src/langbot/pkg/product/writing_prep.py`（A1 同步、A2/A3 context、确认卡、读取/确认/重建/运行旧状态前进兼容）。
- 测试：新增 `kb-next/tests/product/test_writing_constraints_contract.py`（先红后绿）。
- 证据：`docs/evidence/audit-fix-S511-S560/W-11/`（OPENING-CARD、test-red、targeted-green、writing-regression、ruff、full-check、README，必要时常量/静态检查记录）。
- 预计不改前端模板：确认卡正文由 `plan_text` 生成并已在现有聊天/历史消息中展示，`prep.view` 暴露 `need_brief`/`constraints`；若实现中确认必须改模板，先停并说明，不擅自扩围。

## ④ 明确不做

- 不修其他审计项（W-12 及以后 / S-515 之外）。
- 不新增服务、端口、表、迁移脚本、框架、依赖；不批量清库/重写历史会话；不改生产/NAS。
- 不改 A1–A8 角色、节点、顺序、门禁、正文/版本/路由行为。
- 不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`；不提交 git、不推送、不重启、不打包、不发布。

## ⑤ 验收命令

环境：`kb-next/.venv`，统一 `UV_NO_SYNC=1`。

1. 修复前红：`.venv/bin/python -m pytest tests/product/test_writing_constraints_contract.py -q`（保存 `test-red.txt`，须明确失败）。
2. 定向绿：新回归 + `test_need_brief.py`、`test_writing_prep.py`、`test_writing_prep_body.py`、`test_writing_prep_rollback.py`、`test_writing_prep_route.py`、`test_writing_request_idempotency.py`、`test_writing_lease.py`、`test_writing_route*.py`、`test_writing_switch*.py`、`test_writing_pipeline.py`、`test_webchat.py` 等（保存 `targeted-green.txt`）。
3. 写作核心契约回归：`writing`、`quality`、`review`、`prompt_contract`、`route*`、`skill_injection`、`core_writing_packages`、`writing_tools`（保存 `writing-regression.txt`）。
4. `ruff check` 变更文件（保存 `ruff.txt`）。
5. `cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（保存 `full-check.txt`，基线 1297+103，exit 0）。

## ⑥ 计划外 / 待确认事项

- 无（仅 W-11 / S-515）。实现中若发现计划外问题只报告，不顺手修。
