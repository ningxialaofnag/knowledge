# 智能写作：最近对话侧栏收起 / 展开（S-406）

日期：2026-12-20 21:00–21:38。用户要求：在“最近对话”处加入开关，点击把会话栏收进侧边，再点弹出，让对话框变大。

## 做了什么

- 在“最近对话”标题右侧新增 `#sideToggle` 按钮（面板图标，tooltip/aria-label 为“收起最近对话”）。
- 收起后在主区左上角保留“最近对话”门把手 `#sideOpen`；点击恢复。桌面独立页与嵌入页都支持，移动端仍用原有抽屉。
- 嵌入态（`html.embed`）的收起状态使用独立 `kb.embedSide*` localStorage 键，桌面收起时正文默认由 760px 放宽到 920px，输入区同步变宽。
- 在嵌入态首次加载侧栏由 264px 过渡到 248px 结束后，延迟 240ms 重算正文宽度，避免第一次量到过渡中的旧宽度。
- `#sideOpen` 的层级设为 50，高于正文左右拖拽条（45），避免 1024px 下被拖拽条挡住。

## 验证

- `tools/ui/check_writing_sidebar.py --url http://192.168.1.18:8765 --out docs/evidence/step-20/writing-sidebar`：**11/11 PASS**。
  - 1440 / 1024 / 768 / 390 / 320 宽，独立 `/writing` 与嵌入 `/writing?embed=1`；桌面验证收起、展开、主区/正文/输入区变宽与恢复；手机验证现有抽屉打开关闭；1440 旧知识中枢外层壳的 iframe 也通过。
  - 结果 `result.json`；截图 `embed-1440-open.png`、`embed-1440-collapsed.png`、`embed-1024-open.png`、`embed-1024-collapsed.png`、`embed-390-drawer.png`；日志 `../writing-sidebar.log`。
- `tools/ui/audit.py --quick`：`FAIL: 0`；`tools/smoke_step16.py`：`RESULT PASS`。
- 生产 Chromium 的 console/page error 为空。

## 边界

- 手机/平板（≤900px）不显示桌面收起/展开按钮，沿用主站已有“最近对话”菜单按钮与抽屉关闭按钮。
- 未改后端、旧知识中枢页面或侧栏拖拽/移动抽屉的行为；不新增进程或端口。
- 代码提交：`78f3a43`（功能）、`10211ee`（首次宽度重算）。
