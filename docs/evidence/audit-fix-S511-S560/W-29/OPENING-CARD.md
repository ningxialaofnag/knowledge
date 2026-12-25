# W-29 / S-538 开工卡

- 分支 `sync-055`，开工 HEAD `35d0a1b4`（W-28 / S-537），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-29 / S-538：写后换为审校/修订/润色并选“按新包重写”时，不允许把首条写作请求句当原稿；没有真实新原稿时明确拒绝/要求提供；keep 路径继续用真实旧稿正文；旧已落盘状态 confirm 也不得回退到请求句。
- 拟改：`langbot/pkg/product/writing_prep.py`（decide_switch 拒绝 rewrite 到非 write 且无新原稿；confirm 对 switch_action=rewrite 且 base_draft 为空拒绝 original_text 兜底）；`tests/product/test_writing_switch.py` 增 3 个回归（rewrite 拒绝、keep 携带真实旧稿、旧 rewrite 状态 confirm 拒绝）。
- 明确不做：不新增“换包页直接上传新原稿”新 UI/字段（本轮仅明确拒绝并要求提供原稿/改用 keep）；不改直接贴稿 revise/预确认切任务路径、不改归档/路由/冻结；不改 W-28 pipeline 等；不新增依赖/配置/服务。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
