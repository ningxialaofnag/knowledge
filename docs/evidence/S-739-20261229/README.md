# S-739 工程记录（2026-12-29）：知识图谱页嵌入桌面改为等比铺满

## 现象（用户 2026-12-29 截图反馈）

S-738 之后知识图谱页仍存在：
- 顶部留一大块空白，整页上下撑不满（1334×1032 窗口）；
- 底部「全图 / 巡航 / 上次同步」被切在图框圆角之下；
- 左栏说明文字叠在一起，中间星图挤成一团、挤在左下角落。

复现（隔离 dev 18765，真实 835 节点 / 2,202 条关系副本）：嵌入区为 1032×866，但舞台仍按
`Math.min(1032/1440, 866/900)` 缩成 1032×645，上下各留 111px；`layoutEmbedStage()` 仍按旧的
固定常量算顶部/底部，导致底部控制条 `--foot-b: 4px` 被压在图框外，左栏 196px 宽下说明 5~6 行堆叠。

## 根因

1. `fitStage()` 对桌面嵌入仍用 contain 缩放（`Math.min`），当 iframe 高度大于 1440×900 比例时上下留白；
2. `layoutEmbedStage()` 用 `topCss=100`、`bottomCss=62`、`--crumb-t: 64/s` 等固定常量，未按铺满后的可见边缘换算；
3. 舞台铺满后左栏最小宽度 176px 偏窄，说明与提示语在词中断行；
4. 右栏默认固定撑满高度，默认内容少时留大片空白；默认分节间距在 1280×800 下略超一屏。

## 改了什么

- `kb-next/src/langbot/static_user/universe/universe.js`
  - `fitStage()`：嵌入桌面（>900px）改为 `Math.max` cover 等比铺满；仅嵌入桌面生效，独立页/手机仍 contain。
  - `layoutEmbedStage()`：按可见边缘 `navCss/crumbCss/footCss` 换算 `--nav-t/--crumb-t/--foot-b`，`offX/offY` 为负时同样按可见边缘；左栏最小宽度 176→196px。
  - `relUpdateSummary()`：嵌入桌面左栏说明压成两段短句（「图中 N 节点 / M 关系；全库…」+「点节点看直接关系；其余可检索或『显示更多节点』」）。
  - resize 时除 `REL.cam.desktop` 外同步重置 `STAR.cam.desktop/mobile`，总览/文档星团按新图框重新适应。
- `kb-next/src/langbot/static_user/universe/embed-light.css`
  - `.primary-nav` 顶部改读 `--nav-t`；面包屑隐藏与 eyebrow 重复的「L1 · 真实关系」；
  - 右栏默认 `bottom:auto; max-height:calc(100% - panel-t - panel-b)` 按内容收口，详情/检索变长时由 `#rel-body` 内部滚动；
  - 左栏提示语 `word-break: keep-all`；默认面板分节间距收紧（1280×800 一屏不截断）；
  - 底部控制条垂直居中。
- `kb-next/src/langbot/static_user/universe/universe.html`
  - 提示语缩短；资源版本 `embed-light.css?v=20261229d`、`universe.js?v=20261229g`。
- `tools/ui/nebula_check.py`
  - 新增断言：舞台等比铺满、内容区无上下留白；图框顶部留导航、底部留控制条且尺寸用满；内部导航与面包屑在图框上方且完整可见；全图/巡航/同步在图框下方且不被切；左栏说明与控制卡完整在视口内；默认面板按原生宽度显示（≥270px）。
  - `KB_NEBULA_DEBUG=1` 时打印壳/iframe/关键元素几何，便于定位。

## 验证（隔离 dev 18765，真实图谱数据副本）

- `tools/ui/nebula_check.py --shots`（全尺寸：1440×900、1280×800、1024×768、900×500、768×1024、390×844、320×568、844×390、1024×400）→ **242 项全过，`== NEBULA: OK ==`**；日志 `nebula-check-final.log`。
- `tools/ui/audit.py --pages nebula`（全 profile）→ **`== FAIL: 0 ==`**；日志 `audit-nebula-final.log`。
- 截图（本目录）：`1334x1032_nebula.png`（用户窗口，新壳内嵌）、`1334x1032_old-shell_nebula.png`（audit 旧壳同尺寸）、`1440x900_nebula.png`、`1280x800_nebula.png`。

## 未做 / 边界

- 本机生产（2.0.77）与飞牛（2.0.93）**未部署**本次改动；待用户验收后按流程发版升级。
- 未改后端 `/api/nebula` 抽样上限与全库统计口径；未改 S-737 上传文章页、语义检索二级页。
- 仅调整嵌入桌面（>900px）布局；手机/竖屏平板（≤900px）沿用既有简版，不再本轮范围。
