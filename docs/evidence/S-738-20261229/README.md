# S-738 工程记录（2026-12-29）：知识图谱页重排（默认可读子图 + 自适应右栏 + 原生字号）

## 现象（用户 2026-12-29 截图反馈）

知识图谱页「太丑」：旧壳约 1334 宽的窗口里整页被缩得很小，右侧「WHAT YOU SEE / 类型高亮 / 关系类型 / 怎么用」挤成窄条、底半句被截断；图中一次画 835 节点 / 2,202 条关系，节点和线糊成一团。

## 根因

1. `nebula_data.py` 的抽样配额在真实数据涨到 835 节点 / 2,202 线后仍全部绘制并全显标签，且首次加载会自动巡航（放大到约 190%）；
2. 星图舞台固定 1440×900 后整页 `transform: scale()`：内容区约 1100 宽时 scale≈0.75，336px 右栏实际只剩约 250px，面板文字 6~9px；
3. 面板内容过长，固定高度下底部被裁切。

## 改了什么

- `kb-next/src/langbot/static_user/universe/universe.js`
  - 新增 `relPickSubset()` / `relRebuildDisplay()` / `relShowMore()`：默认子图实测 **148 节点 / 300 条关系**（`REL_DEFAULT_NODES=150`、`REL_DEFAULT_LINKS=300`；优先高度数并保留 8 个最近新增；边先保证每点至少一条，再按权重补满 300）。`REL.nodes/links` 仍保留服务端完整抽样（835 / 2,202），供搜索、点邻居与「显示更多节点」使用。手机端默认 90 节点 / 150 线。
  - 默认面板新增「显示更多节点」（每次 +150，最多展开抽样 835 个；全库 1,443 个可由上方检索），点击后重建子图并重置镜头适应新范围。
  - 桌面首次加载不再自动巡航（不再一进来就扎进高倍局部）；手动「巡航」与手机端既有自动巡航保留。
  - 标签按缩放分级显示（约 6 / 10 / 14 / 20 / 30 个），放大后从视口内节点按度数动态取标签。
  - 新增 `layoutEmbedStage()`：按真实 CSS 像素重算左栏（176~246px，随内容区 19%）、右栏（272~336px，随 29%）、图卡（剩余空间），并把坐标写入舞台 CSS 变量；同时计入舞台在 iframe 内居中产生的 `offX/offY` 留白，使顶部嵌入导航、面包屑与图卡在 1440/1334/1270 等窗口都不重叠。
  - 默认面板精简为：标题 + 「图中 N 节点 / M 条关系」+ 节点类型图例 + 关系类型（前 6 类）+ 显示更多；长说明移到左栏提示，详情/搜索时再展开并在面板内滚动。节点类型/关系类型计数改为按当前显示子图统计。
  - `window.__KHUniverse.rel()` 增加 `displayNodes / displayLinks / displayLimit`，新增 `relShowMore()` 测试接口。
- `kb-next/src/langbot/static_user/universe/embed-light.css`
  - 深色图卡 `clip-path` 与 `::before` 边框改读 `--frame-left/right/top/bottom` 变量；右栏/观测侧栏/工具栏/底栏位置宽度改读 `--panel-* / --tools-* / --foot-*` 变量。
  - 关系面板、观测侧栏、左栏说明、内部导航（总览/图谱/文档/对话）用 `--ui-scale` 反比例放大到正常可读字号：面板正文约 12~13px、标题 20px、搜索框 13px、按钮 12.5px；胶囊按钮 30px 高、按钮 34px 高。
  - 默认节点类型图例改为 4 列网格，两行排完 7 个胶囊；「显示更多节点」与计数一行显示；默认面板在一屏内完整显示（1280×800 / 1270×825 / 1440×900 均校验 `bodyScroll <= bodyClient + 4`）。
- `kb-next/src/langbot/static_user/universe/universe.html`：资源版本 `embed-light.css?v=20261229a`、`universe.js?v=20261229b`。
- `tools/ui/nebula_check.py`：同步新的实现口径——clip-path 改动态校验；新增默认子图上限（≤160 节点/≤320 线）、右栏宽度 ≥270px、标题/胶囊/摘要实际字号（按舞台比例换算）、默认面板不截断、1440 默认 `zoom=1` 且不自动巡航、显示更多会扩充子图、全图还原按 `displayNodes` 校验等断言。

## 验证（隔离 dev 18765，真实图谱数据副本）

dev 数据根 `kb-next-dev/kb-root/data/graph.json` 放入生产存储中的 `graph.json` 只读测试副本（835 节点 / 2,202 条关系，全库 1,443 / 6,354；数据目录不进 git），用于复现用户的大数据形态。

- `tools/ui/nebula_check.py --sizes 1440x900,1270x825,390x844 --main-only` → **== NEBULA: OK ==**（含右栏宽度 ≥270、字号、默认子图 ≤160/≤320、默认面板不截断、显示更多、全图还原、左右栏不重叠、观测侧栏开关、手机主题/触控控件等）
- `tools/ui/nebula_check.py --sizes 1440x900 --shots`（全量，含标签 LOD、总览/文档/对话星图、减少动效）→ **== NEBULA: OK ==**
- `tools/ui/audit.py --quick --pages nebula,upload,docs` → **== FAIL: 0 ==**
- `tools/ui/audit.py --profiles 1440x900,1334x900,1270x825 --pages nebula` → **== FAIL: 0 ==**
- 截图（本目录）：`1440x900_nebula.png`、`1334x900_nebula.png`、`1270x825_nebula.png`、`390x844_nebula.png`、`focus-node-detail-1440.png`（选中节点后的直接关系网络）
- 日志（本目录）：`nebula-check-main.log`、`nebula-check-full-1440.log`、`audit-quick-nebula-upload-docs.log`、`audit-old-shell-widths.log`

## 未做 / 边界

- 本机生产（2.0.77）与飞牛（2.0.93）**未部署**本次改动；待用户验收后按流程发版升级。
- 未改后端 `/api/nebula` 的抽样上限（仍返回 835 个节点 / 2,202 条线）；默认子图是在前端从该抽样中再收窄到 148 / 300，「显示更多」最多展开这 835 个抽样节点，全库 1,443 个节点可由搜索命中。未改全库图谱统计口径。
- 未改 S-737 上传文章页（用户要求先改图谱，上传页问题之后再谈）；未改语义检索二级页的检索/问答逻辑。
