# W-41 / S-551 开工卡

- 分支 `sync-055`，开工 HEAD `c7fe7301`（W-40 / S-550），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-41 / S-551：旧 `kb_core.writing.pipeline` 已无生产调用，改为 fail-closed 归档入口（run_task 抛 LegacyWritingPipelineError，不再含旧六步/fail-open 打包）；旧 `revise.revise` 不再把操作建议当正文替换；`docs/WRITING_V2_CONTRACT.md` 顶部标注已归档并指向当前唯一 A1–A8 + 快速通道流程。
- 拟改：`kb-next/src/kb_core/writing/pipeline.py` tombstone；`revise.py` 建议指令检测 fail-closed（保留字面替换旧测试）；`docs/WRITING_V2_CONTRACT.md` 归档说明；新增旧入口不可达/建议不替换/契约归档测试。不改现行 agents/workflows 共享纯函数（产品门禁仍用），不改 A1–A8/快速通道。
- 明确不做：不改当前写作主流程/工作流图/门禁/产物协议；不删除当前被产品引用的 `agents._det_items`/`workflows.*`；不启动服务、不新增依赖。
- 验收：先红后绿（含旧 revise 安全测试与契约测试，不实际运行旧 LLM 管线）；现行 `test_writing.py`/路由回归；ruff；全量 `kb-next/scripts/check.sh`。
