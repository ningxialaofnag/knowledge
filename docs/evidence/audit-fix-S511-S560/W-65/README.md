# W-65 / S-449：旧主题巡检 `tools/ui/theme_check.py` 同步当前壳（只改巡检脚本）

- 时间：2026-12-26 06:02–06:08（Asia/Shanghai）；基线 HEAD `53353170`；分支 `sync-055`；版本 2.0.0。
- 范围：只改 `tools/ui/theme_check.py`（+72/−23）+ 证据 `docs/evidence/audit-fix-S511-S560/W-65/` + 台账 ISSUES S-449 / HANDOFF。
- **未改**：产品模板、网关、产品代码、样式、服务、配置、数据、端口、版本。**未推送、未打包、未访问远端、未动 NAS。**

## 为什么做

ISSUES S-449（2026-12-22）：`theme_check.py` 在 1.0/1.1 新壳后有旧断言，只更新过图谱段、状态为「部分修复」。本轮在 HEAD `53353170` 的隔离空库实例上实跑，脚本仍有 4 条 FAIL 并在 390 文档步骤超时中止 → 属于「巡检脚本没跟上当前壳」，不是产品回归。

## 先红（HEAD `53353170`，只读隔离实例）

`KB_CHROMIUM=<chromium-1208> KB_WEB_BASE=http://127.0.0.1:18765 ./venv/bin/python tools/ui/theme_check.py` → **rc=1**（[red-before.txt](red-before.txt)）

- `1440/1024/390 智能写作 iframe 已加载`：脚本只找 URL 含 `/writing` 且含 `embed=1` 的帧；当前壳 iframe `src=/agent?embed=1`，网关内部改写到产品 `/writing`，**帧 URL 不变**。
- `菜单 hover 统一`：labels 里还写着已不存在的「知识页」→ `MISSING`；其余 6 项实测背景 `rgba(30, 45, 62, 0.055)`。
- `选中项悬停仍保持选中`：脚本要求 `.nav-item.active` 自身 `background-image` 有 `linear-gradient`；1.5.2 起（S-462）选中态改由独立深色滑块 `#navIndicator` 承担，当前项自身 `img=none`、`bg=rgba(0,0,0,0)`、文字仍 `rgb(255, 253, 247)`。
- 随后 `pg.click('#docsTabDirs')` 30 秒超时：文档管理已改为嵌入 iframe（`/agent-settings?embed=1&page=docs`，网关内部改写到产品文档页），`#docsTabDirs` 在帧内而不是主页面；此前 114 ok / 4 FAIL 后中止。

## 当前壳事实（隔离实例实探，[probe-dom-1.txt](probe-dom-1.txt) / [probe-dom-2.txt](probe-dom-2.txt)）

- 智能写作帧：`http://127.0.0.1:18765/agent?embed=1`，帧内 `html.embed`、`#input`、`#matBtn`、`#matPanel` 均在。
- 导航当前 9 项：智能写作（primary）/ 知识概览 / 语义检索 / 文档管理 / Wiki知识 / 知识图谱 / 对话记录 / 评估优化 / 系统设置。
- 概览页当前项「知识概览」：`bg rgba(0,0,0,0)`、`img none`、`color rgb(255,253,247)`；`#navIndicator` 为 `nav-indicator show`、`opacity 1`、`linear-gradient(135deg, rgb(46,79,111) …, rgb(27,50,73) …)`，与当前项矩形四边误差 **0**；hover 后仍保持（悬停 7 个非主入口背景均 `rgba(30, 45, 62, 0.055)`）。
- 390 文档页：嵌入帧 `/agent-settings?embed=1&page=docs`、`html.embed`；帧内点 `#docsTabDirs` → `#docsPaneDirs.active`；帧内 `#fsTreeToggle` 可见（65×44），点击 → `.fs-wrap.tree-open`、`aria-expanded=true`、`#fsTreePanel` 274×466、`scrollWidth-innerWidth=0`。

## 改了什么（只有 `tools/ui/theme_check.py`）

- 新增 `_writing_frame(pg)`（接受 `/agent?embed=1` 或 `/writing?embed=1`，排除主帧）与 `_docs_frame(pg)`（含 `embed=1`、`page=docs`，接受 `/agent-settings` 或 `/settings`）；智能写作两处查找（三档页内 + 390 素材抽屉）改用 `_writing_frame`。
- 智能写作帧内追加 `#input` 存在断言（三档各 +1），确认找到的是可交互的写作页而不是空帧。
- hover 名单改为当前 7 个非主入口：语义检索 / 文档管理 / Wiki知识 / 知识图谱 / 对话记录 / 评估优化 / 系统设置。
- 选中项悬停断言改为当前契约：当前项是「知识概览」、自身透明无渐变、文字 `rgb(255,253,247)`、`#navIndicator.show`、`opacity=1`、`linear-gradient`、与当前项矩形误差 ≤2px。
- 390 文档：等嵌入帧 `_docs_frame` → 帧内点 `#docsTabDirs` 并断言 `#docsPaneDirs.active` → 帧内点 `#fsTreeToggle` 等 `.fs-wrap.tree-open` → 在帧内用 `DARK_IN` 量 `.fs-wrap.tree-open`；找不到 `#fsTreeToggle` 仍判 FAIL。文内过时注释同步（现在文档管理是嵌入帧、`#docsTab*` 在帧内）。
- 未加新门禁、未改产品行为；图谱段与其余 1.3 已对齐部分原样保留。

## 先红后绿

- 红：见上，rc=1（114 ok / 4 FAIL + 超时）。
- 绿：同一命令改后 **137 ok / 0 FAIL，`== THEME: OK ==`，rc=0**（[green-after.txt](green-after.txt)）。
- `./venv/bin/python -m py_compile tools/ui/theme_check.py` OK；`git diff --check` OK。
- 全量门禁 `UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1451 passed + 173 passed，rc=0**（与 W-63 持平；[full-check.txt](full-check.txt)）。
- `./scripts/secret_scan.sh` → **阻断 0 / 提示 2，rc=0**（[scan-worktree.txt](scan-worktree.txt)）。

## 环境与清理

- 隔离空库实例：`mac/kbctl start`，gateway 18765 / api 18766 / legacy 18770 / kb-next 产品 18771；`RAG_DATA_DIR`/`RAG_SOURCES_DIR`/`RAG_LOG_DIR` 指 `/private/tmp/kb-s449-20261226`；`KB_AGENT_PY=kb-next/.venv/bin/python`；`KB_CHROMIUM=~/Library/Caches/ms-playwright/chromium-1208/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing`。启动后 `/api/about`：18771 与 18765 都是 `2.0.0 / 53353170`（[instance.txt](instance.txt)）。
- **未启动/未重启/未停止本机生产 8765–8768**（起停前后监听数均 0）。隔离实例 `mac/kbctl stop` 后 18765/18766/18770/18771 监听 0；临时根（6.7M）已删（[cleanup.txt](cleanup.txt)）。
- 代码行号/选择器取自 HEAD 当前 `templates/main.html`、`kb-next/src/langbot/templates_user/writing.html` 与实探 DOM；探测脚本留档 [probe-dom-1.py](probe-dom-1.py)、[probe-dom-2.py](probe-dom-2.py)。

## 边界 / 待决不变

- 只修「旧主题巡检脚本」；未加任何新门禁，未改产品行为。
- 仍待用户决定：① 是否发布 2.0.1；② 是否批准 S-566 B 历史重写并同时豁免「禁止强制覆盖推送」；③ S-573 旧飞牛密码是否轮换/清理旧值（高）；④ S-561 其它部署清洗口径（NAS 当前不可达）；⑤ 是否升级生产 2.0.0。
