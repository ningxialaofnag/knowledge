# T6-3 验收卡：生产切到 2.0.0

- **任务**：P6/T6-3（T6-2 已验收）；把生产从 1.6.6 切到 **2.0.0** 并验证四服务、入口、版本/提交与数据。
- **用户批准**：2026-12-25 07:31 确认面板选择“确认切换（推荐）”。
- **验收时间**：2026-12-25 07:38 CST
- **结论**：**PASS**。生产 `kb-next`、旧站 8770、局域网入口、`/api/product/status` 与飞牛桌面设备入口均运行 **2.0.0 / cf57bed**；四服务 active；数据完整；回退点与数据恢复演练通过。未改业务代码/A1–A8/表结构/服务/端口，未推镜像、未打正式包。

## 切换时间线与执行说明（重要）

1. T6-2 版本提交 `cf57bed` 完成于 **04:59**。
2. 既有 `/etc/cron.d/trim-kb` daily-cron 在 **06:00:01** 执行 `restart_app.sh daily-cron`，`kb-next` 于 06:00:10 以 `MainPID 1342177` 启动；启动日志 `Current Version: v2.0.0`、Loaded 24 skills、`plugin_runtime_ready`，06:00:28 App Center running（`restart-source.txt`）。
3. 用户 **07:31** 确认切换。**06:00 的重启是既有每日计划任务，不是本轮动作**；因此本轮没有重复重启 `kb-next`。
4. 因旧站仍为 1.6.6，07:34:12 重启 `kb-app-legacy`（PID 240016→**1416051**）加载 2.0.0；旧站/LAN 入口版本随之对齐。
5. `kb-next-gw`（448924）、`kb-api`（1681）未重启：网关只代理，旧站重启后 LAN 入口已返回 2.0.0；本轮未改两者代码/配置。
6. 该自动提前加载已登记 **S-510（发布流程待确认）**；本次用户随后确认，生产/数据正常。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 生产版本/提交 | PASS：核心直连、LAN 网关、旧站 8770 的 `/api/version` 与 `/api/about` 均为 **2.0.0 / cf57bed**；`/api/product/status` 2.0.0 | [entry-versions.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/entry-versions.txt>)、[after-switch.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/after-switch.txt>)、[点击核对](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/entry-versions.txt>) |
| 飞牛设备入口 | PASS：全新登录 `https://192.168.1.18:5667/`，点“知识中枢”图标；应用 frame 标题“知识中枢”、写作 frame 标题“知识中枢 · 智能写作”；frame 内 `/api/version`、`/api/about`、`/api/product/status` 均为 2.0.0；截图页脚 v2.0.0 | [fnos-entry-version.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/fnos-entry-version.txt>)、[fnos-entry.png](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/fnos-entry.png>) |
| 四服务 | PASS：`kb-api` / `kb-app-legacy` / `kb-next` / `kb-next-gw` 全部 active；PID 1681 / 1416051 / 1342177 / 448924；旧站与核心服务正在重启后的新进程 | [after-switch.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/after-switch.txt>)、[restart-source.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/restart-source.txt>) |
| 端口/监听 | PASS：127.0.0.1/192.168.1.18:8765、127.0.0.1:8770、8766、5401、5667（飞牛入口）均在；无新增服务/端口 | [after-switch.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/after-switch.txt>) |
| 核心页面 | PASS：新壳 1440/390、LAN 根 1440/390、LAN 写作 1440/390 均 HTTP 200；标题“知识中枢”/“知识中枢 · 智能写作”；console error **0**；新壳与写作页显示 2.0.0 及 2.0 技能自动选择入口 | [ui-entry-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/ui-entry-check.txt>)、截图 `new-shell-*` / `lan-root-*` / `lan-writing-*` |
| 数据完整性 | PASS：docs 6548、nodes 31627、edges 163153、kpages 6952 与 T6-1 一致；chunks 153207→153217（切换期间后台入库继续）；kbx 技能四表 22→24（新增仅 `power-expert`/`engineering-expert`，旧 22 全部保留，13 个 legacy_id 保留），audit 52→54 且两条均为 `skill.seed`；writing_state 5、会话 282、bots 1、WPS 4058 文件/154 目录/0 失败均保留；检索命中 3 条 | [post-switch-verify.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/post-switch-verify.txt>)、[production-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/production-after.json>)、[skills-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/skills-audit.txt>) |
| 健康/统计 | PASS：`/healthz` code=0、knowledge_ready=true；旧站 `/health` status=ok、version 2.0.0；`/health` 8766 status=ok；`kb-next` 插件运行时 5401 已连接 | [after-switch.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/after-switch.txt>)、[production-after.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/production-after.txt>) |
| 版本源 | PASS：`./scripts/kb_ver.sh --check` 仍为 **2.0.0**；本轮无代码/版本文件改动 | 命令输出见 [commands.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/commands.txt>) |
| 备份/恢复 | PASS：03:30 切换前备份（sha `a08304ae…`）与 07:34 运行中快照（sha `83b1eafe…`）均校验通过；`restore.sh` 在临时目录恢复 448 文件、逐文件 hash 一致、sqlite integrity ok，退出 0 | [backup-verify.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/backup-verify.txt>)、[restore-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/restore-check.txt>) |
| 回退命令 | PASS（已记录，未执行生产回退）：数据恢复、P0 回退点、代码/版本回退边界与命令见文档 | [rollback.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/rollback.md>) |
| 边界 | PASS：未改 A1–A8/业务代码/提示词/表结构；未新增服务/端口；未推镜像、未打正式包；S-483 未擅动；S-510 已登记为待修（发布流程，需用户确认处理方式） | [OPENING-CARD.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/OPENING-CARD.md>)、[ISSUES](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>) |

## 生产数据（T6-1 后 → T6-3 后）

| 项 | T6-1（1.6.6） | T6-3（2.0.0） | 说明 |
|---|---:|---:|---|
| docs | 6548 | 6548 | 不变 |
| chunks | 153207 | 153217 | 后台入库持续 +10 |
| nodes / edges | 31627 / 163153 | 31627 / 163153 | 不变 |
| kpages | 6952 | 6952 | 不变 |
| skills | 22（writing 13 / task 6 / domain 3） | **24**（writing 13 / task 6 / domain 5） | 新增 `engineering-expert`、`power-expert`；旧 22 全部保留 |
| kbx meta/install/version/alias | 22/22/22/22 | 24/24/24/24 | 与 skills 一致 |
| kbx audit | 52 | 54 | 两条 `skill.seed`（power/engineering），无失败 |
| kbx writing_state | 5 | 5 | 不变 |
| product_conversations | 282 | 282 | 不变 |
| bots | 1 微信 | 1 微信 | 不变 |
| WPS | 4058 文件 / 154 目录 / 0 失败 | 同左 | 不变 |

### 旧快照脚本的 `skills_22` 说明

T6-1 的 `production_snapshot.py` 是当时 1.6.6 的基线脚本，`checks.skills_22` 硬编码“技能应为 22”。2.0.0 种子加载后生产为 **24**，该旧检查为 false（其余 18 项 checks 全部 true）。T6-3 专用 [verify_post_switch.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/verify_post_switch.py>) 以 T6-1 快照为基线逐项核对，`post-switch-verify.txt` 为 **RESULT: PASS**（22 项）。这是巡检口径变化，不是产品故障。

## 回退与恢复

- 切换前产品数据备份：`.../product/20261225_033001_product.OgXYC7`（03:30，442 文件，sha `a08304ae54af28c4c0e23bd9a324c99cd31ce626e149f9b897752441b768fc39`）。
- 07:34 运行中快照：`.../product/20261225_073353_t6-3-before.pTC9p8`（448 文件，sha `83b1eafe1e337d324be140358cc8becce003451e4c76b0df500617433cc43944`）。
- `restore.sh` 已在 `/tmp` 空目录实测：归档 sha 校验、448 文件逐文件校验、SQLite `integrity_check=ok`，`RESTORE_OK`；测试目录已清理。
- 生产数据回退命令、P0 历史回退点及代码/版本回退边界见 [rollback.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/rollback.md>)。**本轮未执行生产回退**（切换成功）；完整 2.0 功能之前的 1.6.6 代码回退需另建方案在隔离环境验证。
- 回退点（P0 备份）仍为 `/vol2/@appdata/trim.knowledgehub/kb-backups/kb2-p0-20261224-142424`；S-483 仍保持未动。

## 边界与遗留

- 本轮只做生产切换、备份/验证/留证；**没有**改业务代码、A1–A8、提示词、技能包内容、表结构或新增服务/端口。
- 进程变动：`kb-next` 由既有 daily-cron 在 06:00 重启（非本轮动作），`kb-app-legacy` 由本轮 07:34 重启对齐 2.0.0；`kb-api`/`kb-next-gw` 未重启。
- 发布流程观察 **S-510**：版本提交后既有 06:00 自动重启会在人工确认前加载新版本；已登记，cron 未改，待用户决定后续流程。

## 下一步

**P6/T6-4 用户交付与最终验收**：整理 2.0 验收清单、证据索引、当前数据完整性报告、已知问题（S-483、S-510 等）、使用说明变化与下一步，等用户最终验收；之后写 P6 阶段门并收口项目树。
