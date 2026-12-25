# W-45 / S-555 开工卡

- 分支 `sync-055`，开工 HEAD `ebc0428b`（W-44 / S-554），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-45 / S-555：`/api/skills` 与 `/api/skills/get` 缓存为空时调用真实 `catalog(force=True)` 重载，外部技能不丢；重载失败/结果仍空显式返回 503 `ok:false` 错误，不静默退回种子；正常非空缓存不变；编辑技能/写文件清缓存后重建快照。
- 拟改：`web_user/routes_shell.py` 新增 async `_skills_payload_for_api`，两个路由使用并显式报错；`skills.py` update_skill/write_skill_file 清缓存后 `await catalog(force=True)`（失败只 warning 留待接口重载报错）；新增接口测试（空缓存重载/异常报错/正常缓存不改）。不改 `_skills_payload` 同步种子回退（minimal core ap=None 仍用）、不改仓库/安装逻辑、不改 W-46 等后续项。
- 明确不做：不新增缓存/迁移/依赖；不改其它技能接口或路由；不启动服务、不真实调模型。
- 验收：先红后绿；接口/技能相关回归；ruff；全量 `kb-next/scripts/check.sh`。
