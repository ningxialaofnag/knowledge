# S-737 工程记录（2026-12-29）：上传文章进母菜单 + 语义检索并入知识图谱页

## 现象 / 需求

用户 2026-12-29 要求：「上传文章」放到左侧母菜单，替代「语义检索」的位置；「语义检索」合并到知识图谱页（或由开发者判断合适位置）。S-736 已把上传文章页签从文档管理移除、保留 `/api/fs/upload` 与上传 JS，等待迁入母菜单。

## 改了什么

- `kb-next/src/langbot/templates_user/main.html`：
  - 左侧母菜单第 3 项：`data-page="search"`「语义检索」→ `data-page="upload"`「上传文章」（图标 i-upload）。
  - 新增 `section#v-upload`（上传文章独立页）：页面标题 + 复用原上传整块（`#fsDest` 目标目录/更改上传文件夹/回到文档库、`#uploadWrap` 拖拽区、`#fsFileInput` 选择文件、`#fsDirInput` 上传整个文件夹、隐藏文件 input），进度面板 `#upPanel` 仍为全局浮层。
  - 删除独立 `section#v-search`，把语义检索（检索+问答）移入 `#v-nebula` 内的 `#nebulaPaneSearch`（保留 `id="v-search"` 以沿用 search.css）；`#v-nebula` 顶部新增二级切换 `#nebulaTabGraph / #nebulaTabSearch`（「知识图谱 / 语义检索」）与 `#nebulaPaneGraph`（iframe）/ `#nebulaPaneSearch`。
  - 路由：`PAGES` 增 `upload`、nebula 副标题改「关系网络 · 语义检索」；`go()` 把 `search` 别名映射到 `nebula` + `tab=search`；`nebulaTab(tab, fromGo, reload)` 负责切换、标题同步、iframe 懒加载、URL 同步（`?page=nebula&tab=search`）；`refreshPage()` 在 nebula 的检索二级页重跑检索，图谱二级页重载 iframe；DOMContentLoaded 读取 `tab` 参数；`upGoto()` 修复为先 `go('docs')` 再 `docsShowFiles(dir)`（否则从上传新页点「查看目录」只改文档页数据而不切视图）；`dirUploadHere()` 改 `go('upload')`。
  - 知识概览「语义检索」快捷按钮改为 `go('nebula',{tab:'search'})`。
- `kb-next/src/langbot/static_user/ui-v2/search.css`：新增 `#v-nebula` 二级切换与双 pane 布局（32px 分段切换；`#v-nebula.active` 撑满视口、iframe 弹性填充；窄屏高度 `100dvh - 80px`；检索 pane 内部纵向滚动）。
- 巡检/截图脚本同步：`tools/ui/audit.py`、`matrix.py`、`theme_check.py`、`a11y_check.py`、`shell_check.py` 页表/菜单断言改为「上传文章」；`capture_release_screenshots.py` 检索截图改走 `?page=nebula&tab=search`；新增 `tools/ui/upload_nav_check.py` 专项断言（母菜单、上传页结构、真实文件上传与清理、图谱页二级切换与检索、知识概览快捷入口、旧链接兼容、390 手机、控制台报错）。
- 版本 2.0.96，CHANGELOG / README / README.en / HANDOFF / ISSUES 同步。

## 验证（隔离 dev 实例 127.0.0.1:18765，kbp.sh dev，数据副本；测试上传文件已删除）

- `tools/ui/upload_nav_check.py` → **`== UPLOAD-NAV: OK ==`**（`upload-nav-check.log`，全项通过：八项菜单且第 3 项为上传文章；上传页目标目录/更改弹窗/选文件/上传整个文件夹/拖拽区；真实选择 txt 上传完成并在 `/api/fs/list` 查到；点「查看目录」进入文档管理；知识图谱页二级切换、检索返回结果、切回图谱；知识概览快捷按钮落到检索二级页；旧 `?page=search` 归一为 `?page=nebula&tab=search`；390 手机无溢出；控制台无报错）。
- `tools/ui/audit.py --quick --pages upload,docs` → **`== FAIL: 0 ==`**（`audit-upload-docs.log`，6 档 × 2 页）。
- `tools/ui/docs_check.py` → **`== DOCS: OK ==`**（`docs-check.log`，S-736 回归）。
- `tools/ui/audit.py --profiles 1440x900,1024x768,390x844 --pages nebula` → iframe 未出现「未铺开/越界/硬裁」，布局检查通过；`universe=True live=False` 及窄屏标签为 0 是因为 dev 数据副本 `/api/nebula/meta` 的 `total_nodes=0,total_edges=0`（副本未包含图谱数据），属于隔离环境数据，不是本次布局改动（`audit-nebula.log`）。
- 截图（同时归档在本目录）：`s737-upload-1440.png`、`s737-upload-390.png`、`s737-nebula-search-1440.png`。

## 未做 / 边界

- 本机生产（2.0.77）与飞牛（2.0.93）**未部署**本次改动；待用户验收后按流程发版。
- 未改 S-738（知识图谱页右栏被压窄、整页缩放和节点过密）；未改上传接口与入库流程；未改「知识图谱」菜单名称（仍在母菜单叫「知识图谱」，检索作为页内二级切换）。
