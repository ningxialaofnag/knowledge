# 知识中枢 2.0.37 发布与本机升级证据（S-629）

日期：2026-12-26 21:27（Asia/Shanghai）

## 本轮修复

- 用户反馈：智能写作输入框聚焦时是“方框套圆框”，很丑。
- 直接原因：`#box > #input` 被 `a11y.css` 的全局 `:focus-visible` 加了 `outline: 2px solid #2C5F8A !important`，而外层 `#box:focus-within` 已经画了圆角蓝色焦点环。
- 2.0.36 已改 kb-next 的 `a11y.css`（`#box > #input:focus/focus-visible { outline:none !important; outline-offset:0 !important; box-shadow:none !important }`），并更新 `writing.html` 缓存号到 `20261226a`；但升级后实测仍有方框。
- **真正的阻断点在网关**：2.0.37 发现 `kb-next/gateway/kb_gateway.py::is_agent_path()` 只把 `agent-premium.css`、`agent-round2.css` 路由到新产品；`/writing` 引用的 `cosmos-agent.css`、`agent-light.css`、`agent-embed.css`、`a11y.css` 仍落到旧站（8765 返回旧 2087 字节 a11y.css，没有新规则；8768 返回 kb-next 2750 字节新文件）。因此页面样式来自两套版本混用，2.0.36 的 CSS 不生效。
- 2.0.37 把上述 4 个样式全部路由到 kb-next；新增 `test_gateway_routes_every_writing_stylesheet_to_product` 解析 `writing.html` 的所有样式表引用，任何一个未路由即失败。`a11y.css` 的 `#side:not(.side)` 修复也随新路由作用到旧壳，避免旧壳移动端误隐藏侧栏。

## 先红后绿（真实浏览器）

- 2.0.35 生产 8765（修复前）：`check_writing_composer.py --widths 1440` → 两个用例均 `outline=solid/2px offset=2px`，RESULT FAIL (0/2)；`docs/evidence/writing-focus-composer-20261226/red.log`。
- 2.0.36 生产 8765（只改 kb-next CSS，未补路由）：8765 的 `a11y.css` 仍 2087 字节、`has_rule=0`；8768 的为 2750 字节、`has_rule=2`；浏览器 10 个用例全部仍报内层方框。
- 2.0.37 生产 8765：8765 的 `a11y.css` 变为 2750 字节、`has_rule=2`；`check_writing_composer.py`（1440/1024/768/390/320 × 嵌入/独立）**RESULT PASS (10/10)**，每个用例 `inputOutlineStyle=none`、`inputOutlineWidth=0px`、`inputOutlineOffset=0px`、`boxFocusRing=true`；`green.log` 与 `green/result.json`、`green/composer-1440.png`。截图可见输入框只有外层圆角蓝色焦点环，无内层方框。
- 网关回归：修复前 `missing=['static/cosmos-agent.css','static/ui-v2/agent-light.css','static/ui-v2/agent-embed.css','static/ui-v2/a11y.css']`，1 failed（`gateway-red.txt`）；修后 1 passed（`gateway-green.txt`）。

## 发布物

- 版本 `2.0.37`，提交 `61172797`，tag `v2.0.37`；`mac/KBShell` 随版本重建（sha256 `2e270cf73794da3b500bcd090ecf06dc315388878898435825c9d0e66fd9c9da`，410,192 B）。
- FPK：`87,335,479 B`，SHA-256 `2820de415dc5e07e09de89be7cbac8c34641a476a84612c8dc1a0470d07c9e79`。
- DMG：`49,684,881 B`，SHA-256 `7bd6f32e3c6a0fcaa1217982de11822e69db4d033f66d447da09a333255a9b3b`；挂载后 `codesign --verify --strict` rc=0、`dangling=[]`、版本 2.0.37，payload 网关与 a11y 新规则均存在。
- 双站各只剩 `v2.0.37` 一个发行版和一个 tag：GitHub release 498433843、Gitee release 1520155；main 与 tag^{} 都是 `61172797583bc7ce022c14158e0f493a5f88d153`。

## 本机升级与复核

- 2026-12-26 21:19:03 官方更新 API 发起 2.0.36→2.0.37，操作 `20261226-211903-d2ece9`，21:20 左右完成 `state=done / result_version=2.0.37 / error=""`。
- `/api/about` = 2.0.37 / `61172797583b`；关闭旧壳后重新打开：旧 PID 91212 退出，4 个监听全部退出（clean_after=4s），新壳 PID 5011，服务 5098/5100/5121/5198；三处壳文件 SHA-256 均为 `2e270cf7…`。
- 清理：删除旧 `dist` 的 2.0.35/2.0.36 两版四个安装包，只留 2.0.37 FPK/DMG + 用户手册；删除再次生成的 `deploy/.build`、`mac/installer/.build`、缓存和 7 个临时文件；删除知识根 `系统数据/update/backups` 下两次旧升级备份（322M+），目录为空；见 `cleanup-old-2036-2037.txt`。

## 门禁

- 完整 `UV_NO_SYNC=1 hv kb-full-check-2037 bash kb-next/scripts/check.sh`：**1484 passed + 180 passed**，rc=0，65s，峰值 0.81 GB，峰值 CPU 99%（`full-check-hv.log`）。
- 网关新回归：先红 1 failed → 修后 1 passed（`gateway-red.txt` / `gateway-green.txt`）。
- 真实浏览器写作输入条：**10/10 PASS**（`green.log`、`green/result.json`、`green/composer-1440.png`）。
- 旧/新壳真实 UI：`tools/ui/audit.py --quick --pages agent,settings`（6 档）**FAIL: 0**，68s/0.70 GB；全 8 页 quick 巡检仍有 **14 项既有 nebula 失败**（`live=False` 与窄屏标签），与本次 CSS 改动无关，未记作通过，日志 `ui-audit-quick.log`、`ui-audit-agent-settings.log`。
- 说明：本轮 2.0.36 的发布被 2.0.37 取代，双站旧 v2.0.36 release/tag 已清理；2.0.36 的 CSS/检查/测试都在当前 HEAD 中，生产最终运行 2.0.37。
