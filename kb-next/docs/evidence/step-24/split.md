# 文档管理拆分：目录管理与文章管理（2026-12-21）

## 用户要求

2026-12-21 22:30 左右，用户指出文档管理应分成两部分：

- **目录管理**：管理文件夹（新建、重命名、移动、删除）；
- **文章管理**：管理文章（添加、删除、重命名），不提供修改正文；重名用重命名处理。

## 实现

### 页面（`templates_user/main.html` + `static_user/ui-v2/docs.css`）

- 文档管理页顶部新增两个分区标签：**文章管理（默认）** 与 **目录管理**。
- **文章管理**：平铺列出文档库全部文章，不要求先进入目录；显示名称、所在目录（路径）、大小、入库状态、更新时间；支持关键字、状态（含「未入库」归档类）、目录范围筛选、每页 200 篇的「加载更多」。行内操作是详情/知识页/重处理（按状态）、**改名**、**删除**；批量区保留移动、查重、删除、更新知识库、已下架恢复。
- **目录管理**：保留目录树；右侧只列当前层的子目录（文章数含子目录、子目录数），操作是进入、**文章**（跳到文章管理并只看该目录）、改名、移动、删除。删除只允许空目录（含空的子目录）；有文章时明确拒绝并提示去文章管理处理，避免目录操作连带删文章。
- 上传目标变成**明确的一个文件夹**（默认文档库根目录，可更改，不再因浏览目录而漂移）；目录管理有「上传到本目录」。改名/移动目标目录时，上传目标和文章目录范围会跟随更新；删除目标目录时目标回到根目录。
- 补上文档页行内按钮的委托事件（旧页的 `data-fsact`/`data-act` 只有标记没有处理），目录与文章共用同一入口。
- 补挂下方「入库进度与来源」面板的 `ds*` / `ar*` 内联按钮到 `window`（此前按钮点击找不到函数，见 S-444）。

### 接口

- 新增 `kb_core/knowledge/doclist.py`：
  - `list_files(dir_path, q, status, sort, limit, offset)`：跨目录列出全部文章；合并 docindex 快照、状态映射与磁盘上非文档类型的「已归档」行；返回计数与分页。
  - `remove_empty_dir(path)`：只删除空目录（含空的子目录）；有文件时报错。
- `routes_docs.py` 新增：
  - `GET /api/fs/all`（`dir`/`q`/`status`/`sort`/`limit`/`offset`）；
  - `POST /api/fs/rmdir`（只删空目录）。
- 现有上传、改名、移动、删除、下架/恢复、查重、重建索引接口不变；文章/目录两个分区分别使用 `AF.sel` 与 `FS.sel`，选择状态互不串。

## 验证

| 检查 | 结果 | 证据 |
|---|---|---|
| `kb-next/scripts/check.sh` | **819 passed + 73 passed，EXIT=0** | `check-split.txt` |
| 新后端定向测试 `test_doclist.py`、`test_docs_split_routes.py` | 3 passed | `pytest` 输出；提交记录 |
| `tools/ui/docs_check.py`（dev 18765） | `== DOCS: OK ==` | `ui-docs-check-split.txt` |
| `tools/ui/audit.py --pages docs`（dev 18765） | 17 档 `== FAIL: 0 ==` | `ui-audit-docs-split.txt` / `.json` |
| 开发实例 UI E2E | 目录新建/改名/移动/删除；文章上传/改名/移动/删除；目录「文章」筛选与「看全部」；控制台 0 错误 | `/tmp/docs_split_e2e.py`、`/tmp/docs_split_move_e2e.py`、`/tmp/docs_target_follow.py`（本机测试脚本，未入仓库） |

### 截图

- `docs/screenshots/docs-split-20261221-articles-desktop.jpg`
- `docs/screenshots/docs-split-20261221-dirs-desktop.jpg`
- `docs/screenshots/docs-split-20261221-articles-mobile.jpg`
- `docs/screenshots/docs-split-20261221-dirs-mobile.jpg`

## 边界

- 未改文章正文，也没有加入在线编辑。
- 未改旧站菜单/页面、旧站业务代码；未改生产 `kb-next`/网关、未改版本、未打 FPK、未推镜像。
- 远程入口（用户 22:31 提出）仍需单独接生产入口并做远程上传验证；本轮只在开发实例验证，不能当作远程可用。
- 文章/目录的「移动」保留为已有功能；删除目录仅限空目录，删文章才可选择只下架或连磁盘删除。
