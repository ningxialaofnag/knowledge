# W-53 / S-562 第 3 条证据说明：会话写入层同一 meta 锁内校验当前 run

- 时间：2026-12-26（Asia/Shanghai）；分支 `sync-055`；版本 2.0.0；基线 HEAD `793a2093`（W-53 1+2 已提交、工作区干净）。
- 范围：接续 W-53 / S-562，只做预置施工卡第 3 条：`conversations.append_message` 可选 `guard`，在会话 meta 锁内用最新 meta 校验当前 run 后再追加；`webchat._stream_writing` 助手消息追加改走该 guard。未改其它审计项、NAS/配置/版本/发布，未启停服务、未真实调模型。

## 1. 先红后绿结果

- `step3-test-red-store.txt`：在修复前 `conversations.py` 上运行 `test_product_conversations.py -k guard` → **3 failed / 7 deselected**，均因 `append_message()` 不接受 `guard`（`TypeError: got an unexpected keyword argument 'guard'`）。
- `step3-test-red-web.txt`：在修复前 `webchat.py` 上运行 `test_webchat.py -k append_guard_rejects_late` → **1 failed / 47 deselected**，泄漏旧 run 迟到助手消息（`assert not any(...assistant...)` 失败）。
- `step3-targeted-green.txt`：修复后定向 `test_product_conversations.py`、`test_webchat.py`、`test_writing_meta_coordination.py`、`test_writing_lease.py`、`test_writing_prep_rollback.py`、`test_writing_switch_contract.py`、`test_conversation_meta_damage.py` → **132 passed, 10 warnings**（exit 0）。
- `step3-ruff.txt`：`ruff check` 4 个改动文件 → **All checks passed!**（exit 0）。
- `step3-full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1418 passed + 173 passed，exit 0**（W-53 1+2 基线 1414+173，新增 4 个用例）。

## 2. 改动文件与修法

- `kb-next/src/langbot/pkg/product/conversations.py`
  - `append_message(..., guard=None) -> bool`：不传 `guard` 时保持原行为（直接追加、返回 True）；传入同步 `guard(meta)` 时在 `_meta_lock(workspace, conversation)` 内重新取行/最新 `meta_json`，损坏 meta 或 `guard` 返回假 ⇒ 不追加返回 False；只读仍抛 `ProductConversationError`。
  - 该锁与 `update_meta`（prep/pipeline 写入）同一把 per-conversation 锁，因此「复核当前 run → 追加消息」与「新 run 抢占 meta」互斥，消除检查到追加之间的窗口（与 S-533 同口径：同进程 asyncio 锁，不跨进程）。
- `kb-next/src/langbot/pkg/product/webchat.py`
  - `_stream_writing` result 分支把 run 当前性判断抽成 `_run_is_current_in_meta(meta)`（要求 pipeline `run_id == pipeline_run_id`；`prep is not None` 时还要求 prep `status == writing` 且 run_id 一致），`_result_run_is_current()` 用 fresh 会话的 meta 调它做快速失败。
  - 追加助手消息改为 `append_message(..., run_id=result_run_id or None, guard=_run_is_current_in_meta)`；返回 `False` 时旧流只发 `run_end cancelled/superseded`，不补发 pipeline 事件、不追加消息。
  - 未改 API、状态名、数据库 schema、版本。
- `kb-next/tests/product/test_product_conversations.py`：新增 3 个存储层回归（当前 run 才追加；meta 写入持锁期间追加必须等待且随后拒绝过期 run；guard 通过后追加落库完成前新 run 的 meta 写入被挡在锁外）。
- `kb-next/tests/product/test_webchat.py`：`_Conversations.append_message` 模拟 guard 契约；新增 1 个回归 `test_result_append_guard_rejects_late_assistant_message_after_run_takeover`（`_result_run_is_current` 通过后、append 落库前新 run 抢占 ⇒ 旧 run 不追加助手消息、不声明 completed，新 run 的 prep/pipeline 保持）。

## 3. 边界与残余

- 锁是**同进程** asyncio 锁，跨进程并发写仍依赖现有单进程部署形态（与 S-533 一致）；未新增数据库唯一约束。
- guard 是同步判定；当前唯一调用方只读 meta，不在 guard 内写 meta（同一把锁不可重入）。
- 本轮只保护 `_stream_writing` 的助手消息追加；用户消息（流启动时）和其它 append 调用不带 guard，保持原行为。
- 未改 `finish` 状态机、未改 `data/`；未推送、未打包、未重启/升级生产、未动 NAS。
