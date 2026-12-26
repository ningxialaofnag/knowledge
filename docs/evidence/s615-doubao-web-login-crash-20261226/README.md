# S-615 · 豆包官方网页登录成功后，桌面壳意外退出

日期：2026-12-26
关联版本：2.0.20 已发布并升级本机，但随后发现本问题；2.0.21 修复并取代。

## 现场事实（用户 2.0.20 实机）

- 用户用手机完成豆包官方网页登录；本机在 **14:07:23** 保存了登录态
  `data/doubao_session.json`（0600，昵称「老方」，含 `sessionid` / `sessionid_ss` 等
  `doubao.com` Cookie）。登录本身成功，豆包同步链路可用。
- 14:08:17–14:09:14 手动同步完成：**18 个会话 / 13,005 条消息 / 40 份 Markdown /
  56.1 秒 / ok=true / error=""**，导入到知识中枢「对话记录」豆包导入目录。
  实时状态快照见 `live-sync-status.json`（同步完成后补记）。
- 用户反馈：豆包官方网页页面退出后，整个知识中枢也退出；macOS 崩溃报告记录了
  **主进程 `EXC_BAD_ACCESS` / SIGSEGV**，时间 14:07:23，进程 24365：
  `~/Library/Logs/DiagnosticReports/知识中枢-2026-12-26-140729.ips`。
  崩溃栈：`objc_release → AutoreleasePoolPage::releaseUntil → objc_autoreleasePoolPop →
  NSApplication.run`。
- 在更早的页面巡检中，WebContent 进程因 `Couldn't connect to launchservicesd` 重启后
  主进程也分别于 14:03:24（pid 17924）和 14:04:44（pid 19842）以相同栈崩溃，
  报告：`知识中枢-2026-12-26-140330.ips`、`知识中枢-2026-12-26-140452.ips`。
  这发生在 2.0.20 用 `WKUserContentController` 替换默认控制器来注入
  `window.__KB_NATIVE_SHELL__` 之后。

## 根因判断

1. **登录成功回调里关闭/释放第二个内嵌官方网页窗口**：`submitDoubaoCookies` 在
   `URLSession` 回调（主队列）成功返回后调用 `doubaoWindow?.close()`；约在同一时刻
   主进程崩在 autorelease 释放阶段，登录态已于同秒保存。`windowWillClose` 里又把
   web view 的 delegate 置空并释放。macOS `NSWindow` 默认 `isReleasedWhenClosed` +
   WebKit 正在加载官方网页，关闭/释放该窗口容易形成过度释放。
2. **WebContent 重启后的主进程 autorelease 崩溃**与替换
   `WKWebViewConfiguration.userContentController` 的注入有关：2.0.20 为了显示桌面壳
   专属入口，创建了一个局部 `WKUserContentController` 赋给主 WebView 配置；页面巡检中
   WebContent 重启后主进程在 autorelease 池崩溃。

以上判断来自崩溃报告栈、两次临时版本对比与代码路径；没有修改豆包/抖音协议，
崩溃发生在桌面壳关闭自身窗口阶段，与豆包登录态、消息同步和网络无关。

## 2.0.21 修法

- 不再在登录成功回调里 `close()`/释放豆包官方网页窗口：成功或用户点关闭时只
  `orderOut` 隐藏并保留到本应用退出（`windowShouldClose` 返回 false）。
- 不再替换 `userContentController`；主页面 `didFinish` 后对本地页面设置
  `window.__KB_NATIVE_SHELL__ = true`。主窗口的 `didFinish` / `didFailProvisionalNavigation`
  加 `webView === self.web` 守卫，第二个豆包网页窗口的错误/标题不再作用于主界面。
- 登录保存成功后不由 native 回调关闭窗口或执行 JS；主界面自己的 1.5 秒轮询会看到
  `state=done, connected=true`，关闭登录弹窗并显示「同步到哪儿」的设置。
- `windowShouldClose` 仅隐藏豆包官方网页窗口，不释放；主窗口关闭逻辑不变。

## 验证记录（持续补充）

- `tests/test_doubao_sync.py`：92/0（`docs/evidence/s614-doubao-2046-20261226/test-doubao-sync.txt`）。
- `kb-next/tests/product/test_desktop_doubao_login_contract.py`：2 passed；桌面弹窗契约合计 6 passed。
- `swiftc -typecheck`（AppShell.swift + 临时 BuildInfo）：rc=0。
- `kb-next/scripts/check.sh`：**1478 passed + 180 passed**，rc=0，87s，峰值 0.59GB，
  `docs/evidence/release-2.0.21-20261226/full-check.txt`。
- **真实同步**：14:08:17–14:09:14，18 会话 / 13,005 条消息 / 40 份 Markdown / 56.1s。
  （该次成功发生在 2.0.20；2.0.21 只改桌面壳生命周期，不改豆包同步逻辑。）
- **安装后稳定性**：见下方“安装后验收”一节（安装 2.0.21 后补写）。
