# 残余修复批次结果与待决清单（W-51～W-54 / S-566 A）

- 时间：2026-12-26；分支 `sync-055`；版本 2.0.0；本文件写入时基线 HEAD `3a68c24c`（W-53 第 3 条后；W-54 为本次提交）。
- 依据：用户 2026-12-26 指示「继续按当前任务和既定计划往下做，不要停、不要等确认；自己能做且不越界的部分先做完，需要用户决定的写清待决点」。
- 范围：只做 [NEXT-BATCH-PREP.md](NEXT-BATCH-PREP.md) 中不越界、有推荐口径的部分：W-51、W-52、W-53（1+2）、S-566 方案 A（当前树脱敏）与 W-54（S-561 显式前进清洗入口）。未改服务/端口/版本/配置/数据库；未推送、未打包、未动 NAS。

## 1. 已完成（一条一提交，均可单独回退）

| 项 | 审计 | 提交 | 说明 | 证据 |
|---|---|---|---|---|
| W-51 | S-565 | `4a98974b` | 首轮显式技能与文本关键词冲突时，在首轮路由后按路线家族对齐档案（论文落 `default`，同步 `need_brief.genre`/`brief.doc_type`），confirm 不再误拒 | [W-51](W-51/README.md) |
| W-52 | S-564 | `1c078219` | 本轮临时 `materials` 限额快照（≤12 条、每条 2000 字、纯文本）进 `state['plan_materials']`；换包重算 `_rebuild_route_contract` 复用之；旧 state 无字段按空；`view()`/confirm payload 不暴露 | [W-52](W-52/README.md) |
| W-53 | S-562（1+2） | `debc1cf2` | `confirm_run_id` 只取 `prep.confirm` 落库的 run_id；finish 前用 `_prep_run_is_current` 复核；result 分支以 pipeline run_id（prep 流程加状态/run_id）复核当前 run，被拒/追加助手消息前均复核；直接写作旧流同样只收 `cancelled/superseded` | [W-53](W-53/README.md) |
| W-53 第3条 | S-562（3） | `3a68c24c` | `conversations.append_message` 增可选 `guard`：与 `update_meta` 同一 per-conversation meta 锁内取最新 meta 校验当前 run 后追加（`guard=None` 原行为）；`webchat._stream_writing` 助手消息追加传 `_run_is_current_in_meta`，被拒只发 `cancelled/superseded`；新增 3 存储 + 1 并发回归 | [W-53/README-step3.md](W-53/README-step3.md) |
| 文档更正 | — | `8e85b6b8` | 修正 W-51～W-53 在 ISSUES 中把状态写到「修法」列的错位（仅文档） | 见 `docs/HANDOFF.md` |
| W-54 | S-561 | `10c62aad` | 新增显式前进清洗入口 `cleanup_skill_source_urls.py`：默认只读干跑；`--apply` 才先备份原值到同库 `kbx_skill_url_cleanup_backup` → 规范化 install/version/audit detail/manifest 的 `source_url` → 追加 `skill.source_url.cleanup` 审计；幂等、旧库缺表缺列跳过、缺审计表阻断、可按 run_id 回滚；本机已装数据只读干跑候选 0 未改数据，NAS/其它部署未访问未执行 | [W-54](W-54/README.md) |
| S-566 | S-566（A） | `1ad3cc19`、`5d4c111b` | 只把 `docs/evidence/docs-embed-all-tabs-1.6.6/measure-gateway.txt` 4 处主机名改为 `192.0.2.18`（端口/路径/行数不变）+ 脱敏 README；`secret_scan` 工作区与 `--rev HEAD` 均 **阻断项 0 / 提示项 2，rc=0** | [D-GATE/secret-scan-after-S566-A-revHEAD.txt](D-GATE/secret-scan-after-S566-A-revHEAD.txt)、[脱敏说明](../docs-embed-all-tabs-1.6.6/README.md) |

## 2. 门禁复核（本批完成后）

| 项 | 结果 | 证据 |
|---|---|---|
| 全量 `kb-next/scripts/check.sh`（W-54 后） | **1426 passed + 173 passed，exit 0** | [W-54/full-check.txt](W-54/full-check.txt) |
| `./scripts/kb_ver.sh --check` | ✓ 版本一致 **2.0.0** | 本轮只读执行 |
| `deploy/check_release_integrity.sh "$PWD" source` | OK（旧站/新智能体/混合网关/启动配置齐全，版本一致 2.0.0） | 本轮只读执行 |
| `./scripts/secret_scan.sh --rev HEAD` | **阻断项 0 / 提示项 2，rc=0** | [D-GATE/secret-scan-after-S566-A-revHEAD.txt](D-GATE/secret-scan-after-S566-A-revHEAD.txt) |
| 工作区 | 干净（无未提交改动） | `git status --short` 0 行 |

## 3. 未做 / 仍待用户决定（不越界）

1. **是否发布**：本批及 W-01～W-50 修复只在本地 `sync-055` 提交；`gitee/main` 仍为 `8336186f`，未推送任何公开镜像；未升版本、未重新打包、未重启/升级已安装生产。发布（含推送/打包/升级 2.0.0 生产）需用户明确确认；若发布，建议先按 `./scripts/kb_ver.sh` 推一个修订号并补 CHANGELOG 再走发布流程。
2. **W-54 / S-561 其它部署清洗**：本批已新增显式前进清洗入口（默认干跑、`--apply` 才写；备份原始值到同库备份表 + 清洗审计 + 幂等 + 缺审计表阻断 + 可按 run_id 回滚；8 用例，全量 1426+173 passed）。本机已安装 2.0.0 数据只读干跑**候选 0**、DB sha256 前后一致（`fbd1cd8c…fe6b1ae`），未改任何历史数据。**2026-12-26 03:24 只读补全**：仓库 `data/product/langbot.db` 旧 schema 缺表、候选 0（sha `f7ce6646…252e4628` 不变）；`~/Documents/nas-backup/20261206-turn0-small.tgz` 16 条目、无 `.db`；NAS（KFNAS）ping 100% 丢包、22 端口不可达，未读到任何 NAS 数据 → 本机无对象可清、NAS 候选数仍未知（证据 [LOCAL-INVENTORY-20261226](LOCAL-INVENTORY-20261226/README.md)）。**是否对其它部署（NAS）执行清洗、以及审计原值备份的保留期限，仍需用户确认**；工具不自动执行。
3. **S-562 第 3 条（会话写入层原子化）**：**2026-12-26 已补完**——`conversations.append_message` 增可选同步 `guard`，与 `update_meta` 同一 per-conversation meta 锁内读取最新 meta 校验当前 run 后追加（`guard=None` 保持原行为）；`webchat._stream_writing` 助手消息追加传入 `_run_is_current_in_meta`，被拒只回 `cancelled/superseded`；修复前 3+1 failed、修复后定向 132 passed、全量 `check.sh` 1418+173 passed exit 0。同进程 asyncio 锁，不跨进程（与 S-533 同口径）。证据 [W-53/README-step3.md](W-53/README-step3.md)。
4. **S-566 方案 B（公开历史重写）**：未做（评估不建议：涉 28 个首父提交/89 文件/153 标签、需强推）；当前树已无阻断项，公开历史仍含旧内网地址（非凭据）。是否做历史级清除待用户决定。

## 4. 风险/边界提醒

- 本批验证均为离线测试/桩（未真实调模型成稿）；未做真实浏览器复测（W-51～W-53 不涉及前端模板改动）。
- 已安装生产 2.0.0 仍是发布时版本，本批修复未部署。
- 未启停任何服务、未改端口/配置/数据/数据库/版本；未推送、未打包、未访问 NAS。
