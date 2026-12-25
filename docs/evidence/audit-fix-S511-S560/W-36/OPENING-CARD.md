# W-36 / S-546 开工卡

- 分支 `sync-055`，开工 HEAD `4cbcc694`（W-35 / S-545），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-36 / S-546：写作 readiness 动作链接、确认卡“去安装/启用技能”入口统一 `target="_parent"`，服务端 `action.target/install.target` 同步为 `_parent`；留在 fnOS 嵌入壳内，普通外链行为不变；静态/产品回归。
- 拟改：`writing_readiness.py` `_action`；`writing_route.py` missing.install；`templates_user/writing.html` 两处链接 target；更新 readiness/webchat 测试期望，新增静态“无 _top、至少有 _parent”回归。
- 明确不做：不改外链安全/新窗口规则、不改 readiness 判定/链接 URL、不改嵌入外壳其它 target、不改 W-35 断流或后续项；不新增依赖/服务。
- 验收：先红后绿；readiness/links 定向回归；ruff；全量 `kb-next/scripts/check.sh`。
