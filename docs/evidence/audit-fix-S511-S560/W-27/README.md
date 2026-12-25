# W-27 / S-535（并关闭 S-563 残余）证据说明：skills=None 保留手工选择，[] 才清空，失败保留旧路由

范围：仅 **W-27 / S-535**，并按 ISSUES S-563 的 W-27 评估要求一并修复该 W-06 残余。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型（全部 route/agent 替身）。

- 开工 HEAD：`6e6ae6f1`（W-26 / S-532，`sync-055`），工作区干净。
- 根因：`writing_prep.run_message` 把省略 `skills`（None）与空列表同样转成 `requested=[]`；active 分支把空 requested 写入 rollback/work 并清老 skill/route；`_new_state(skill=...)`/`work['skill']=str(skill or '')` 使新 API 的 skills 包在访谈期未同步，旧 API 的 `skill` 与新 `skills` 路径不统一。失败 rollback 沿用了“成功时清旧路由”的状态，导致模型失败后原手工选择/route 丢失（S-563）。

## 修法

- 在读取并 `_reconcile_locked` 得到 state 后解析本次选择：
  - `skills is not None`（含显式 `[]`）：`requested=list(provided_skills)`；`selected_skill` 优先本次旧 `skill`（若在列表内）否则第一项（空列表为 ''）。
  - `skills is None` 且旧 `skill` 非空：`requested=[skill]`，`selected_skill=skill`（旧 API 兼容）。
  - 两者均省略：`requested=self.requested_ids(state)`、`selected_skill=state.skill`，保持会话原手工选择。
- active 分支把失败 `rollback` 与本轮 `work` 分离：
  - `rollback` 只调整 status/ready/answer_rounds/pending_turn，原样保留旧 `route_plan/skills/requested_skills/route_version/skill`；模型或方案失败落盘 rollback，旧路由/手工多选可恢复/可重试（关闭 S-563）。
  - `work` 才清 `route_plan/skills/route_version`，写入本轮 `requested_skills` 与 `selected_skill`，A1 成功后按本轮选择重新路由并提交；`[]` 则 requested 空、selected_skill 空、route explicit=None 回自动。
  - 删除 `work['skill']=str(skill or '')` 的无条件清空；新会话 `_new_state` 使用 selected_skill，保证新 skills/旧单值两条入口访谈话术一致。
- webchat 现有透传（`skills=None` 保持、`[]` 原样、旧 `skill` 原样）与三次路径测试保持；未改 router/技能目录/校验/确认卡。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行 `tests/product/test_writing_prep_route.py`（含 3 个新用例）→ **2 failed, 9 passed**，exit 1；省略 `skills` 后 requested 被清空、模型失败后旧 route/skills/requested/skill 被清空两项先红；旧 skill 单值用例旧代码已通过（作为回归保留）。
- `targeted-green.txt`：`tests/product/test_writing_prep_route.py` → **11 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **333 passed, 14 warnings**，exit 0。
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing_prep.py tests/product/test_writing_prep_route.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1372 passed + 162 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1369+162，本项新增 3 个用例即 1372+162）。

## 行为边界

- `skills=None` 保持旧手工多选/旧 skill；`skills=[]` 才清空回自动；旧 `skill='x'` 等价单个手选 `['x']`；新 `skills=[...]` 与 `skill` 同时出现时按已有优先级（skill 在列表内保留，否则取第一项）。
- 成功才提交本轮新选择/新 route；访谈或方案/证据异常时保持失败前 route/skills/requested/skill 和失败前轮次，pending_turn 答案可重试。正常新会话/首次写作仍从空手工选择开始。
- 未改 webchat、技能路由/目录校验、冻结/确认卡、switch 写后换包、W-21/24/25/26 等其他项；内置页面仍由前端每次显式带 `skills`，其空数组行为保持。
- 计划外发现：无；S-563 已按本步要求评估并关闭。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/writing_prep.py`、`kb-next/tests/product/test_writing_prep_route.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
