# W-35 / S-545 证据说明：换包确认断流恢复按实际发送文案匹配

范围：仅 **W-35 / S-545**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`5c396f79`（W-34 / S-544，`sync-055`），工作区干净。
- 根因：`writing.html` 的 `confirmPrep(userText)` 已把 `label`（实际文案）用于 `addMsg` 与 `payload.text`（服务端持久化也是该文案），但 catch 断流分支固定 `handleStreamFailure(e, '确认并开始写作')`。`recoverStream` 以“最后一条 user 消息内容 === userText”判断恢复；换包时实际落库为“按新包重写/保留已写继续”，永远不等，白白轮询到 5 分钟且 `busy=true` 锁发送。 

## 修法

- `confirmPrep` catch 改为 `await handleStreamFailure(e, label);`：恢复函数使用与 `addMsg`/请求 payload 相同的实际 label。普通确认 `label` 默认为“确认并开始写作”时行为不变；换包/自定义确认文案时与历史最后 user 内容一致，能立即在历史看到后台完成并 `openSession` 重载。
- 未改 `recoverStream` 的轮询间隔/期限/“最后一条 user + 其后 assistant 回复”判定（避免用旧会话早先回复误恢复）；未改 `send` 正常路径（仍 `handleStreamFailure(e, text)`）；未改后端确认/幂等/run_id 语义。
- 增加静态回归：confirm 使用 label、不再出现固定旧文案 catch、addMsg/payload 使用同一 label、普通 send 仍使用 text、recover 仍按最后 user 内容匹配传入 userText。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行 `tests/product/test_writing_stream_recovery.py` → **1 failed**，exit 1；旧 confirm catch 仍固定“确认并开始写作”。
- `targeted-green.txt`：`tests/product/test_writing_stream_recovery.py` → **1 passed**，exit 0。
- `ruff.txt`：`ruff check tests/product/test_writing_stream_recovery.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1385 passed + 168 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1384+168，本项新增 1 个用例即 1385+168）。

## 行为边界

- 换包确认（按新包重写/保留已写继续）断流时，`handleStreamFailure` 收到实际 label，与落库最后 user 文案相同；后台完成后 `recoverStream` 能命中并重载，不再因固定旧文案等满 5 分钟。
- 普通确认默认文案、普通 send 文本、旧会话恢复路径不改；未新造 run_id 字段/接口；未改 UI 其他元素、W-07/13 或 W-34。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/templates_user/writing.html`、`kb-next/tests/product/test_writing_stream_recovery.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
