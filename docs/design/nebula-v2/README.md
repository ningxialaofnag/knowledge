# 深空知识星云 v2 · 设计提案（待确认）

2026-12-15。运行版本仍为 **0.0.79**，本轮只出**静态高保真 + 技术方案**，
没有改应用代码、后端、RAG、入库逻辑，未安装 cosmos.gl，未推送镜像。

![后台总览](previews/01-admin-overview-1440.png)

![全局星云](previews/02-nebula-global-1440.png)

![聚焦节点](previews/03-nebula-focus-1440.png)

## 文件

| 文件 | 内容 |
|---|---|
| `previews/01-admin-overview-1440.png` | 后台整体（管理台 / 知识概览）高保真 |
| `previews/02-nebula-global-1440.png` | 全局星云：L0 星域 + 23 个 L1 主题星系，默认只显示 L0–L1 骨架 |
| `previews/03-nebula-focus-1440.png` | 聚焦节点：唯一暖色选中星、1 跳弯曲光丝、右侧文档抽屉 |
| `DESIGN.md` | 参考视频拆解、设计令牌、三屏构成、组件选型、响应式规则 |
| `PLAN.md` | 技术方案：现有接口实测、L0–L4 映射、cosmos.gl 架构、性能/验收/风险、五步计划 |
| `tokens.css` | 可直接复用的设计令牌与基础样式 |
| `admin.html` / `nebula-global.html` / `nebula-focus.html` | 三张稿的 HTML 源（Chromium 1440×900 无头渲染） |
| `reference/` | 用户参考视频的抽帧与联系表（原视频 28s；本地参考，按 `.gitignore` 不入库） |

## 核心结论

- **全局安静、有层次**：近黑 `#05070d`；2 个知识域为低亮蓝紫气团，23 个主题星系为冷白小星；
  全局只标 4 个 L1 + 2 个 L0；L2 缩放后才出现，L3 聚焦后才展开。环境星尘是氛围层，**不是 L3 数据节点**。
- **唯一暖色**：只有当前选中节点是暖金；其余关系是低透明弯曲光丝，选中 1 跳才亮、2.8s 缓慢脉冲。
- **后台克制**：一个冷青强调色；单色图表；1px 细描边、轻阴影、大留白；侧栏只有当前项高亮。
- **组件最小集**：`@cosmos.gl/graph`（本地 bundle）+ 现有 Flask/原生 JS + CSS 令牌；
  首版不引 deck.gl、React、Three、UI 组件库或外部字体 CDN。
- **不改后端**：只读现有 `/api/nebula/tree`、`/api/nebula`、`/api/nebula/list`、
  `/api/nebula/detail`、`/api/nebula/search`、`/api/graph`、`/api/stats`。
  首屏不拉全量 31.6 MB 图；万级节点仅在第 5 步用现有 `/api/graph` 做基准。

## 静态稿里用到的真实数据

- 2 个知识域 / 23 个主题星系 / 31,612 节点 / 163,122 关系（`/api/nebula/meta`, `/api/nebula/tree`）。
- 后台：5,818 有效文档、31,612 节点、163,122 边、18,593 对话（`/api/stats`）。
- 聚焦抽屉选中：`附件2 网络安全和信息化项目费用编制`；`degree=217`、`ent_total=44`、
  `siblings=425`、`related=12`（`/api/nebula/detail` 实测）；样张展示 Top 8 实体与 4 篇相关文档。

## 本轮不做

- 不安装/接入 cosmos.gl（第 2 步才做 300 节点 demo）。
- 不改任何运行代码、后端接口、数据口径或入库逻辑。
- 不出手机/平板成图；断点规则已在 `DESIGN.md` 定好，方向确认后出 390/768 样张。
- 不 push、不发布。等确认方向后再进入第 2 步。
