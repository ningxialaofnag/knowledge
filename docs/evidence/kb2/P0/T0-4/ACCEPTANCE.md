# T0-4 验收卡

- 任务：P0 / T0-4 个人版范围、测试隔离与验收基线
- 验收时间：2026-12-24 15:39 CST
- 实现闭环：☑ 只读盘点与范围清单　☑ 测试隔离说明与用例　☑ UI 基线　☑ 证据已存　☑ 已提交（见提交记录）
- 验收闭环：☑ 逐项 PASS　☑ ACCEPTANCE.md　☑ HANDOFF 已更新　☑ 看板已更新

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 2.0 保留 / 只读回归 / 不纳入三类清单 | PASS | `SCOPE.md` §1 |
| 八个菜单、渠道、模块现状 | PASS | `SCOPE.md` §2–§4；`baseline-facts.txt` |
| 13 种子与 22 条 `kbx_skill_meta` 逐项关系，不删除 | PASS | `SCOPE.md` §3；`skill-map.txt`（seed 缺 0、meta 多 9） |
| 测试写操作只用 `KB_TEST_ROOT`/临时根 | PASS | `isolation.txt`；8 passed；KB_DATA_DIR=/tmp/kb2-t04-isolation/data |
| 生产数据只读核对，前后一致 | PASS | `baseline-facts.txt` 与 `data-after.txt`：docs 6548、chunks 152805、技能 22 条、kbx 各表计数一致 |
| 1.6.6 UI 基线巡检，末行 `FAIL: 0` | PASS | `ui-baseline.txt`（6 档×8 页，48 项）、`audit-baseline.json`（fails=[]）、10 张截图 |
| 四服务 active、8765 为个人 1.6.6 | PASS | `baseline-facts.txt`；版本 1.6.6、commit 122e272、stage=step-16-user-shell |
| 不改业务代码/服务/端口/数据、不重启、不推镜像 | PASS | 本任务只写证据/文档；`git status` 仅证据与文档 |

## 发现与边界

- 当前 22 条元数据 = 13 个 1.6.6 种子 + 9 个已存在扩展；其中 4 任务包（writing/revise/review/polish-task）与 3 领域包（ehs/computer/legal-finance-expert）已在数据中存在。T1-3 先核对并补规范/样例，不重造同名 id。
- `grilling`、`jiancha` 在元数据中记为 `kind=task`；T1-2 只按规范核对，不改 id/显示名/触发词/别名。
- 未删除任何数据/技能/历史表；未改旧 2.0 副本；未改 `kbx_writing_state`。

## 未完成 / 阻塞

无。

## 下一任务

P1 / T1-1 通用技能包兼容规范（只有本任务验收闭环通过后才开始）。
