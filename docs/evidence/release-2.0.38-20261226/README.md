# 知识中枢 2.0.38 发布与本机升级证据（S-629 WebKit 缓存兜底）

日期：2026-12-26 21:40（Asia/Shanghai）

## 结果

用户 2026-12-26 夜间确认：**“这次可以了，这次那个黑框没了。”** 生产 2.0.38 的真实桌面 WKWebView 中，输入框已只剩圆角外框的蓝色焦点环，不再有内层方框。

## 为什么 2.0.37 后真实桌面还看到方框

- 2.0.37 的 Chromium 巡检为 10/10，8765 的 `a11y.css` 已是 kb-next 的 2750 字节新文件。
- 但真实桌面 WKWebView 在 2.0.36 已访问过 `/writing`，当时外部 `a11y.css?v=20261226a` 由旧站返回 2087 字节旧文件并写入了 WebKit NetworkCache（旧站响应带 `public, max-age=3600`）。
- 2.0.37 页面 HTML 仍引用同一个 `?v=20261226a`。应用访问日志（`agent.log`）：21:29:56 的桌面启动只请求 `/writing` 以及已改路由的 `agent-premium.css`、`agent-round2.css`，**没有 a11y.css 请求**；直到 21:30:55 的新启动才再次请求 `a11y.css` 并取到 2750 字节新文件。因此用户 21:29 的截图仍是旧 CSS 的内层方框。

## 2.0.38 修法

1. `writing.html` 的六个样式缓存号全部升到 `?v=20261226b`：`cosmos-agent.css`、`agent-light.css`、`agent-embed.css`、`agent-premium.css`、`a11y.css`、`agent-round2.css`，强制 WKWebView 绕过旧的 `a11y.css?v=20261226a` 缓存。
2. 在六个 `<link>` 之后、页面 HTML 内联兜底 `<style>`：
   ```css
   #box > #input:focus,
   #box > #input:focus-visible {
     outline: none !important;
     outline-offset: 0 !important;
     box-shadow: none !important;
   }
   ```
   即使外部 `a11y.css` 仍是旧站旧文件，内联规则仍生效；焦点继续由外层 `#box:focus-within` 的圆角蓝色环表示。
3. `check_writing_composer.py` 新增 `embed-1440-stale-a11y` 回归：用 Playwright route 把 `static/ui-v2/a11y.css` 故意替换成旧站 2087 字节旧文件，验证内联兜底仍使 `#input` 的 outline 为 none。

## 先红后绿

- 2.0.37 生产 + 新审计脚本：`PASS embed-1440 / PASS standalone-1440 / FAIL embed-1440-stale-a11y（outline=solid/2px offset=2px）`，RESULT FAIL (2/3)，见 `red-stale.log`、`red-stale/result.json`。
- 2.0.38 生产：`check_writing_composer.py` **RESULT PASS (11/11)**（1440/1024/768/390/320 × 嵌入/独立 + stale-a11y），所有用例 `inputOutlineStyle=none`、`inputOutlineWidth=0px`、`boxFocusRing=true`，见 `green.log`、`green/result.json`、`green/composer-1440.png`。
- 桌面 WebKit 旧缓存清理：退出应用后确认 4 个监听与桌面壳进程全部退出（clean_after=3s），删除 `~/Library/Caches/trim.knowledgehub.app/WebKit/NetworkCache`（1.5M）与 fsCachedData，再重启；重开后 `curl /writing` 已返回六个 `?v=20261226b` 链接与内联规则，`about`=2.0.38。日志 `relaunch-and-cache-clear.txt`。

## 发布物与本机

- 版本 `2.0.38`，提交 `292b04c0`，tag `v2.0.38`；壳 SHA-256 `cb6cb32c4b1ed3f7c0f3fd4f32bf49a00b540476a4cdd036767e3cddb5af719c`（410,192 B）。
- FPK：`87,336,552 B`，SHA-256 `0ecf8ddb44d5191b6c921b297ac71ace07348a30fd31109845c26d7e28cd832d`；DMG：`52,038,073 B`，SHA-256 `8afc484be9b2c7101320c4518df69b5b37bd3075d71571c11e414b79dc9d0942`；DMG 挂载后 `codesign --verify --strict` rc=0、`dangling=[]`、版本 2.0.38、payload 含 `?v=20261226b` 与内联规则。
- 本机官方自升级操作 `20261226-213741-2670eb`：2.0.37→2.0.38，state=done；重开桌面壳 PID 38607，服务 38682/38683/38711/38883；三处壳 SHA 均为 `cb6cb32c…`。
- 完整门禁：`UV_NO_SYNC=1 hv kb-full-check-2038 bash kb-next/scripts/check.sh` → **1484 passed + 180 passed**，rc=0，83s，峰值 0.83 GB，峰值 CPU 99%。
- 发布：GitHub release 498451384 / Gitee release 1520260，各两附件；双站 tag 只留 `v2.0.38`。清理：删除旧 2.0.37 两包、构建缓存、7 个临时文件和 161M 旧升级备份；`dist` 只剩 2.0.38 两包 + 用户手册，`update/backups` 为空。

## 范围

只改写作页缓存号/内联焦点兜底/审计脚本与版本；不改输入、发送、技能、模型选择。NAS/Hnas 未动。
