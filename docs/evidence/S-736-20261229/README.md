# S-736 工程记录（2026-12-29）：文档管理「上传文章」页签换成「外部采集」（四类只读）

## 现象

文档管理页签为 文章管理 / 目录管理 / WPS文档 / 上传文章；用户要求「上传文章」不放在文档管理（后续 S-737 移到左侧母菜单），原位置改为「外部采集」，下面分 行业标准 / 学术文献 / 法律法规 / 技术规范 四个二级分栏。

## 改了什么

- 新壳后端新增 `kb-next/src/langbot/pkg/product/web_user/routes_extlib.py`（只读，复用 `extlib.store`）：
  - `GET /api/extlib/docs?cat=std|lit|law|spec&limit=1..500`（缺省 std），返回 `docs` / `count`；
  - `GET /api/extlib/stats` 返回四库每类 docs / chunks / current / pending / superseded；
  - `GET /api/extlib/doc?id=&cat=` 返回元信息 + 原文切片 + 中文译述（详情弹窗用）；
  - extlib 模块缺失或读取失败返回 503 + 可读错误，不拖垮页面；`web_user/__init__.py` 注册。
- 网关 `kb-next/gateway/kb_gateway.py`：`is_shell_docs_api` 只对带 `X-KB-Shell: 1` 的请求放行 `/api/extlib/*`；旧站外部采集页（含采集/审核/删除写接口）仍走旧站。
- 新壳 `kb-next/src/langbot/templates_user/main.html`：
  - 页签「上传文章」→「外部采集」（`docsTabExt`，计数显示四库总数）；
  - 外部采集分区 `docsPaneExt`：四个二级分栏 + 文档表（名称/标准号/发布方/实施日期/状态/查看原文 + 来源链接），默认行业标准，可刷新；
  - 原文详情弹窗：元信息 + 来源链接 + 分段原文；
  - 文档管理里上传页签、上传拖拽区和文件选择器移除，文案不再指向「上传文章」；`/api/fs/upload` 后端、上传 JS 与已上传数据保留，供 S-737 移到母菜单复用；
  - 文档管理标题改为「文章，目录与采集」。
- 样式 `kb-next/src/langbot/static_user/ui-v2/docs.css`：外部采集二级分栏/表格/详情与移动端卡片样式，并纳入其它分区同样的贴底 flex 布局。
- 巡检同步：`tools/ui/docs_check.py`（上传断言改为外部采集断言，并保存预览截图）、`tools/ui/docs_embed_check.py`（TABS 改 ext）、`tools/ui/capture_release_screenshots.py`（改截外部采集）。`docs_check.py` 里已迁到「系统设置 → 资料目录」的 `#dsPanel` 旧断言改为仅旧布局出现时才查。
- 版本 2.0.94，CHANGELOG / README / README.en 同步。
- **2.0.95（用户验收反馈）**：`docs.css` 把四个二级分类按钮从三行压成 32px 单行（名称 + 篇数胶囊，说明改 `title` 悬停提示），选中「外部采集」时页签下沿与按钮框无缝相接（`body.docs-tab-ext`：tabs 下边距 0、选中页签去底边框/底圆角并向下叠 1px、按钮框去顶圆角），mobile 保持 2×2；docs.css 资源版本 `20261229a`；`docs_check.py` 新增「二级按钮比主分区页签矮一截」「按钮框与外部采集页签连成一体」断言。

## 验证（隔离 dev 实例 127.0.0.1:18765，kbp.sh dev；数据副本：lancedb 91M + 12 份示例文档，不动生产）

- `kb-next/.venv/bin/python -m pytest tests/product/test_extlib_docs_routes.py tests/product/test_gateway.py -q` → **12 passed**（pytest.txt）。
- `GET /api/extlib/stats`：std 53 / lit 20 / law 38 / spec 23 篇；`GET /api/extlib/docs?cat=lit&limit=2`、`GET /api/extlib/doc` 正常返回（数据与生产副本一致）。
- `KB_WEB_BASE=http://127.0.0.1:18765 ./venv/bin/python tools/ui/docs_check.py` → **== DOCS: OK ==**（docs-check.log；覆盖 1440/1024/390/320，检查页签顺序、四分类、默认行业标准、列表、原文弹窗、无横向溢出、无控制台报错）。
- `tools/ui/audit.py --quick --pages docs` → **== FAIL: 0 ==**（audit-docs.log，6 档 × 文档页）。
- 截图（docs/shots 同步归档在本目录）：`docs-ext-1440.png`、`docs-ext-detail-1440.png`、`docs-ext-390.png`。
- **2.0.95 复验**：dev 18765 `docs_check.py` → **== DOCS: OK ==**（`docs-check-2.0.95.log`，含新增两条断言）；`audit.py --quick --pages docs` → **== FAIL: 0 ==**（`audit-docs-2.0.95.log`）。

## 未做 / 边界

- 本机生产（2.0.77）与飞牛（2.0.93）**未部署**本次改动：本次只在主线仓库提交 + 隔离 dev 实例验证；尝试只读探测飞牛 SSH（22 端口）超时（Operation timed out），随后未再动 NAS。待用户验收后再按流程发版升级。
- 未做采集、审核、删除、采集设置、立即采集等写操作（仍只在旧站外部采集页）；未改「语义检索并到知识图谱」「上传文章进母菜单」（S-737 等后续条目）。
