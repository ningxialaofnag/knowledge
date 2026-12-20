# 第 17B 步证据：流程与角色 / 插件与 Skill / 权限与出站

日期：2026-12-20。只改 `kb-next`；生产 `rag-stack`、旧 8765 未动。

## 交付

- 系统设置“智能体”分组补齐 `agent_flow`、`agent_ext`、`agent_policy` 三节，共六节。
- `product/settings/workflow_api.py`：`GET/PUT /api/product/settings/workflow` 与 `PUT /api/product/settings/workflow/roles/<role>`；固定五步角色卡（提示词/模型/工具/超时）、统一写作模型应用到五角色、允许修订（`max_audit_rounds`）与运行超时（`run_timeout_seconds`）、最近 Workflow 执行与写作 case（含失败阶段/交付物类型）。
- `product/settings/extensions_api.py`：`GET /api/product/settings/extensions` 只读列出已装内置/用户 Skill 与插件；不返回 Skill 正文；安装/升级/启停/角色挂接明确留给第 18 步扩展中心，不在设置页藏第二套安装器。
- `settings-agent.js`：三节表单与保存/审计；`main.html`：三节面板与标签；`tools/ui/{audit,matrix}.py` 加入六个智能体设置页。
- 权限与出站复用 `/api/product/settings/policy`：产品名、入站/出站白名单（JSON 对象）、群聊开关，写审计且不暴露账号/团队/租户。

## 验证

- `tools/smoke_settings.py`：**28/28**（`smoke.json`）：含模型/对话助手/渠道/流程角色读写与还原、流程策略、扩展只读列表、白名单写入、`/admin/` 与 `/api/v1` 404。
- 浏览器交互（dev 根，临时写入后已还原）：5 个写作角色可加载/保存；Skill 列表 12 项；插件运行时未启用时如实提示；权限与出站保存成功；console error 0（`ui-interactions.json`）。
- UI 全量：20 页 × 5 档 = **100 项 FAIL:0**（`ui-audit/`、`matrix`/`ui-matrix/`）。含模型/对话助手/渠道/流程与角色/插件与 Skill/权限与出站。
- 回归：`test_step13_models.py`、`test_step15_channels.py`、`test_step12b_settings.py` 39 passed；`./scripts/check.sh` EXIT=0 = **715 passed + 54 passed**（`check.log`）。
- 第 17A 证据见 `../step-17a/README.md`；本步 smoke 是 17A+17B 合并结果。

## 已知边界

- 扩展安装/升级/启停/角色挂接的真实扩展中心在第 18 步；本步只呈现已装清单与固定骨架，不假称可安装。
- 出站白名单读取端当前主要用于产品设置保存；渠道出站拦截的完整验收归第 19 步回归与第 20 步切换。
- 模型/渠道/对话助手/流程的写操作实时写库，生效标记以 `effects` 字段为准；没有来源的项不显示“已生效”。
