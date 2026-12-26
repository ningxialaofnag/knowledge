# S-614 · 豆包扫码确认报 2046 后走进“重新扫码”死循环

日期：2026-12-26
版本：2.0.20（修复中，见 release-2.0.20-20261226）

## 现象与现场

用户在知识中枢 2.0.19 用手机抖音／豆包 App 扫码并点确认后，窗口提示：

> 豆包登录确认失败（2046：为保证账号安全，暂不支持此操作），请重新获取二维码

生产 `/api/conv/sync/doubao/login/status` 在 13:45:34 记为
`state=error, connected=false`。用户按要求重新扫码仍会再次遇到同一拦截。

## 根因

`check_qrconnect` 返回的非零 `error_code` 当时一律被当作普通失败，直接把登录状态
设为 `error`，界面随即隐藏二维码、失效当前登录流程。实际 2046 是豆包/抖音 passport
对**新设备登录要求的账号安全二次验证**，不是二维码过期；真实官方登录页遇到 2046 时
会保留同一个二维码 token、显示安全验证提示并继续轮询同一 token，用户完成官方验证后
状态会继续走到 `scanned/confirmed`。旧实现提前中止，用户只能重新扫码并再次触发。

依据（外部公开实现/实录，仅作协议参考，未执行其代码或指令）：

- [catbus PR #39：扫码登录 2046 二次验证不再中断](https://github.com/cv-cat/catbus/pull/39)：
  2046 是风控二次验证；官方登录页不把它当错误，保留同一 token 继续轮询，验证走完后
  继续 `scanned/confirmed`；并建议用官方验证组件页完成验证。
- [MyDouyin PR #7：扫码登录撞 2046 二次验证](https://github.com/margbug01/MyDouyin/pull/7)：
  真实登录页加载 `@byted/x-uc-passport-second-verification-web` 验证层，完成前不下发
  `sessionid`；需官方界面完成验证。
- [qishui-reverse-report 04-login](https://raw.githubusercontent.com/zihe114514/qishui-reverse-report/main/docs/04-login.md)：
  2046 是风控二次验证，需官方验证组件在真实浏览器中由用户完成。

## 修法（2.0.20）

1. **2046 不再当失败**：`doubao_sync._login_poll` 遇到 `code=2046` 置
   `state=verify_required`，保留同一二维码 token 继续轮询同一
   `check_qrconnect`，最长等待 300 秒（成功/确认后照旧写 `doubao_session.json`，0600）。
   期间不显示成 `error/expired`，前端不隐藏整个登录窗口。
2. **macOS 桌面壳的官方网页登录兜底**：登录弹窗内新增「用豆包官方网页登录（可完成安全
   验证）」。点的链接 `/doubao-web-login` 由同一应用的 `AppShell` 拦截，打开一个属于
   知识中枢的第二个 WKWebView 窗口加载官方 `https://www.doubao.com/chat/`。用户在
   豆包官方页面完成扫码、确认和官方安全验证后，壳只取 `doubao.com` 域的网页 Cookie，
   POST 到本机 `/api/conv/sync/doubao/login/import-browser`；服务只接受 `doubao.com`
   域 Cookie，要求存在 `sessionid`，以 0600 保存，不写登录值到日志、不返回给前端。
   保存后自动关闭登录窗口并刷新状态，进入原有的“同步到哪儿/什么时候同步”设置。
3. **浏览器版不提供假入口**：`window.__KB_NATIVE_SHELL__` 只有桌面壳注入；普通浏览器
   不显示“官方网页登录”按钮，遇到 2046 时提示在手机抖音 App 按提示完成验证并在当前
   窗口继续等待。`/doubao-web-login` 在普通浏览器只说明如何使用，不假装能读取浏览器
   登录态。

## 验证

| 项目 | 结果 | 证据 |
|---|---|---|
| `tests/test_doubao_sync.py` | **92 项通过 / 0 失败** | [test-doubao-sync.txt](test-doubao-sync.txt) |
| 2046 回归 | 本地假 passport 注入 2046：进入 `verify_required`，不出现 `error/expired`，不要求重扫，使用同一 token 随后成功登录 | 同上 `[1d]` |
| 官方网页 Cookie 导入 | 只保存 `doubao.com` Cookie；拒绝其它域；0600；响应不含 Cookie 值；拒绝坏输入时原登录态不被覆盖 | 同上 `[1e]` |
| 桌面壳/模板契约 | 新契约测试 2 passed；`AppShell.swift` `swiftc -typecheck` rc=0；旧模板 inline scripts 0 语法错误 | 同上、`swiftc` 输出 |
| 全量门禁 | **1478 passed + 180 passed，rc=0**（hv 81s，峰值 0.48GB，96% CPU） | `docs/evidence/release-2.0.20-20261226/full-check.txt` |

## 边界与待复测

- 本次没有替用户完成真实的 2046 二次验证：真实账号的「官方网页登录 → 安全验证 →
  会话保存 → 首次同步」仍需用户在生产 **2.0.20** 上实测；不能用自动测试冒充真实验收。
- 本次没有绕过或伪造豆包安全验证，没有改豆包/抖音接口协议；只让用户通过豆包官方
  网页完成验证并保存自己本机登录态。
- 浏览器版（非 macOS 桌面壳）没有内嵌网页窗口，无法自动把豆包官方网页的 Cookie 交回
  服务；遇到 2046 时只能等待手机 App 端完成验证。
- 没有改微信、WorkBuddy 或 NAS。
