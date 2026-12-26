# 全页 quick UI 审计复跑（2026-12-26，生产 2.0.42）

- 生产：`2.0.42 / 038d934dc`；`/api/about`、`/api/stats` 正常（nodes=66、edges=148、compiled=7、kpages=2）；8765/8766/8767/8768 在监听。
- 背景：2.0.42 收口时记录「全页 quick UI 审计 14 项 nebula 失败未重跑——本机 Playwright Chromium 缓存已不在，audit.py 启动即失败（3s rc=1）」。本轮补装后重跑，作为 2.0.42 的独立收口证据。
- 环境：`./venv/bin/playwright` 1.66.0；`hv kb-pw-chromium ./venv/bin/playwright install chromium` → rc=0，79s，峰值 0.32GB，安装 chromium **1259**（`chromium_headless_shell-1259`）。
- 审计命令（真实生产 8765，`tools/ui/audit.py --quick` 默认三层降载，未设 `KB_AUDIT_GPU`）：
  - 8 页 × 6 档 = **48 项全部 ok，`== FAIL: 0 ==`**；141s，峰值内存 0.83GB，峰值 CPU 76%（macOS 单核口径）。日志 [`ui-audit-quick-all.log`](ui-audit-quick-all.log)。
  - 先在 34s / 0.69GB / 60% 下 `--quick --pages nebula` 6 档 **FAIL: 0**（[`ui-audit-nebula-quick.log`](ui-audit-nebula-quick.log)）：2.0.42 真实编译后有节点/知识页，2.0.30 起记录的 14 项 nebula 空库失败已消失。
- 工具修正：`tools/ui/audit.py`、`tools/ui/capture_release_screenshots.py`、`tools/ui/matrix.py` 把 Playwright headless shell 写死为 `chromium_headless_shell-1208`，实际装的是 1259 → 不设 `KB_CHROMIUM` 时 audit 报 `executable doesn't exist`。改为在 `~/Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell` 里 glob 当前安装的 headless shell（`KB_CHROMIUM` 仍最优先）。回归：`env -u KB_CHROMIUM ./venv/bin/python tools/ui/audit.py --quick --pages dash` → 6 档 **FAIL: 0**（[`ui-audit-auto-dash.log`](ui-audit-auto-dash.log)）；`settings_check.py` 本来就用 glob，未改。
- 状态：**quick 审计（6 档 × 8 页）通过**；非 `--quick` 的完整视口矩阵本轮未重跑，不写成「全量审计通过」。

## 2.0.43 复跑（2026-12-26 23:48–23:51）

- 生产 `/api/about` = **2.0.43 / `2cda659169fd`**（2.0.43 无界面改动，本次只为补上 2.0.43 的独立收口证据）。
- 命令：`hv kb-ui-audit-2.0.43-quick ./venv/bin/python tools/ui/audit.py --quick`（真实生产 8765，默认三层降载，未设 `KB_AUDIT_GPU`；串行只跑这一个审计）。
- 结果：**8 页 × 6 档 = 48 项全部 ok，`== FAIL: 0 ==`**；139s，峰值内存 0.84GB，峰值 CPU 65%（macOS 单核口径），退出码 0。完整日志 [`ui-audit-quick-2.0.43.log`](ui-audit-quick-2.0.43.log)（hv 原始日志 `~/Library/Logs/heavy/20261226-234804_kb-ui-audit-2.0.43-quick.log`）。

## 2.0.59 复跑（2026-12-27 05:35–05:37）

- 生产 `/api/about` = **2.0.59 / `7d1a5751f041b94c2a9ea178a05af5ae549587db`**，`/api/health` status=ok；8765 首页 HTTP 200。2.0.59 无界面页面改动，本次补上 2.0.59 独立收口证据。
- 命令：`hv kb-ui-audit-2.0.59-quick ./venv/bin/python tools/ui/audit.py --quick`（真实生产 8765，默认三层降载，未设 `KB_AUDIT_GPU`；串行只跑这一个审计）。
- 结果：**8 页 × 6 档 = 48 项全部 ok，`== FAIL: 0 ==`**；140s，峰值内存 0.85GB，峰值 CPU 74%（macOS 单核口径），退出码 0。完整输出 [`ui-audit-quick-2.0.59.log`](ui-audit-quick-2.0.59.log)（hv 原始日志 `~/Library/Logs/heavy/20261227-053515_kb-ui-audit-2.0.59-quick.log`）。
- 仍只代表 `--quick` 48 项；非 `--quick` 的完整视口矩阵未重跑，不写成「全量审计通过」。
