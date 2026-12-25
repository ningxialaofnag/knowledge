# W-50 / S-560 证据说明：写作文档/真实 UI 五项对齐
范围：仅 **W-50 / S-560**；未改其他审计项、NAS/生产/配置/版本/发布，未启动服务/真实模型。
- 开工 HEAD `0cc535a4`。
1) 检索“发给智能写作”：2.0 真实页面无此按钮；收回 `docs/界面一览-2.0.0.md`、`docs/用户手册.md` 的承诺，删除 `writing.html` 读取 `sessionStorage.kb_agent_prompt` 的死预填分支，不再出现假路径。写作从智能写作页直接输入。
2) 确认卡来源：`renderPrepRoute` skills 渲染新增 `sourceLabels`（手动/规则/模型/兜底）与 `<span class="pr-source">来源：…</span>`，展示后端 route_plan 已有 `source`，不改后端。
3) 技能目录刷新：`openSheet('sk')` 打开技能面板时调用 `loadSkillOptions()`，每次打开重载真实目录（含新装/启停后的变化），再按原逻辑渲染草稿。
4) 死 SSE 分支：删除前端 `handleEvent` 中服务端已不再发出的 `case 'skill'`/`case 'materials'`/`case 'writing_readiness'`；`error.readiness` 展示保留。
5) `/vol2` 失效链接：docs 下 83 个 md 中的 `旧 NAS 绝对路径/...` 绝对路径批量处理：可在仓库解析的 Markdown 链接改为相对仓库目标的链接，其余改为 `<NAS部署根>/`/`<NAS数据根>/` 可移植占位；`旧 NAS 绝对路径` 剩余 0。
- 新增 `test_writing_ui_alignment.py`：断言确认卡来源/技能面板刷新/无死分支与无 kb_agent_prompt/文档收回检索直接发给/全 docs 无 `旧 NAS 绝对路径`。
- 先红后绿：旧 HEAD 隔离运行新测试 **2 failed**；定向 **4 passed**（含 W-35/37 静态）、node --check **rc0**、ruff clean、全量 **1403 passed + 173 passed exit 0**。
- 边界：五项逐项有结论；不作“发给智能写作”功能承诺，不再有该假入口；确认卡来源真实显示、技能目录可刷新、死分支清理；`旧 NAS 绝对路径` 文档零命中（文档链接改为相对/占位，历史命令中的 NAS 路径变为占位说明）。W-40 的实网浏览器巡检仍因本机服务 502 未执行（范围外服务未动），D 门的真实浏览器项仍待可用部署环境补跑；本步未假称浏览器通过。计划外：无新增待修。
- 改动为 `writing.html`、`test_writing_ui_alignment.py`、`docs/界面一览-2.0.0.md`、`docs/用户手册.md` 及 docs 下 83 个 md 路径清理文件与本证据目录；diff --check 通过，worktree 已清理。
