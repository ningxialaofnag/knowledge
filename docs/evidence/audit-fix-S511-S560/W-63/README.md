# W-63 / S-456：旧壳巡检脚本 `tools/ui/shell_check.py` 同步到当前旧壳 DOM（只改巡检脚本）

- 时间：2026-12-26 05:53–05:56（Asia/Shanghai）
- 范围：`tools/ui/shell_check.py`（+26/−20，仅这个脚本）；证据 `docs/evidence/audit-fix-S511-S560/W-63/`；台账 ISSUES S-456 / HANDOFF。
- **未改**：产品模板 `templates/main.html` / `kb-next/*`、网关、服务、配置、数据、端口、版本（仍 2.0.0）。**未推送、未打包、未访问远端、未动 NAS。**

## 为什么做

ISSUES S-456（2026-12-24 登记，未修）：「旧壳 `tools/ui/shell_check.py` 的 `/agent` 断言过时，留待旧壳巡检脚本更新」。`/agent` 那条断言在 2026-12-22 快照 `2abc060e` 已改过一次；本轮按用户持续指示在 HEAD `8f74d276` 上实跑，发现**旧壳巡检脚本已经整体落后于当前旧壳**：4 条 FAIL + 点击设置分区超时（`rc=1`）。属于「巡检脚本没跟上产品」，不是产品回归。

## 先红（HEAD `8f74d276`，只读隔离实例）

`KB_WEB_BASE=http://127.0.0.1:18765 ./venv/bin/python tools/ui/shell_check.py` → `rc=1`（[red-before.txt](red-before.txt)）

- `FAIL 1440 八个可见入口`：页面已是 9 个（含 `Wiki知识`、`对话记录`），脚本 `EXPECTED` 只有 8 个（还写着 `知识页`）。
- `FAIL 1440 当前项高亮可见（深色选中）`：1.5.2 起（S-462）高亮改成 `.nav` 内单独滑块 `#navIndicator`，当前项自身 `background-image=none`；旧断言查的是 `.nav-item.active` 自身渐变。
- `FAIL 系统设置分区标签保留 14 个` / `FAIL 系统设置默认概览分区`：旧壳设置页已从 `.set-tabs button[data-set]` 改为 `#setToc .set-toc-item[data-sec]` + `.set-panel[data-sec]`（`templates/main.html` 的 `SET_SECS` 共 16 节）。
- 随后 `pg.click('.set-tabs button[data-set="agent_model"]')` 等 30 秒超时。

## 第一次修正后再跑（仍红 5 条）

导航/滑块/设置分节改完后（[mid-second-pass.txt](mid-second-pass.txt)）剩 5 条，逐条核对产品当前契约：

| 旧断言 | 当前事实（代码/证据） | 更新为 |
|---|---|---|
| iframe 地址、已加载、`#input`（只认 `/writing?embed=1`） | `templates/main.html:3129` 写 `KB_ROOT+'agent?embed=1'`；网关 `kb-next/gateway/kb_gateway.py:246` 把 `/agent` 内部改写到产品 `/writing`；实探 iframe `src=/agent?embed=1`，帧内 `#input` 存在 | src 接受 `/agent?embed=1` 或 `/writing?embed=1`；帧 URL 匹配二者之一且含 `embed=1`；帧内 `#input` 仍在 |
| `/agent 直接访问归一为 /writing` | 网关现在是**内部改写**（URL 仍是 `/agent`，不 301）；`curl /agent` 200、title「知识中枢 · 智能写作」、页内 `#input` 存在 | 断言 `/agent` 直接访问进入智能写作（`#input` 存在），不再要求 URL 含 `/writing` |
| `390 抽屉…宽度 === 264` | `static/ui-v2/shell.css:457`：`width: min(300px, 86vw)`，390 宽下 300 | 宽度 === 300 |

## 改了什么（只有 `tools/ui/shell_check.py`）

- `EXPECTED` 9 项当前顺序：智能写作 / 知识概览 / 语义检索 / 文档管理 / Wiki知识 / 知识图谱 / 对话记录 / 评估优化 / 系统设置；相关用例名「八个/八项」→「九个/九项」（1440 与 1024）。
- 高亮：改为检查 `#navIndicator.show`、`opacity=1`、深色渐变、与当前项矩形四边误差 ≤2px、当前项文字色 `rgb(255,253,247)`（实测误差 0；收起为图标栏后同样对齐）。
- 系统设置：分节 16 个（`#setToc .set-toc-item`）；默认 `general` 且对应 `.set-panel.on`；点击 `agent_model` 后该分节 `active`+`aria-current=true` 且面板 `on`；再切回 `general`。1024 档同样查 `#setToc` 可见且 16 个。
- 上面表格三条（iframe / `/agent` / 390 抽屉 300）。

## 先红后绿

- 红：见上，`rc=1`（[red-before.txt](red-before.txt)）。
- 中：`FAILED 5`（[mid-second-pass.txt](mid-second-pass.txt)）。
- 绿：`KB_WEB_BASE=http://127.0.0.1:18765 ./venv/bin/python tools/ui/shell_check.py` → **55 ok / 0 FAIL，`== SHELL: OK ==`，`rc=0`**（[green-after.txt](green-after.txt)）。
- `py_compile` OK；`git diff --check` OK。
- 全量门禁：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1451 passed + 173 passed，rc=0**（与 W-62 持平；[full-check.txt](full-check.txt)）。
- `./scripts/secret_scan.sh` → **阻断项 0 / 提示项 2，rc=0**（[scan-worktree.txt](scan-worktree.txt)）。
- `ruff check tools/ui/shell_check.py` 只有既有的 `EXE001 Shebang is present but file is not executable`（该文件历史上就是非可执行位，与本轮改动无关；未改文件权限）。

## 环境与清理

- 隔离空库实例：`mac/kbctl start`，gateway 18765 / api 18766 / legacy 18770 / kb-next 产品 18771；`RAG_DATA_DIR`/`RAG_SOURCES_DIR`/`RAG_LOG_DIR` 指 `/private/tmp/kb-s456-20261226`；`KB_AGENT_PY=kb-next/.venv/bin/python`；`KB_CHROMIUM=~/Library/Caches/ms-playwright/chromium-1208/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing`。启动后核对 `18771 /api/about` 与 `18765 /api/about` 都是 `2.0.0 / 8f74d276`（[instance.txt](instance.txt)）。
- **未启动/未重启/未停止本机生产 8765–8768**（起停前后监听数均 0）。隔离实例 `mac/kbctl stop` 后 18765/18766/18770/18771 监听 0；临时根（6.6M）已删（技能包只读夹具先 `chmod -R u+w`）；顺手删了 `/private/tmp` 下本轮之前留下的 5 个小临时文件（kb-gitc-probe.sh、kb-s569/s572/s574-gate.log、kb_gh_push_fixed.sh）。（[cleanup.txt](cleanup.txt)）
- 行号/选择器取自 HEAD 当前 `templates/main.html`、`static/ui-v2/shell.css`、`kb-next/gateway/kb_gateway.py`；DOM 取值见 [probe-dom.py](probe-dom.py)（隔离实例只读探测脚本留档）。

## 边界 / 待决不变

- 只修「旧壳巡检脚本」；未加任何新门禁，未改产品行为。
- 仍待用户决定：② 是否发布 2.0.1；③ 是否批准 S-566 B 历史重写并同时豁免「禁止强制覆盖推送」；④ S-573 旧飞牛密码是否轮换/清理旧值（高）；⑤ S-561 其它部署清洗口径（NAS 当前不可达）；⑥ 是否升级生产 2.0.0。
