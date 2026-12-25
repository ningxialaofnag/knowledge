# W-28 / S-537 证据说明：换包同步重置 pipeline，历史不再把旧件当当前下载

范围：仅 **W-28 / S-537**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`35d60013`（W-27 / S-535，`sync-055`），工作区干净。
- 根因：`decide_switch`（rewrite/keep）只清 `state.case_id/outputs` 并 `_persist` 更新 `writing_prep`；`meta.writing_pipeline` 仍是 `completed/case-old/旧 outputs`。`webchat.history` 优先读 pipeline.outputs，且 pipeline.outputs 为空时还会用 `_legacy_outputs`（文件服务 active 输出）兜底，刷新后旧下载入口继续显示为当前。

## 修法

- `writing_prep.decide_switch`：
  - 归档旧版本后，把写 `next_state` 与重置 pipeline 放进**同一次** `conversations.update_meta` updater（per-conversation 原子读改写，保留其他 meta 键）。
  - 若 meta 已有 `writing_pipeline` 字典：`begin_prep(normalize_pipeline(raw), fresh=False)` 清 outputs/case_id/写角色进度并置 prepping，再 `apply_prep_result(pipeline, view(next_state))`，使 pipeline 与 prep 一致为 `awaiting_confirm`、任务类型用新 state、角色按任务正确 pending/skipped/completed。
  - 旧 case_id/outputs 不再出现在 `state` 或 pipeline 当前态；旧 outputs 仍完整保留在 `next_state.versions[旧版本].outputs` 归档供历史/回退，不丢真实历史。
- `webchat.history`：
  - 只有 pipeline 处于终态/空闲（`completed/failed/ended/idle`）且当前 outputs 为空时，才允许用 `_legacy_outputs` 作为旧会话文件兜底。
  - 换包后 `awaiting_confirm`、`prepping/writing` 等当前态不再触发旧文件兜底，避免旧 active 输出被重新塞回 `history.outputs`。
  - 正常单版本 pipeline 已带 outputs 的路径不变；旧会话 completed/failed 的 legacy 兜底保留。
- 未改版本归档字段、换包 route/确认逻辑、文件服务清理策略；只读历史不重写旧版本数据。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行 `test_writing_switch.py` + `test_webchat.py` 的两个新用例 → **2 failed**，exit 1；换包后 pipeline 仍 completed/旧输出、history 仍用旧文件兜底两项先红。
- `targeted-green.txt`：上述两个用例 → **2 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **334 passed, 14 warnings**，exit 0。
- `ruff.txt`：变更的 2 个源文件 + 2 个测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1374 passed + 162 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1372+162，本项新增 2 个用例即 1374+162）。

## 行为边界

- 换包后当前 `prep.outputs/case_id` 与 `pipeline.outputs/case_id` 均为空，pipeline `status=awaiting_confirm`、非当前写入角色为 pending/skipped；旧稿产物只存在于 `versions` 归档。
- history 的 legacy 兜底只对旧会话终态/空闲 pipeline 生效；正常完成且 outputs 已写入的版本资产不丢（既有 pipeline/history 测试通过）。
- 未改换包路由/确认卡/归档结构、未删除旧文件、未新增字段 schema；未改 W-27 skills、W-26 JSON、其他审计项。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/writing_prep.py`、`kb-next/src/langbot/pkg/product/webchat.py`、`kb-next/tests/product/test_writing_switch.py`、`kb-next/tests/product/test_webchat.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
