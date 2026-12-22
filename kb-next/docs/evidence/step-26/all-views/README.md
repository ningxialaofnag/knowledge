# 图谱多视图覆盖与回切镜头修复（S-454）


> **2026-12-22 08:06 验收收口**：用户已确认验收，文档管理升 **1.2.0**（`ebc9e46`），图谱升 **1.3.0**（`7907798`）；见 [production-1.3](../production-1.3/README.md)。下面 07:56 的记录是验收前证据。

2026-12-22 07:56 · 生产已更新（静态文件直读），版本仍 **1.1.0**；1.2/1.3 收口暂停，等用户复核。

## 用户反馈

2026-12-22 07:05 左右用户复核后指出：

- 「知识图谱里面好多张图，你也就改了一张图」——只有关系图（`view=focus`）做了浅色外壳、缩放和巡航；总览、文档仍是整页深色、无缩放/巡航，对话页签也不自动巡航。
- 「改的这一张图……卡在了这个位置」——切到总览/文档再切回关系图，镜头停在上一次的 215%，自动巡航也不会重新开始。

## 复现（修复前，浏览器实测）

1440 宽度，从 `/?page=nebula` 进入关系图，等自动巡航拉近后切「总览」再切回「图谱」：

```text
initial     {view: focus,   zoom: 1,    cruise: true}
after cruise{view: focus,   zoom: 2.15, cruise: true}
overview    {view: overview,zoom: 2.15, cruise: false}
back focus  {view: focus,   zoom: 2.15, cruise: false}
```

**根因**：切页签只调用了 `relStopCruise()`，没有清掉 `REL.cam`，回到关系图时也没有重新启动自动巡航；于是相机保留上一次的缩放，页面看起来卡住。

## 修复

- **所有图谱视图统一**：`view=overview`（总览）、`view=library`（文档）也接入浅色页面 + 深色图卡、缩放/适应工具和自动巡航；`对话`页签继续复用关系图的类型筛选，自动巡航只走当前可见节点，不清理筛选。
- **镜头**：新增总览/文档镜头（`STAR`），地图卡宽 1400px（没有常驻右侧关系面板，图卡用满整宽）；按钮、滚轮、桌面拖拽、手机单指拖动/双指捏合、适应、巡航都生效；默认进入后自动巡航并在停留时保留很小呼吸。
- **回切修复**：`applyView` 在进入关系图/总览/文档时重置对应相机；切回关系图会回到 100% 并重新巡航；关系图自动巡航只走 `relDisplayNodes()` 可见节点，保留「对话」或手动类型筛选。
- **手机**：总览/文档的图下工具条也显示；星图画布用画布内相机（不缩放 canvas，点击/触摸命中坐标不偏）；`prefers-reduced-motion` 与「减少动效」下不会自动巡航。
- **布局**：新增 `.stage-wrap` 裁剪 1440×900 舞台，避免图卡/隐藏面板的布局宽度进入根文档 `scrollWidth`；三张图的卡框伪元素限定在 `view-pane`，不再误挂到 `body`。
- 非嵌入的独立 `/nebula/universe/` 仍保持原深空页，未加入新控件。

## 自动巡检

| 入口 | `nebula_check` | `graph_touch_check` |
|---|---|---|
| 核心直连（127.0.0.1:8765） | **217 ok / 0 FAIL** | **20 ok / 0 FAIL** |
| 平时 LAN 入口 | 总览/文档/对话/回切专测 **36 ok / 0 FAIL**；主巡检 1440/1280/390 **79 ok / 0 FAIL** | **20 ok / 0 FAIL** |

新增关键断言：

- 总览、文档进入即自动巡航；浅色页面 + 深色图卡；标题/工具/图内标签位置正确。
- 两页放大、适应、暂停/恢复、真实滚轮、桌面真实拖拽都会改变镜头并接管巡航。
- 切到总览再回关系图：`zoom < 1.08` 且 `cruise=true`，相机 inline transform 已清除。
- 「对话」页签保留 `typeFocus`，自动巡航在筛选内运行。
- 手机总览默认巡航、工具条可见、单指拖动平移并停止巡航、放大按钮生效；手机文档默认巡航；触控 20 项全过。
- 系统/UI 减少动效下，总览/文档也不自动巡航。

其它验证：

- `kb-next/scripts/check.sh`：**820 + 73 passed，EXIT=0**（`check-820-73.txt`）
- `tools/pycheck.py`：**202 个文件，OK**（`pycheck-202.txt`）
- `tools/ui/audit.py`：全量 **FAIL: 0**（`ui-audit-full.txt`）
- `node --check`：`universe.js` OK

## 证据

- [核心 217 项](nebula-core-217.txt)
- [核心触控 20 项](touch-core-20.txt)
- [真实入口星图 36 项](real-entry-nebula-stars-36.txt)
- [真实入口主巡检 79 项（3 档）](real-entry-nebula-main-79.txt)
- [真实入口触控 20 项](real-entry-touch-20.txt)
- [check 820+73](check-820-73.txt)
- [pycheck 202](pycheck-202.txt)
- [全量 UI 审计 FAIL:0](ui-audit-full.txt)

截图（`docs/screenshots/`）：

- [总览 1440](../../../../../docs/screenshots/graph-all-views-20261222-overview-1440.jpg)
- [文档 1440](../../../../../docs/screenshots/graph-all-views-20261222-library-1440.jpg)
- [总览 1024](../../../../../docs/screenshots/graph-all-views-20261222-overview-1024.jpg)
- [文档 1024](../../../../../docs/screenshots/graph-all-views-20261222-library-1024.jpg)
- [总览 390](../../../../../docs/screenshots/graph-all-views-20261222-overview-390.jpg)
- [文档 390](../../../../../docs/screenshots/graph-all-views-20261222-library-390.jpg)

## 边界

- 版本未动（仍 **1.1.0**）；文件为静态直读，无需重启，已从真实 LAN 入口验证。
- 用户此前已在确认面板选过「两个都验收通过」，但 07:05 复核指出这两类问题，因此 1.2/1.3 收口重新暂停；本轮不宣称完成、不升版。
- 独立深空页仍不提供新控件；这与之前的边界一致。
