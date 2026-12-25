# 残余修复批次结果与待决清单（W-51～W-53 / S-566 A / W-54）

- 时间：2026-12-26；分支 `sync-055`；版本 2.0.0；本文件写入时 HEAD `5d4c111b`（工作区干净）。
- 依据：用户 2026-12-26 指示「继续按当前任务和既定计划往下做，不要停、不要等确认；自己能做且不越界的部分先做完，需要用户决定的写清待决点」。
- 范围：只做 [NEXT-BATCH-PREP.md](NEXT-BATCH-PREP.md) 中不越界、有推荐口径的部分：W-51、W-52、W-53（1+2）、S-566 方案 A（当前树脱敏）。未改服务/端口/版本/配置/数据库；未推送、未打包、未动 NAS。

## 1. 已完成（一条一提交，均可单独回退）

| 项 | 审计 | 提交 | 说明 | 证据 |
|---|---|---|---|---|
| W-51 | S-565 | `4a98974b` | 首轮显式技能与文本关键词冲突时，在首轮路由后按路线家族对齐档案（论文落 `default`，同步 `need_brief.genre`/`brief.doc_type`），confirm 不再误拒 | [W-51](W-51/README.md) |
| W-52 | S-564 | `1c078219` | 本轮临时 `materials` 限额快照（≤12 条、每条 2000 字、纯文本）进 `state['plan_materials']`；换包重算 `_rebuild_route_contract` 复用之；旧 state 无字段按空；`view()`/confirm payload 不暴露 | [W-52](W-52/README.md) |
| W-53 | S-562（1+2） | `debc1cf2` | `confirm_run_id` 只取 `prep.confirm` 落库的 run_id；finish 前用 `_prep_run_is_current` 复核；result 分支以 pipeline run_id（prep 流程加状态/run_id）复核当前 run，被拒/追加助手消息前均复核；直接写作旧流同样只收 `cancelled/superseded` | [W-53](W-53/README.md) |
| 文档更正 | — | `8e85b6b8` | 修正 W-51～W-53 在 ISSUES 中把状态写到「修法」列的错位（仅文档） | 见 `docs/HANDOFF.md` |
| S-566 | S-566（A） | `1ad3cc19`、`5d4c111b` | 只把 `docs/evidence/docs-embed-all-tabs-1.6.6/measure-gateway.txt` 4 处主机名改为 `192.0.2.18`（端口/路径/行数不变）+ 脱敏 README；`secret_scan` 工作区与 `--rev HEAD` 均 **阻断项 0 / 提示项 2，rc=0** | [D-GATE/secret-scan-after-S566-A-revHEAD.txt](D-GATE/secret-scan-after-S566-A-revHEAD.txt)、[脱敏说明](../docs-embed-all-tabs-1.6.6/README.md) |

## 2. 门禁复核（本批完成后）

| 项 | 结果 | 证据 |
|---|---|---|
| 全量 `kb-next/scripts/check.sh`（W-53 后） | **1414 passed + 173 passed，exit 0** | [W-53/full-check.txt](W-53/full-check.txt) |
| `./scripts/kb_ver.sh --check` | ✓ 版本一致 **2.0.0** | 本轮只读执行 |
| `deploy/check_release_integrity.sh "$PWD" source` | OK（旧站/新智能体/混合网关/启动配置齐全，版本一致 2.0.0） | 本轮只读执行 |
| `./scripts/secret_scan.sh --rev HEAD` | **阻断项 0 / 提示项 2，rc=0** | [D-GATE/secret-scan-after-S566-A-revHEAD.txt](D-GATE/secret-scan-after-S566-A-revHEAD.txt) |
| 工作区 | 干净（无未提交改动） | `git status --short` 0 行 |

## 3. 未做 / 仍待用户决定（不越界）

1. **是否发布**：本批及 W-01～W-50 修复只在本地 `sync-055` 提交；`gitee/main` 仍为 `8336186f`，未推送任何公开镜像；未升版本、未重新打包、未重启/升级已安装生产。发布（含推送/打包/升级 2.0.0 生产）需用户明确确认；若发布，建议先按 `./scripts/kb_ver.sh` 推一个修订号并补 CHANGELOG 再走发布流程。
2. **W-54 / S-561 其它部署清洗**：本机已安装 2.0.0 数据只读盘点**可疑行 0**、旧 manifest 0，本机无对象可清；本批未改任何历史数据。若其它部署（NAS，未访问）或旧备份需要清洗，需用户确认清洗口径（先备份 + 幂等 + 清洗审计、不静默改审计原文），再按最小前进迁移实施。
3. **S-562 第 3 条（会话写入层原子化）**：W-53 只做 1+2；`_result_run_is_current` 复核通过到 `append_message` 之间仍非同一事务（极小窗口），彻底消除需在 conversations 写入层加 expected run 校验（如 `append_message(expected_run_id=...)` 与读改写同锁）并处理直接写作；影响面较大，**未做、待用户确认是否接受改会话写入边界**。
4. **S-566 方案 B（公开历史重写）**：未做（评估不建议：涉 28 个首父提交/89 文件/153 标签、需强推）；当前树已无阻断项，公开历史仍含旧内网地址（非凭据）。是否做历史级清除待用户决定。

## 4. 风险/边界提醒

- 本批验证均为离线测试/桩（未真实调模型成稿）；未做真实浏览器复测（W-51～W-53 不涉及前端模板改动）。
- 已安装生产 2.0.0 仍是发布时版本，本批修复未部署。
- 未启停任何服务、未改端口/配置/数据/数据库/版本；未推送、未打包、未访问 NAS。
