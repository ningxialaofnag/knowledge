# W-39 / S-549 证据说明：历史会话切换成功才改 SID，失败保旧会话并报错

范围：仅 **W-39 / S-549**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`e30babaf`（W-38 / S-548，`sync-055`），工作区干净。
- 根因：`writing.html openSession` 先 `SID = sid`，再 fetch history；`if (!d.ok) return;` 直接吞错且无 catch。历史读取失败/网络异常后 SID 已指向未切换成功的会话，页面仍显示原消息/标题/PREP，后续发送可能落到错误会话；并发双击也按响应到达顺序混用。

## 修法

- `openSession`：
  - 进入即 `const seq = ++openSessionSeq`，旧 `SID/HISTORY_OPEN/modelTask/msgs/title/PREP/pipeline` 一律先不动。
  - 先 fetch `/api/chat/history` 并解析 JSON；校验 HTTP/`d.ok`/`d` 非空，失败/网络异常抛错。
  - 成功后检查 `seq === openSessionSeq` 才写 `SID=sid`、重置标题/消息、`setPrep/setPipeline/renderOutputs`、`loadModels(sid)`、刷新侧栏/素材、关侧栏；过期的并发响应直接丢弃。
  - catch 中仅当前 seq 显示 `切换会话失败：…`（`addMsg('error', ...)`）；原会话 SID/消息列表/标题/PREP/pipeline 保持，不会假切换。
- 未改 history 接口/消息格式、会话列表、W-37 流 epoch、W-38 异常 prep 事件、W-35 recover；成功切换路径触发逻辑与原来等价（仅延后到取回成功后）。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行 `tests/product/test_writing_open_session.py` → **1 failed**，exit 1；旧实现无 openSessionSeq、先改 SID 且 `!d.ok` 直接 return。
- `targeted-green.txt`：`test_writing_open_session.py test_writing_new_chat_reset.py test_writing_stream_recovery.py` → **3 passed**，exit 0。
- `node-check.txt`：抽取模板 inline JS 执行 `node --check` → **NODE_CHECK_RC=0**。
- `ruff.txt`：`ruff check tests/product/test_writing_open_session.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1389 passed + 168 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1388+168，本项新增 1 个用例即 1389+168）。

## 行为边界

- 历史切换失败（HTTP 错/`ok=false`/网络异常）：SID/消息列表/标题/PREP/pipeline 仍为原会话，不白屏不丢失；当前页显示“切换会话失败”错误，用户可重试或继续原会话。
- 并发双击：仅当前序号对应成功响应应用，较旧响应即使晚到也丢弃；不会串会话。成功切换仍加载消息/标题/技能/准备/pipeline/输出/侧栏/素材。
- 未改后端、W-35/37/38 行为；计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/templates_user/writing.html`、`kb-next/tests/product/test_writing_open_session.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
