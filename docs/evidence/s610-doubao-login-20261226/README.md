# S-610 · 豆包扫码确认后停在「已扫码」不登录

日期：2026-12-26 13:21（Asia/Shanghai）

## 用户现场

用户在知识中枢 2.0.17 里点「登录豆包」，用手机豆包 App 扫码并点了登录，
桌面端仍停在「已扫码，请在手机上点确认」，二维码不关闭，也没有显示已登录。

生产只读状态（[live-status-before.json](live-status-before.json)）：

```json
{"connected":false,"expires_at":"2026-12-26 13:19:50","message":"已扫码，请在手机上点确认","name":"","ok":true,"started_at":"2026-12-26 13:18:50","state":"scanned","updated_at":"2026-12-26 13:19:17"}
```

同一轮 13:20:19（二维码 13:19:50 已过期）状态仍是 `scanned`；直到 13:20:50
（启动后 120 秒）才变成「二维码已过期」。生产 app 日志有每 1.5 秒一次
`login/status`，不是前端没轮询。

## 根因

1. `doubao_sync._login_poll` 只发 `aid=497858&next=...&token=...`；豆包网页版实际还会
   带 `device_platform=web`、`account_sdk_source=web`、`multi_login=1`、
   `passport_jssdk_version=4.4.6`、`account_app_language=zh-CN` 等参数，并每次刷新
   `ts`。公开修复记录明确指出参数不配套时，手机确认后 `check_qrconnect` 可能返回
   `2156 服务繁忙` 而没有 `status`：旧代码把它当普通非 0 错误继续循环，于是永远停在
   `scanned`。
2. 旧代码对 `2035 非法请求` 等非 0 错误也只 sleep 后继续，界面不报错；并且没有按
   `get_qrcode` 返回的 60 秒 `expire_time` 过期，只靠 120 秒总超时。
3. 前端在 `expired/error` 时保留旧二维码图片；后台 2.0.16/2.0.17 只检查 `scanned`
   和 `confirmed`，无法把登录失败原因告诉用户。

参考资料（第三方公开实现，只读核对协议，不执行其代码）：

- <https://github.com/niyouqianma/doubaowork2api/pull/1>：`check_qrconnect` 必须回填
  `x-tt-passport-csrf-token`；登录参数与 `www.doubao.com` 对齐；2156/2157 容错；
  二维码约 60 秒自动续期；非 0 错误显式上报。
- <https://github.com/wangchuxiaoji-oss/doubao2api/blob/main/doubao2api/qr_login.py>：
  先访问豆包落地设备 Cookie，再 csrf、get_qrcode、check_qrconnect。

## 修法

- `doubao_sync.py`：
  - 新增与官方网页对齐的 `QR_PARAMS` 和 `_qr_params()`（`ts` 每次刷新）。
  - `start_login` 先访问 `/chat/` 落地 `ttwid/odin_tt` 等设备 Cookie；csrf 同时从
    Cookie 与 JSON 兜底读取；`get_qrcode` 用全套参数。
  - `check_qrconnect` 用全套参数并带 `x-tt-passport-csrf-token`；`2156/2157`
    保留轮询并提示「豆包正在确认登录」，其它非 0 错误立即进 `error` 并带错误码；
    过期按 `expire_time` 立即标 `expired`，不等到 120 秒。
  - 查询昵称也带 csrf 头；所有可见提示改为「手机抖音或豆包 App」。
- `templates/main.html`：登录弹窗文案同步为抖音或豆包 App；状态变
  `expired/error/idle` 时隐藏旧二维码，只显示明确原因和「重新获取二维码」按钮；
  登录成功后仍按原逻辑关闭弹窗并进入同步设置。

## 验证

- `tests/test_doubao_sync.py`：**76/0**（新增网页参数/csrf、2156 后成功、2035 显式报错、
  到期立即 expired；[root-tests.txt](root-tests.txt)）。
- 根工程相关回归：`test_conv_sync_simplify.py` 23/0、`test_workdir.py` 43/0、
  `test_dirsync.py` 29/0。
- 改后对真实豆包 passport 做只获取二维码、不代替用户确认的探测
  （[live-probe-after.txt](live-probe-after.txt)）：拿到 3550 字节二维码，
  `waiting_scan`，取消后 `idle`。
- **真实手机确认仍需用户在 2.0.18 上复测**；本证据不把未完成的手机确认写成已通过。
