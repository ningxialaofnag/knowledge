# LangBot 全量移植与对接（2026-12-21）

用户 17:50/17:55 纠偏后的执行口径：LangBot 的通信组件、智能体/工作流、
插件/Skill、模型与后台能力按原生机制保留并适配；唯一替换的是自带知识库
（改为知识中枢知识图谱）。LangBot 自身成熟能力不重复验证，只验证与知识
中枢的对接点。

## 本轮完成

| 项目 | 结果 |
|---|---|
| 渠道目录 | 生产 `/api/product/settings/channels` 返回 **35 个适配器**，**35/35 available**；含 legacy 与 omni，不排除插件适配器 |
| 运行依赖 | 生产 venv 安装 7 个缺失 SDK，另按约束安装 11 个传递包；`httpx` 0.29.0→0.28.1；生产 venv **35/35** 适配器模块可导入 |
| 公开回调 | 挂载 LangBot 原生 `GET/POST /bots/<uuid>[/<path>]`、OneBot v11 反向 WS；产品壳 404 在 WebSocket 上下文返回正确状态 |
| 网关 | LAN 网关转发 `/bots/`、`/plugins/webhooks/`；识别 `Upgrade: websocket` 并做双向隧道 |
| 回调地址 | 渠道 API 返回 `callback_urls`（webhook + OneBot WS），前端显示回调/协议端地址 |
| 平台原生授权 | 飞书、钉钉、企业微信智能机器人、QQ 官方、Zalo 的一键创建/绑定接入；成功状态由服务端保存，凭据不进入 HTTP 响应 |
| 插件 Webhook | 挂载原生 `/plugins/webhooks/<installation_uuid>/<webhook_name>[/<path>]`，复用安装归属解析、限流、安全响应头 |
| 密钥脱敏 | 扩充 `inbound_secret`/`outbound_secret`/`signing_secret`/`channel_access_token` 等字段，不再回显 |
| 品牌 | 产品首屏与渠道页不显示上游品牌 |

## 生产变更

- 备份：`backups/kb-next-langbot-full-pre-20261221-1845/`，含
  `langbot.db`（SQLite backup，`integrity_check=ok`）、`config.yaml`、
  `state-before.txt`、`venv-freeze-before.txt`、`install.log`。
- 生产 venv：`/vol2/@appdata/trim.knowledgehub/kb-next/.venv`。
- 依赖：`discord.py 2.7.1`、`line-bot-sdk 3.28.0`、`matrix-nio 0.26.0`、
  `slack-sdk 3.53.0`、`python-telegram-bot 22.8`、
  `telegramify-markdown 1.4.4`、`websocket-client 1.9.2`、`httpx 0.28.1`。
- 重启：四组件均 active/running；核心 `/healthz` 200。
- 版本仍为 **1.1.0**（未改版本源、未打正式包、未推镜像）。

## 验证

- `kb-next/scripts/check.sh`：**807 passed + 62 passed，EXIT=0**；
  `ruff`、`compileall`、`check_no_flask`、`check_no_cloud` 全过。
- 定向：`test_step15_channels.py`、`test_step22_bot_webhooks.py`、
  `test_step23_channel_setup.py`、`test_step24_plugin_webhooks.py`、
  `test_gateway.py` 全部通过；新增加测试覆盖回调分发、WebSocket 升级、
  密钥脱敏、原生授权成功保存、插件 Webhook 错误映射。
- 生产 API：10 个 `/api/product/settings/*` 后台端点全部 200
  （`backend-settings-smoke.txt`）。
- 生产回调：核心与 LAN 网关未知 bot 返回 JSON 404；现有微信 bot 返回
  501（该适配器不支持统一 Webhook）；OneBot WS 握手返回 404 而非 500；
  未知插件 Webhook 返回 JSON 404（`callbacks.txt`、`plugin-webhooks.txt`）。
- 生产 UI：渠道下拉 **35 项**；企业微信表单 5 个密钥框均为 password；
  飞书“开始授权”生成二维码、等待状态正常、取消后关闭；`console_errors=[]`
  （`ui-channels.json`）。
- UI 巡检：`audit.py --quick` 末行 **`== FAIL: 0 ==`**；`matrix.py` 末行
  **`== 有问题的页面/视口: 0 ==`**（`ui-audit-quick.txt`、`ui-matrix.txt`）。
- 适配器导入：生产 venv **OK 35 / BAD 0**（`adapter-imports.txt`）。

## 保留边界

- 没有真实外部平台账号凭据，因此未做真实平台入站/回复与授权完成后的
  外部验收；已验证到“适配器可导入、配置可保存/启停、原生授权二维码
  可生成/可取消、回调入口可达”。
- Slack 的 `quick_setup`（用 Slack 配置令牌换 OAuth）已在后续 S-442
  补齐，见 `docs/evidence/step-23/slack-quick-setup-20261221/`；原记录
  保留说明上一轮边界。
- 原 LangBot 自带知识库/RAG 保持清退，未恢复；知识中枢知识图谱继续
  通过 `kb_core` 对接。
