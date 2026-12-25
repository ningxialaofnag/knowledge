# W-51 / S-565 证据说明：首轮显式技能与文本关键词冲突时档案自动对齐

范围：仅 W-51 / S-565；未改其它审计项、NAS/配置/版本/发布，未启动服务、未真实调模型。开工 HEAD `6d4899a7`（`sync-055`，工作区干净，版本 2.0.0）。用户 2026-12-26 指示按既定计划继续，本条按预置施工卡的推荐口径（显式技能优先于文本关键词）实施。

## 1. 先红后绿结果

- `test-red.txt`：仅把修复前 `writing_prep.py` 暂存（`git stash push -- ...`），新测试运行 **1 failed, 14 passed**（exit 1）。
  - 失败断言：`state['profile_id'] == 'default'` 实际为 `'notice'`；首轮显式 `lunwen` 论文技能 + 文本含“通知”时，档案仍是旧公文通知，确认会被 `confirm` 的 route/profile 同源校验拒绝。
- `targeted-green.txt`：修复后定向运行 `test_writing_prep_route.py`、`test_writing_switch_contract.py`、`test_writing_switch.py`、`test_writing_prep.py` → **52 passed, 10 warnings**（exit 0）。
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing_prep.py tests/product/test_writing_prep_route.py` → **All checks passed!**（exit 0）。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1407 passed + 173 passed，exit 0**（W-50 后基线 1403+173，新增本条 4 个用例）。

## 2. 改动文件

- `kb-next/src/langbot/pkg/product/writing_prep.py`
  - `run_message` 首轮 `route_plan = await self._build_route_plan(state)` 之后，在 `if route_plan is not None:` 块内、`_store_route_plan` 与 `state['skill']` 同步之后新增 `state = self._apply_route_profile(state, route_plan)`。
  - 复用换包重建（W-07）同一函数：`polish` 不换；同家族保留当前具体档案；跨家族按新路线家族确定性选择（论文等无专用档案落 `default`），同步 `profile/profile_id/profile_name/need_brief.genre/brief.doc_type`。
  - `route_plan is None`（路由失败）时保持原文本启发式档案，旧流程不变；不改路由算法、档案内容、确认卡结构、状态字段。
- `kb-next/tests/product/test_writing_prep_route.py` 追加 4 个回归：
  1. 首轮显式论文技能 + 文本“通知”：两轮访谈后 `profile_id=default`、`need_brief.genre.id=lunwen`、`brief.doc_type=论文`、`confirm` 成功；
  2. 显式公文技能 + “通知”：保持 `notice` 不变；
  3. 无显式技能 + “通知”：保持 `notice` 不变（文本启发式口径不变）；
  4. `_apply_route_profile` 对 `polish` 档案原样返回。

## 3. 边界与副作用

- 只影响首轮显式（手动）技能与文本关键词冲突的输入：档案对齐后确认卡展示与运行同源，不再先展示旧公文档案、到确认时被拒。
- 同家族（如显式“报告”技能 + 文本“通知”）沿用换包既有口径：同家族保留当前具体子文种，不在本条扩范围。
- 未改 API、状态字段、数据结构、数据库、版本、配置、服务；未推送、未打包、未动 NAS。
