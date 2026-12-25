# W-38 / S-548 证据说明：方案失败后补发回滚后的 prep 视图，前端退出 preparing

范围：仅 **W-38 / S-548**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`be48f6fa`（W-37 / S-547，`sync-055`），工作区干净。
- 根因：W-06 已在方案/证据模型异常时把 prep 回滚落库为 `interviewing` 并 raise，但 `webchat.stream_events` 在 prep 的 `ProductWritingPrepError`/通用异常分支只发 `error/pipeline/run_end`，不重发最新 `writing_prep`；前端只在 `writing_prep/session/route_plan` 更新 PREP，`error/run_end` 不重取，仍显示 planning、隐藏重试入口。

## 修法

- `webchat.ProductWebChatService` 新增 `async _fresh_prep_view(workspace_uuid, conversation_uuid)`：仅当 prep 存在时读取当前会话最新 prep state 并返回 `view(...)`；回读失败不阻断原错误事件。
- `stream_events` 的 prep `ProductWritingPrepError` 与通用 `Exception` 分支：
  - 先 `_update_pipeline(... apply_run_end failed)`；随后回读 `_fresh_prep_view`，非空则 `yield _event('writing_prep', prep=fresh_prep)`；再发原 `error`、`pipeline`、`run_end`。
  - 失败回滚后 fresh prep 为 `interviewing`、`plan_ready=False`、轮次未消耗；前端收到 `writing_prep` 后 `setPrep` 更新 PREP，planning 隐藏按钮消失，重试输入恢复；随后 `error` 消息可见，run_end/ finally 正常复位。
  - 回读本身异常只记录 warning，不影响原错误与流收尾。
- 未改 W-06 prep 回滚、前端事件处理/`renderPrepBar`、SSE 协议字段、confirm 分支、W-37 断流 guard；成功 prep/result 路径不变。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新增 stream_events 集成用例 → **1 failed, 9 deselected**，exit 1；旧流发 error/run_end 但不发失败后 interviewing 的 writing_prep。
- `targeted-green.txt`：`tests/product/test_writing_prep_rollback.py -k 'stream_events_emits_rolled_back or plan_failure_after_interview'` → **3 passed**，exit 0（新用例 + 原 plan/evidence failure 两参数回归）。
- `ruff.txt`：`ruff check src/langbot/pkg/product/webchat.py tests/product/test_writing_prep_rollback.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1388 passed + 168 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1387+168，本项新增 1 个用例即 1388+168）。

## 行为边界

- 方案/证据/访谈准备阶段模型异常：流会在消费端看到失败回滚后的 `writing_prep` 视图（status=interviewing、plan_ready=false、round 保持失败前），再看到 error/run_end；前端退出“正在准备方案”，重试发送恢复，错误仍展示。
- 成功路径（result 的 writing_prep 事件）不变；W-06 轮次/回答回滚、pending_turn 可重试不变；回读 prep 失败不覆盖原错误；未改 confirm 分支、W-37 新对话/断流 epoch。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/webchat.py`、`kb-next/tests/product/test_writing_prep_rollback.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
