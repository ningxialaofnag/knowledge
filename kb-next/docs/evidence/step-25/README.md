# 知识图谱改版：浅色外壳 + 深色图区、方向与多向联动

> 2026-12-22 04:22 用户追加：关系图需要缩放与自动巡航（参考视频）。本目录为第一轮浅色/方向交付；追赶轮见 `../step-26/`，本目录保留不改。

2026-12-22 03:40 · 用户「第三件事」交付。生产已生效，待用户验收；版本仍 **1.1.0**。

## 用户口径

- 2026-12-22 00:25 左右：知识图谱「整个是个暗色」有问题；「图谱的这部分可以是暗色，其他部分就不应该是暗色」，与浅色架构/菜单不协调；图的部分「还是不科学」「没有多方动起」。
- 用户随后明确拒绝在选项里选择：「怎么改我也没想好，你让我选，我根本没法儿选」。
- 本次由实施方定方案并落地：**页面信息层和右侧面板浅色，只有星图/关系图画布深色；关系图按「有方向、点节点多向联动」改**。

## 交付内容

### 1. 浅色外壳、深色图区

- 新增 `kb-next/src/langbot/static_user/universe/embed-light.css`，只在嵌入模式（`html.embed`）生效；独立打开 `/nebula/universe/` 仍是原深空页。
- 聚焦关系图（默认）：
  - 页面底、页面内顶栏/标签、场景控制、标题说明、面包屑、右侧关系面板、观测侧栏、关系类型/节点类型 chips、阅读器/知识页详情全部改为主站浅色材质；
  - 只有中心关系图画布保留深色，并用 `clip-path` 收成 `344px..838px` 的圆角图卡片，带浅色外框与阴影；
  - 右侧关系面板仍是可搜索、节点详情、关联文档的独立面板，但不再通体深色。
- 手机（iframe 内宽 ≤900）：
  - 页面、标签、标题、检索、详情、列表改浅色；
  - 只有 `#m-graph` 星图画布保持深色。
- 总览/文档星团属于整块星图画布，仍保持深色（本次把它们视为「图的部分」），但顶栏的内部导航、场景控制、观测侧栏均已浅色。
- 外层壳 `kb-next/src/langbot/templates_user/main.html` 的图谱说明由「深色知识星图」改为「关系网络与知识星图」，菜单名仍为「知识图谱」；`universe.js` 缓存查询更新为 `?v=20261222a`。

### 2. 关系图科学化 / 多向联动

- **方向**：有向关系画箭头（全图约 555 条有向边，对称关系 `co_occur/related/same_as/共现/相关/同义/对立` 不画箭头）；选中/悬停或按类型筛选时，相关箭头加粗提亮。
- **聚焦邻居**：点/搜节点后，只显示选中节点及其直接邻居和一个中心化的关联网络；点邻居可继续走；点「全图」回到整张网络。图卡内的关系继续只由真实 `/api/nebula` 数据驱动。
- **入/出分组**：右侧详情按「它指向 / 指向它 / 双向关联」分组，附各自计数、关系类型、权重条；组内点邻居继续聚焦。
- **关系类型筛选**：以「全部 / 属于 / 包含 / 负责 / 实施…」按钮筛选整图，只留这些关系及两端节点；「全图」/「全部」还原。
- **摘要/文案**：摘要实时显示当前筛选、聚焦对象、直接关系数和「箭头 = 有向关系」。
- **调试 API**：`window.__KHUniverse.rel()` 增 `edgeFocus`；`relTop(n)` 返回按全库关联排序的节点样本（供 UI 巡检使用）。

### 3. 巡检适配

- `tools/ui/nebula_check.py` 重写为当前新壳口径（不再要求已不存在的 `body.graph-page`/全屏 iframe/整页深色）：验证外壳浅色、iframe 在当前内容区、深色图卡/浅色面板、9 个外宽、手机深色仅星图、观测侧栏浅色、桌面节点聚焦/方向分组/关系筛选/全图还原、菜单进入不跳走。
- `tools/ui/theme_check.py` 仅更新图谱段；其余旧断言（agent iframe 路径、已下线 conv/extlib、旧菜单、cmdk 触发器等）在本步外，记录为 `docs/ISSUES.md` S-449。

## 验证

| 项目 | 结果 | 证据 |
|---|---|---|
| `tools/ui/nebula_check.py --shots` | 143 项 ok / 0 fail；9 个外宽；截图在 `shots/ui-v2/graph-light/` | `nebula_check.txt` |
| `tools/ui/audit.py --pages nebula` | 17 档全 ok，FAIL: 0 | `ui-audit-nebula.txt` |
| `tools/ui/audit.py`（全量） | **17 档 × 8 页，FAIL: 0** | `ui-audit-full.txt` |
| `kb-next/scripts/check.sh` | 820 passed + 73 passed，EXIT=0 | `check.txt` |
| `tools/ui/docs_check.py` | 63 项 ok，DOCS: OK（外壳标题改动未影响文档页） | `docs_check.txt` |
| `tools/ui/matrix.py --pages nebula` | 320/390/768/1024/1440 五档均 overflow=0 off=0 | `ui-matrix-nebula.txt` |
| `tools/pycheck.py` | 201 文件 OK | `pycheck.txt` |
| `tools/ui/theme_check.py` | 旧脚本多处过期（本步只更新图谱段）；1440 一轮 46 ok/8 fail 后因 `cmdk-trigger` 超时中止，与本次图谱改动无关 | `theme-check-known-stale.txt` |
| 生产服务 | 四服务 active；核心 `/api/version` = 1.1.0 / `1106aac`；模板/静态文件由磁盘读取，无需重启；App Center running | — |

截图（`docs/screenshots/`）：

- `graph-light-20261222-desktop-1440.jpg`（桌面 · 浅色页面 + 深色关系图卡）
- `graph-light-20261222-focus-1440.jpg`（桌面 · 点节点聚焦邻居 + 方向分组）
- `graph-light-20261222-mobile-390.jpg`（手机 · 浅色页面 + 深色星图）
- `graph-light-20261222-tablet-1024.jpg`（平板 · iframe 内宽 898 走窄屏星图）

## 备份与回退

- 改前备份：`backups/kb-next-graph-pre-20261222-0250/`
  - `static_user/universe/`（全部页面 CSS/JS/HTML，改前）
  - `ui/main.html`、`ui/nebula_check.py`（改前）
  - `state-before.txt`
- 回退：把备份 `static_user/universe/` 拷回 `kb-next/src/langbot/static_user/universe/`，`ui/main.html` 拷回 `kb-next/src/langbot/templates_user/main.html`，下一次请求即生效（模板 mtime 缓存/静态文件直读）；无需重启。旧站入口/文件管理器回退仍用 `backups/kb-next-docs-switch-20261221-2307/`。
- 本次未改数据库、后端 API、图谱构建/入库 worker、版本源、systemd、端口；未推镜像、未打 FPK。

## 提交与边界

- 代码工作树经自动快照提交：`a8bb8f2`（03:00）、`1106aac`（03:30）；交接与证据见后续 `kbc.sh` 提交和 `docs/HANDOFF.md`。
- 仍在范围外/未做：`theme_check.py` 其他旧断言清理（1440 一轮即 8 项）；总览/文档星团是否也要把画布缩进浅色页面；节点拖动/多布局（用户所说的「没有多方动起」若指此项，后续再补）；版本号升级与安装包/镜像。
- 用户尚未手机/电脑验收；**不宣称完成**。
