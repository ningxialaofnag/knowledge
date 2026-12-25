# W-05 / S-536 证据说明：损坏/非对象 `meta_json` 显式告警、原文保留与拒绝覆盖

范围：仅 W-05 / S-536。未做 W-06 或其他审计项；未改服务/NAS/配置/版本/发布；主代理已复核（全量 1228+103 通过）。前置 W-04 已提供 `ProductConversationStore.update_meta` 单写者入口；本步未改变其并发语义和 pipeline `run_id` 规则。

## 1. 先红后绿结果

- `test-red.txt`：修复前运行新增 W-05 回归（当时 18 个用例实例）
  - **18 failed, 10 warnings**（exit 1）
  - 失败形态：读取返回 list/string/123/True 等原值而非显式状态、缺少 `meta_status`、无告警；`update_meta` / `update(meta=...)` / prep `_persist` / `_persist_pipeline` / `_update_pipeline` 对损坏值 **未抛错并写回**（`DID NOT RAISE ProductConversationMetaDamagedError`）；`ensure` 接受非对象 `meta`。
  - 红测里先只加入了错误类型/状态常量定义（无行为修复），以便用例断言可识别的错误类型。
- `targeted-green.txt`：修复后定向运行（7 个文件，包含 19 个 W-05 用例实例）
  - **113 passed, 10 warnings**（exit 0）
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、multi_skill、readiness、route）
  - **80 passed, 14 warnings**（exit 0）
- `ruff.txt`：修改源码 + 新增测试的 ruff 检查
  - **All checks passed!**（exit 0）
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1228 passed, 15 warnings + 103 passed, 7 warnings**（exit 0；W-04 后基线 1209+103，新增 19 个 W-05 用例实例）
- 说明：`test-red.txt` 记录的是加入核心 18 个用例实例时的失败；之后新增了 1 个 Web 会话载荷断言（`test_webchat_session_payload_exposes_damage_status`），已在 `targeted-green.txt`/`full-check.txt` 中验证通过。

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/conversations.py`
  - 集中解析/分类 `meta_json`、显式 warning、`meta_status`/`meta_damaged` 序列化字段、写保护、只读原文入口 `get_meta_raw`、创建时拒绝非对象 `meta`。
  - 未改 `_meta_locks`/`update_meta` 的 per-conversation 单写者结构；prep/webchat 生产写入仍全部经 `update_meta`，无需改调用方。

测试：

- 新增 `kb-next/tests/product/test_conversation_meta_damage.py`（真实 `ProductConversationStore` + SQLite）。

证据：

- `docs/evidence/audit-fix-S511-S560/W-05/OPENING-CARD.md`
- `docs/evidence/audit-fix-S511-S560/W-05/test-red.txt`
- `docs/evidence/audit-fix-S511-S560/W-05/targeted-green.txt`
- `docs/evidence/audit-fix-S511-S560/W-05/writing-regression.txt`
- `docs/evidence/audit-fix-S511-S560/W-05/ruff.txt`
- `docs/evidence/audit-fix-S511-S560/W-05/full-check.txt`
- `docs/evidence/audit-fix-S511-S560/W-05/README.md`

## 3. 核心设计

### 3.1 集中解析与稳定状态

`ProductConversationStore._parse_meta(raw)` 是唯一解析入口，返回 `(meta, status)`：

| 存储值 | `meta_status` | `meta_damaged` | `meta` | 是否告警 |
|---|---|---|---|---|
| `NULL` 或空串 `''` | `empty` | `False` | `None` | 否 |
| 合法 JSON 对象（含旧 `legacy_channel`/`writing_prep` 等） | `ok` | `False` | dict | 否 |
| 非法 JSON（如 `{not valid json`） | `invalid_json` | `True` | `None` | 是 |
| 合法 JSON 但非对象（list/string/number/bool/null） | `not_object` | `True` | `None` | 是 |

`get` / `list` / `ensure` 返回的会话 dict 新增 `meta_status` 和 `meta_damaged` 字段；`meta` 对损坏值固定为 `None`（不再把合法非对象原值直接当 `meta` 返回），消费方（webchat/prep）原本就只把 dict 当对象，因此不会误写。`_public_session` 的复制逻辑保留这两个字段，`history`/`list_sessions` 可直接看到。`webchat` 与 `writing_prep` 对 `meta` 非 dict 的既有“按缺失处理”读取逻辑无需改动，写回则由 store 边界拦截。

### 3.2 告警方式与去重

- 模块 logger：`langbot.pkg.product.conversations`，级别 `WARNING`。
- 读取告警文案包含 `meta_json`、会话 `workspace/conversation`、`status=invalid_json|not_object`、以及“原文保留在 `product_conversations.meta_json`、后续 meta 写入将被拒绝，请先修复/恢复原文”。
- 去重：按 `(workspace_uuid, conversation_uuid, operation='read'|'write')` 记录“状态 + 原文 SHA-256”（不保存原文）；同一原文重复 `get`/`list`/`ensure` 只告警一次，原文变化后再次告警；原文被外部修复为合法值/空值后清除记录，再次损坏会重新告警。
- 写入被拒时另记一条 `operation='write'` 的 WARNING，同样按原文去重；异常本身也携带可识别 `code`。

### 3.3 损坏原文如何恢复

- **原文不改写**：读取不写库；`get`/`list`/`ensure` 与所有被拒写入都不会修改 `product_conversations.meta_json`。数据库列里的原始字节/字符串保持不变（测试断言逐字相等）。
- **读取入口**：新增只读 `ProductConversationStore.get_meta_raw(workspace_uuid, conversation_uuid) -> str | None`，原样返回数据库 `meta_json` 文本，不解析/不写库；会话不存在返回 `None`。该入口仅在服务端 store 上，不放进公开会话载荷。
- **人工恢复路径**：通过 `get_meta_raw` 或直接查看 `product_conversations.meta_json` 取回原文 → 修正为合法 JSON 对象 → 用现有 DB 工具恢复该列；之后正常的 `update_meta`/prep/pipeline 写入即可继续。未新增自动修复/重建逻辑、表、列、迁移。

### 3.4 写保护在统一 store 边界

`_meta_dict(row)` 先 `_parse_meta`；对损坏状态记录 write warning 并抛出：

- 异常类型：`ProductConversationMetaDamagedError(ProductConversationError)`；
- `code = 'conversation_meta_damaged'`；
- `status` 为 `invalid_json` 或 `not_object`，并带 `workspace_uuid`/`conversation_uuid`；
- 错误文案提示“已拒绝写入并保留原文，请先从 `product_conversations.meta_json` 恢复”。

被拒绝/覆盖保护的路径：

1. `ProductConversationStore.update_meta(...)`：在锁内读到损坏原值时，**调用 updater 之前**抛错，updater 不会收到 `{}`；无任何写库。
2. `ProductConversationStore.update(meta=...)`：在写 `meta_json` 前检查当前 meta；损坏时抛错，保留原文。
3. `ProductConversationStore.ensure(...)`：已有会话只读返回（带状态并告警）；新建时会拒绝非 dict 的 `meta` 参数（`ProductConversationError`），避免新造损坏状态。
4. `writing_prep.ProductWritingPrepService._persist(...)`：经 `conversations.update_meta`，损坏时同一异常向上抛出，不写。
5. `ProductWebChatService._persist_pipeline(...)` / `_update_pipeline(...)`：经 `update_meta`，损坏时同一异常向上抛出；updater 不执行，不写。
6. 其他直接写 `product_conversations` 的代码核对：`grep -rn "meta_json\|\.update(meta\|update_meta(" kb-next/src/langbot` 显示生产 meta 写入仅有上述路径；`webchat.apply_session_model`、`touch`、`update(title/model/... )` 不动 meta，仍正常。

仅修改标题/模型/归档/消息追加等不动 `meta_json` 的操作继续可用；测试覆盖了损坏 meta 下 `update(title=..., model_uuid=...)` 与 `touch(title=...)` 成功且原文不变，以及 `append_message`（消息表）不受影响（由现有 `test_product_conversations.py` 回归覆盖）。W-04 的 `update_meta` 串行锁、prep/pipeline 并发合并、pipeline `run_id` 旧 run 拒绝行为未改动。

### 3.5 兼容性

- `meta_json` 为 `NULL` 或空串的旧/新会话：`meta_status='empty'`、`meta_damaged=False`、不告警；`update_meta` 从 `{}` 正常前进写入，后续可正常 prep/pipeline。
- 合法 dict 旧数据（含 `legacy_channel`、`writing_prep`、历史 `legacy_*` 键）：`meta_status='ok'`、不告警，`channel` 仍按 `legacy_channel` 解析；`update_meta` 合并后所有旧键保留；`update(meta=...)` 合法整份更新仍可用。
- 未改 `migrate_legacy.py` / `check_migration.py` 的写入与校验逻辑；`test_step14_legacy.py` 通过，旧迁移数据的 dict 形态兼容（直接写入 `meta_json` 的合法 dict 读取为 `ok`）。
- 新增会话字段仅向后兼容地追加；未改表结构/schema/迁移/API 事件类型。

## 4. 风险 / 未决

1. 写保护按 W-04 的 store 实例级进程内 asyncio 锁与 `update_meta` 单写者口径工作；跨进程/多 worker 或外部直接改 `meta_json` 不在保证范围。若外部进程并发写入，仍可能出现竞态（与 W-04 相同边界）。
2. 损坏后生产写入会抛 `ProductConversationMetaDamagedError`（`ProductConversationError` 子类，路由层已有按 `ProductConversationError` 转 400 的处理）；本步**不自动修复/重建**，需要人工通过 `get_meta_raw`/DB 恢复 `meta_json` 后才能继续写入。这是有意设计，避免静默清空。
3. 读取告警按 store 实例内存去重；进程重启后的首次读取会重新告警一次（预期行为，不视为刷屏）。`meta_status`/`meta_damaged` 每次读取都反映实际状态。
4. 合法非对象 JSON（如 list）过去会在 `meta` 中返回其解析值，本步统一改为 `meta=None` + `meta_status='not_object'`；`webchat`/`writing_prep` 原本只认 dict，现有回归通过。若前端曾依赖把非对象 `meta` 当原值展示，需要另行确认（当前仓库测试无此依赖）。
5. 主代理复核后已统一更新状态并本地提交；未推送、未重启服务、未改配置/NAS/版本/发布。
