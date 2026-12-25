# W-40 / S-550 开工卡

- 分支 `sync-055`，开工 HEAD `71134d1a`（W-39 / S-549），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-40 / S-550：把 2.0 写作 UI 巡检从旧 DOM 选择器更新到真实 `writing.html`（先点技能→切手动多选 data-mode=manual→选 data-pick→#skApply→验证发送 skills/skill），旧 `/agent` office_audit 改为兼容转接；用门禁内静态契约测试锁定真实选择器，不虚假宣称实时浏览器结果。
- 拟改：`kb-next/tools/ui/check_writing_composer.py` 选择器/交互/载荷断言；根 `tools/ui/office_audit.py` 退役为转接；新增 `tests/product/test_writing_ui_audit_contract.py`（check.sh 已运行 tests/product，等于纳入门禁）。
- 明确不做：不启动/重启任何服务、不跑真实模型；不修改 writing 页面行为/后端；不改 W-41+、不新增依赖。
- 验收：静态契约先红后绿；脚本 py_compile/ruff；全量 `kb-next/scripts/check.sh`。实网浏览器巡检待可用服务验证（本机 8765/18765 返回 502，未启动服务）。
