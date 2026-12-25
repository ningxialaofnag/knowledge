# W-37 / S-547 证据说明：新对话清附件并切断旧流回写

范围：仅 **W-37 / S-547**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`b51170b8`（W-36 / S-546，`sync-055`），工作区干净。
- 根因：`writing.html` 全局 `attachments` 在新对话回调不清；`curBubble/window._tools/_raw/_roles` 未重置；生成中 `send/confirm` 无 AbortController，`newBtn` 点击后旧 SSE 仍进入全局 `handleEvent`，可把 `SID` 改回旧会话并写新 DOM；旧 finally 也可改新页 `busy/按钮`。 

## 修法

- 新增 `streamEpoch`（每轮新对话递增）与 `activeStreamController`。
- `send()` / `confirmPrep()`：
  - 发起时记录 `epoch=streamEpoch`，创建 `AbortController` 存 `activeStreamController`，`fetch('/api/chat/stream', signal)`；`modelTask/ensureSession/matAdopt` 后、发请求前校验 epoch（旧尝试不再发）。
  - 所有 SSE `handleEvent(ev, epoch)`；旧 epoch 的事件（含 `session/text/role_progress/pipeline/file/error/run_end` 等）直接忽略，不能改新 SID/DOM/PREP。
  - `handleStreamFailure(e, ..., epoch)`、`recoverStream(..., epoch)` 全程校验 epoch，旧尝试的恢复轮询/错误提示/重载不会污染新页；`handleEvent` 缺省 epoch 仅兼容内部旧调用。
  - `finally` 仅当前 epoch 才清 `activeStreamController`、`busy`、按钮、`renderPrepBar`、`loadSessions`；旧流 abort/异常不覆盖新页状态。
- `newBtn.onclick`（新对话）：先 `streamEpoch += 1`，abort 旧 `activeStreamController` 并置空；清 `streamStarted/Ended/Errored`、`busy=false`、按钮可用；`attachments=[]; renderAttachments()`；清 `curBubble/window._tools/_roles/_raw`（以及原有消息/PREP/skills/model 重置）。
- 未改 SSE/后端协议、生成任务、W-35 的 label 匹配语义（仅调用参数追加 epoch）；正常流式事件在当前 epoch 继续按原逻辑处理。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行 `tests/product/test_writing_new_chat_reset.py` → **1 failed**，exit 1；旧模板无 epoch/abort/附件清理。
- `targeted-green.txt`：`tests/product/test_writing_new_chat_reset.py tests/product/test_writing_stream_recovery.py` → **2 passed**，exit 0。
- `node-check.txt`：抽取模板 inline JS 执行 `node --check` → **NODE_CHECK_RC=0**（脚本语法通过）。
- `ruff.txt`：两个静态测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1387 passed + 168 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1386+168，本项新增 1 个用例即 1387+168）。

## 行为边界

- 生成中点击新对话：旧请求立即 abort，旧流事件/失败恢复因 epoch 不匹配全部忽略，不能把 SID 改回旧会话或写新页；新页无残留附件（`attachments=[]/renderAttachments()`）、无临时气泡/工具/角色态、busy 复位可继续输入。
- 正常生成：当前 epoch 的 SSE/失败恢复/按钮复位保持原行为；W-35 confirm 实际 label 仍通过 epoch 参数传给恢复；旧会话恢复逻辑保持。
- 未改后端/SSE 协议、未新造 run_id、未改 W-35 其他逻辑、W-36 链接、W-38 等后续项。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/templates_user/writing.html`、`kb-next/tests/product/test_writing_new_chat_reset.py`、`kb-next/tests/product/test_writing_stream_recovery.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
