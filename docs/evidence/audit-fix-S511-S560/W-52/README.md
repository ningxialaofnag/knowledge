# W-52 / S-564 证据说明：换包重算复用本轮临时 materials 快照

范围：仅 W-52 / S-564；未改其它审计项、NAS/配置/版本/发布，未启动服务、未真实调模型。开工 HEAD `4a98974b`（W-51 后 `sync-055`，工作区干净，版本 2.0.0）。

## 1. 先红后绿结果

- `test-red.txt`：仅把修复前 `writing_prep.py` 暂存后运行新增回归 → **4 failed, 28 passed**（exit 1）。
  - 失败点：`request_switch`/`adjust_route` 换包重算时 plan/evidence 上下文的 `user_materials` 不含本轮已用临时材料；首轮 `plan_materials` 未落库；`_snapshot_plan_materials` 尚不存在。
- `targeted-green.txt`：修复后定向运行 `test_writing_prep_route.py`、`test_writing_switch_contract.py`、`test_writing_switch.py`、`test_writing_prep.py`、`test_writing_prep_body.py`、`test_writing_prep_dialogue.py`、`test_writing_prep_rollback.py`、`test_writing_request_idempotency.py`、`test_writing_lease.py` → **118 passed, 10 warnings**（exit 0）。
- `ruff.txt`：`ruff check` 改动的源码与两个测试文件 → **All checks passed!**（exit 0）。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1412 passed + 173 passed，exit 0**（W-51 后基线 1407+173，新增本条 5 个用例实例）。

## 2. 改动文件与修法

- `kb-next/src/langbot/pkg/product/writing_prep.py`
  - 新增 `_snapshot_plan_materials(materials)`：与 `_material_text_from_list` 同口径（最多 12 条、每条正文 2000 字），只保留 `title/source/text` 三个纯文本键；非 dict / 空正文行保留 `{}` 占位以保持原编号；结果可直接 JSON 落库。
  - `run_message` 方案/证据成功后、`await self._persist(...)` 之前：`state['plan_materials'] = _snapshot_plan_materials(materials) if active_prep_roles else []`（review/polish 不调用方案/证据，不保留材料快照）。
  - `_rebuild_route_contract` 调 `_plan_and_evidence` 时由 `[]` 改为 `next_state.get('plan_materials') or []`，`adjust_route` / `request_switch` / `decide_switch` 三条换包重建路径共用。
  - 旧 state 无 `plan_materials` 时 `get(...) or []` 按空处理，前进兼容；快照不含会话附件块（`material_sid` 原有逻辑不动）、不改 `_material_block` 的 14000 字截断。
  - `view()` 与 confirm 的 `prep_payload` 字段清单均不包含 `plan_materials`，不向客户端回显原文；未改 API、状态机、数据库 schema、版本。
- `kb-next/tests/product/test_writing_switch_contract.py` 追加 3 个用例实例：
  1. `request_switch` / `adjust_route` 换包重算时 plan、evidence 的 `user_materials` 都包含已存快照；
  2. 无 `plan_materials` 的旧 state 仍可换包重算，`user_materials` 为空不报错。
- `kb-next/tests/product/test_writing_prep_route.py` 追加 2 个用例：
  3. 首轮两轮访谈后 `plan_materials` 已按限额落库，且 `view()` 不暴露；
  4. `_snapshot_plan_materials` 的条数/每条 2000 字截断、空行占位与 `_material_text_from_list` 渲染结果一致。

## 3. 边界与副作用

- 快照会随 prep state 落库（与本次请求携带的临时材料同敏感级别；仅存限额内的纯文本，不含附件二进制）；`view()`/confirm payload 不回显。若后续需要更短的资料保留期，另行登记评估。
- 首次方案/证据实际用到的材料与此前各轮访谈一致：以方案/证据成功那轮请求传入的 `materials` 为准（与修复前 `_plan_and_evidence(..., materials or [], ...)` 的输入一致），换包重算不再丢。
- 未改 `_material_block`、会话附件块、检索/证据上限、A1–A8 门禁；未改配置/数据/服务；未推送、未打包、未动 NAS。
