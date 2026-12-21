# Slack 原生快速配置对接（S-442，2026-12-21）

用户 17:50/17:55 的口径是 LangBot 全部原生通信机制都要适配，不自行裁剪。
上一轮已接入 35 个适配器和飞书/钉钉/企业微信智能机器人/QQ 官方/Zalo 的
原生一键授权；唯一剩下的原生授权是 Slack `quick_setup`。本轮把它补齐。

## 对接方式（沿用 LangBot 原生 `SlackSetupService`）

| 步骤 | 产品侧对接 |
|---|---|
| 准备机器人 | Slack 原生流程要求先有机器人 UUID；产品按渠道适配器创建/复用一个停用的 Slack 机器人，绑定产品路由 Workflow。 |
| 创建应用 | `POST /api/product/settings/channels/setup/slack/start` 接收配置 Access Token、Refresh Token、应用名、连接方式；调用原生 `SlackSetupService.start()` 创建 Slack 应用并生成 OAuth 地址。 |
| 浏览器授权 | 页面调用原生的授权地址；OAuth 返回地址是 `/api/v1/platform/adapters/slack/setup/callback`。 |
| 回调 | 产品壳挂载该 GET 回调，调用原生 `finish(state, code, error)`；网关把该精确路径转发到产品核心；返回中文纯文本页。 |
| 保存凭据 | 页面继续轮询 `setup/slack/<session_id>`；原生状态成功后，产品只在服务端把 `bot_token`、`signing_secret`、`socket_mode` 写入该机器人，HTTP 响应不回显。保存后先停用，避免缺少 App-Level Token 时启动失败。 |
| 启用 | 长连接模式在常规渠道表单填入 App-Level Token 后启用；Webhook 模式确认公网回调后可启用。 |

前端在 Slack 平台增加“开始快速配置”面板（配置 Access/Refresh Token、应用名、
连接方式、长连接模式的 OAuth 返回地址）和“前往平台授权”按钮；其余 6 个原生
授权流程不变。

## 生产变更与验证

- 代码提交：`3ec0a0b`。
- 备份：`backups/kb-next-slack-pre-20261221-1957/`（SQLite `backup()`，`integrity_check=ok`；`config.yaml`；`state-before.txt`）。
- 生产四组件重启后均 active；`/api/about` 显示 `1.1.0` / `3ec0a0b`。
- 生产渠道目录：**35 个平台、35/35 available**；`slack`、`slack-omni` 的 `setup_kind` 都是 `slack`。
- 生产 `/api/product/settings/channels/setup/slack/start` 空凭据返回 **HTTP 400**（不会创建机器人）。
- 生产 OAuth 回调：核心与 LAN 网关 `unknown state` 都返回 **HTTP 400 `text/plain`** 中文提示，证明网关已转发该路径。
- 全量回归：`kb-next/scripts/check.sh` **813 + 62 passed，EXIT=0**；`ruff`、`compileall`、`check_no_flask`、`check_no_cloud` 全过。
- 定向：`test_step15_channels.py`、`test_step23_channel_setup.py`、`test_gateway.py` 共 **38 passed**；新增 Slack 占位机器人、启动参数、回调、状态保存/脱敏、网关转发测试。
- UI 巡检：`audit.py --quick` 末行 `== FAIL: 0 ==`；`matrix.py` 末行 `== 有问题的页面/视口: 0 ==`。
- Slack 页面：生产 LAN 页面下拉 35 项；选择 Slack 后出现快速配置面板；空凭据本地拦截；长连接模式切换后显示 OAuth 返回地址；`console_errors=[]`。
- 多场景：Slack 面板在 390/768/1024/1440 四档无横向溢出、无控件越界、无控制台错误；截图 `slack-setup-390.png`、`slack-setup-1440.png`。
- 版本未改，仍 **1.1.0**；未打正式包、未推镜像。1.1 的中文标签接口复核对：13 个技能显示名为中文、来源/类型中文；角色/工具标签中文；证据 `skills.json`、`workflow.json`、`extensions.json`、`chat-agent.json`。

## 原生前置条件与未做边界

Slack 的快速配置有 LangBot 文档规定的部署前置条件，不是本轮新加的限制：

- **Webhook 模式**：OAuth 返回地址由 `/bots/<机器人UUID>` 推导，要求 `api.webhook_prefix` 是公网 HTTPS；当前生产为 `http://127.0.0.1:8765`，需先配置公网 HTTPS 才能让 Slack 校验/回调。UI 会明确提示。
- **长连接（Socket Mode）**：OAuth 返回地址只要求浏览器能访问，支持 HTTPS 或 `http://localhost`；当前 LAN 入口 `http://192.168.1.18:8765` 不在 Slack 允许的回调协议内，需要为产品提供 HTTPS 地址或使用本机 `localhost` 访问。
- 没有真实的 Slack 配置令牌/工作区账号，因此**没有做真实 Slack 授权完成与消息入站/回复**；已验证到页面、产品 API、原生服务参数、回调路径、凭据脱敏和网关转发。外部账号的最后一步按用户口径由用户完成。

## 证据文件

- `check.log`：`scripts/check.sh` 完整输出（813 + 62）。
- `ui-audit-quick.txt`、`ui-matrix.txt`：UI 巡检。
- `production-api.txt`：生产服务、版本、渠道、空启动、回调、版本检查。
- `ui-channels.json`、`ui-viewports.json`：生产页面与四档宽度检查。
- `skills.json`、`workflow.json`、`extensions.json`、`chat-agent.json`：1.1 中文标签接口复核。
- `backup-state-before.txt`：备份时的服务/版本状态。
