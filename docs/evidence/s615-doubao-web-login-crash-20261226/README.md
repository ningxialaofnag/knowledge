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
- **安装后稳定性（2.0.21）**：从 2.0.21 DMG 取出 `KBShell`，替换本机
  `~/Applications/知识中枢.app/Contents/MacOS/知识中枢` 和程序目录同名文件后重启桌面壳
  （PID 41940，14:13:14 启动）。安装时信息：`AppShell.swift` 编译进壳的版本 2.0.21，
  Info.plist 已由自升级刷新为 2.0.21，壳二进制 SHA-256 前缀 `7dee88608ef6`。
  - 修复候选壳的 `settings_check.py`：**31s、rc=0、SETTINGS: OK**；
  - 随后 `audit.py --quick --pages dash,agent,search,docs,wiki,eval,settings`：
    **130s、rc=0、末行 `== FAIL: 0 ==`**，审计期间及结束后桌面壳仍在运行；
  - 2.0.21 官方自升级（操作 `20261226-143047-235ab3`，14:31:46 done）后再跑一次
    `settings_check.py`：**rc=0**；进程 41940 从 14:13:14 起持续存活 19 分 32 秒，
    最近一份桌面壳崩溃报告仍是修复前的 `知识中枢-2026-12-26-140729.ips`，没有新的崩溃；
  - 全量 `audit.py` 在 nebula 页面多次 `live=False` 等待，超过 10 分钟被按 AGENTS §9
    停止，日志 `docs/evidence/release-2.0.21-20261226/ui-audit-full-killed-at-10min.txt`；
    本次壳修复期间没有新增桌面壳崩溃，但未把这项写成“全量巡检通过”。定向巡检已覆盖本次
    改动的设置/对话入口页面并 `FAIL:0`。
  - **真实官方网页窗口关闭/自动隐藏的最终点击**：本次无法通过计算机使用权限（用户未在
    CUA 授权提示中响应，按规则不重试）现场点一次。用户已不需要重新登录（登录态已保存），
    但如果之后再次点击「用豆包官方网页登录」，预期行为是窗口只隐藏、不退出程序；该交互
    仍建议留作现场二次确认。代码层面已不再调用 `.close()`/释放窗口，窗口关闭事件改为
    `orderOut`，且登录成功回调不再调用主 WebView 的 `evaluateJavaScript`。

## 2.0.21 发布与升级

- 发布提交 `93c5c2b9`，tag `v2.0.21`；GitHub release `v2.0.21` id=498116473、
  Gitee release id=1517951，各两个附件上传成功，旧 v2.0.20 发行版已自动清理；
  `docs/下载.md` 已更新为 2.0.21。
- 本机官方自升级：`2.0.20 → 2.0.21`，操作 `20261226-143047-235ab3`，state=done；
  生产 `/api/about` = **2.0.21 / 93c5c2b9**；`/api/update/status` = `up_to_date`。
- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.21-20261226`
  （518M，0700）。
- 登录态保持不变：升级后 `/api/conv/sync/doubao/status` 仍为
  `connected=true, name=老方, configured=true, syncing=false, target_dir=…/sources/对话/豆包导入`；
  最近一次成功同步仍为 18 会话 / 13,005 条 / 40 文件 / 56.1s / 2026-12-26 14:09:14。
  现场状态快照：[live-sync-status.json](live-sync-status.json)。
