# P0 阶段完工卡 — 运行态校准与施工准备

- 阶段：P0（2026-12-24）
- 任务：T0-1 基线事实与回退点；T0-2 兼容桥预检；T0-3 运行态切回个人 1.6.6；T0-4 范围、测试隔离与验收基线。
- 结论：**P0 过闸**，可进入 P1/T1-1。

## 1. 任务完成情况

| 任务 | 状态 | 证据目录 | 关键证据 |
|---|---|---|---|
| T0-1 基线事实与回退点 | done | `docs/evidence/kb2/P0/T0-1/` | 备份 `kb-backups/kb2-p0-20261224-142424`；切换前 8765 为旧 2.0 `e9f62df`、库 0080、kbx 22/52 条 |
| T0-2 当前数据兼容桥预检 | done | `docs/evidence/kb2/P0/T0-2/` | 0080 空合并 + 0081 恢复 `workflows.is_enabled`；数据副本启动、迁移、技能与检索通过 |
| T0-3 切回个人 1.6.6 | done | `docs/evidence/kb2/P0/T0-3/` | 撤回旧 drop-in；8765 运行 `rag-stack/kb-next` 1.6.6；14:30 追加重启网关清旧入口；四服务 active |
| T0-4 范围、隔离与 1.6.6 基线 | done | `docs/evidence/kb2/P0/T0-4/` | `SCOPE.md`、`skill-map.txt`、`isolation.txt` 8 passed、`ui-baseline.txt` FAIL:0、前后数据一致 |

## 2. P0 退出标准核对

| 标准 | 结果 | 证据 |
|---|---|---|
| 有可查回退点：旧 drop-in/unit、数据备份与校验、回退命令 | PASS | T0-1 README/commands；`kb-backups/kb2-p0-20261224-142424` |
| 1.6.6 在当前数据副本可启动，迁移不丢表现有表/技能/数据 | PASS | T0-2；当前库 0081；kbx 22/22/22/22、audit 52、writing_state 5 保留 |
| 全新数据根可启动/迁移 | PASS | T0-2 证据（全新库迁移） |
| 8765 运行个人 1.6.6（非旧 2.0 副本） | PASS | `/api/version` 1.6.6、commit 122e272；`/api/product/status` stage=step-16-user-shell；DropInPaths 空 |
| 四服务 active；8770/8765/网关与页面正常 | PASS | T0-4 `baseline-facts.txt`；`baseline-facts.txt` 中四服务全 active；写作页审计八页通过 |
| 现有 kbx 数据与技能未被删除 | PASS | T0-4 前后对照；22 条 meta、22 个 `/api/skills` |
| 不修改旧 2.0 副本 | PASS | T0-1/T0-3；`kb-writing2` 目录/分支未改 |

## 3. 测试与巡检

- `pytest` 隔离用例：8 passed（T0-4 `isolation.txt`）。
- UI 基线 `audit.py --quick`：6 档 × 8 页，末行 `== FAIL: 0 ==`（T0-4 `ui-baseline.txt`、`audit-baseline.json`）。
- 当前数据前后核对：docs=6548、workdocs=6548、chunks=152805；技能 22；kbx 各表计数一致（`baseline-facts.txt` 与 `data-after.txt`）。
- 运行态：`kb-api`、`kb-app-legacy`、`kb-next`、`kb-next-gw` 均 active；版本 1.6.6、库 0081。

## 4. 失败/延期与未决问题

- 无失败、无延期。
- 已知数据事实：9 个扩展技能已在当前数据中存在（4 任务 + 3 领域 + 小说/诗歌）；T1-3 先核对补齐、不重复建 id；T1-2 按规范核对 `grilling/jiancha` 的 kind 差异，不改 id/显示名/触发词/别名。
- 计划外事项：无。旧 2.0 副本/企业路线不纳入；2.0 外的能力只登记不顺手做。

## 5. 下一阶段

P1 技能资产与自装通道，从 T1-1 开始；T0-4 验收闭环已完成，P1 不等待用户逐条确认。
