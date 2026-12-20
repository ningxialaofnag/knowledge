# 第 15 步证据：微信扫码登录、入站白名单与单轮询者

日期：2026-12-20。代码提交：`cfc1a33`（初版）+ `ce81468`（独立复核修复）+
`ec1eda2`（未授权预检）+ `78cd4f2`（自身轮询锁误伤修复）。证据均在 `/tmp` 临时产品数据根
与临时旧数据副本上运行，未写生产 `rag-stack`、未停旧服务、未打 fpk、未推镜像。
证据不包含明文 token。

## 用户变更（优先于手册 v1.2 旧文字）

- 旧智能体整体停用；**不做旧微信 `token.json` 登录态迁移/映射**，升级后在新版本
  重新扫码登录。
- 旧 Node 通道只保留“是否仍在轮询”的健康探测，用于阻止同账号双轮询；切换时停用，
  不再作为回退。
- 第 14 步已完成的旧会话/资料只读导入不受本变更影响。

## 复跑命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next

# 1) 第 15 步专项（入站门禁、扫码结果、单轮询者、适配器文件收发）
.venv/bin/python -m pytest tests/product/test_step15_channels.py \
  tests/product/test_wechat_file.py -q > docs/evidence/step-15/step15-tests.txt 2>&1

# 2) 真实 boot + 模拟 iLink 扫码/收发（临时数据根）
.venv/bin/python tools/smoke_channel.py --json --out /tmp/kb-step15-smoke-qr.json \
  > /tmp/kb-step15-smoke-qr.log 2>&1

# 3) 全量检查
./scripts/check.sh > docs/evidence/step-15/check.txt 2>&1
```

## 结果（2026-12-20 冻结）

- `tools/smoke_channel.py --json`：**31/31 全 true**（`smoke.json`、`smoke.log`）。
- `pytest tests/product/test_step15_channels.py tests/product/test_wechat_file.py -q`：
  **43 passed**（`step15-tests.txt`）。
- `./scripts/check.sh`：**EXIT=0 = 705 passed + 54 passed**（`check.txt`）；
  ruff、compileall、`check_no_flask`、`check_no_cloud` 全过。
- 旧 `rag-stack` 工作区无改动；旧 8765 `/api/health status=ok`、旧 8767 通道
  `ok=true` 仍运行，旧 Node 桥没有停。

### 扫码登录（用户新口径）

- `POST /api/product/settings/channels/wechat/qr` 只返回 `session_id`、二维码
  data URL、过期时间；`GET .../wechat/qr/<session_id>` 轮询。扫码确认后服务端
  将 token/baseUrl/accountId 写入 LangBot bot，客户端响应中不出现 token
  （`qr_token_not_echoed`、`channel_token_not_echoed`）。
- 扫码等待 → 成功 → 旧桥仍在时保存为停用（`saved_disabled`，不丢登录态）→
  停旧桥后再次扫码自动启用（`qr_happy_path_enabled`），同一账号只保留一个
  wechat bot（`qr_single_wechat_bot`）。
- 登录结果新增 `ilink_user_id`，作为产品入站白名单的 owner 种子
  （`qr_owner_allowlist_seeded`）；`tests/product/test_wechat_file.py` 覆盖
  `LoginResult.user_id` 传递。
- 旧入口已移除：`scripts/migrate_legacy.py channel` 不再存在，
  `/api/product/settings/channels/wechat/import-legacy` 返回 404
  （`legacy_import_route_removed`）。

### 入站白名单与单轮询者

- 空名单拒绝、未命中拒绝、群聊默认拒绝；白名单读取失败 fail-closed。
- 完整路由 Workflow v3 在 `ensure`（建会话）和 Agent/模型调用之前执行
  `product.inbound.gate`；未授权只回提示，不建会话、不调模型
  （`workflow_denied_before_model`、`workflow_denied_no_conversation`）。
- 同一 iLink 账号在 DB 中已有 enabled bot 或旧 Node 桥仍轮询（健康口返回同
  accountId）时，启停接口返回 409 `poller_conflict`；文件锁路径与适配器一致。
- `openclaw_weixin` 的旧 v1/v2 内置路由自动升级到 v3
  （`route_v2_upgraded`），保留 gate，不重建外部入口。
- 独立复核修复：QR 原始响应不再进 debug 日志；适配器异常日志统一脱敏；入站审计
  加锁串行；已启用 Bot 遇旧桥冲突会被真正停用；已启用 Bot 改配置按最终
  config+enable 检查单轮询；`SOURCES` 补 dingtalk；未授权发送者在适配器下载
  前被预检拦下（仍交给路由 Workflow 正式门禁记录/拒绝）；已启用 Bot 自身持锁
  时，改名/换 token/重新扫码不再误报 `poller_conflict`，也不会被错误停用。

### 微信适配器文件收发

- 入站文本、图片、文件：下载 CDN media，图片识别 MIME；文件保留名称/大小/字节；
  失败或超过 10MB 明确降级，不伪装成收到。
- 出站文本与 File：发送字节；无内容/读取失败/空文件/超 10MB 时先通知用户并抛错；
  不支持的类型返回说明并记录，不伪造成功。
- token 过期（errcode -14）触发重登并继续；`FILE` 等入站通过转换器单测与冒烟
  双重覆盖。

### 渠道支持矩阵（不夸大）

| 平台 | 适配器代码 | 本机配置 | 本轮结论 |
|---|---|---|---|
| 微信（个人号 iLink） | `openclaw-weixin` | 扫码后可配置 | 模拟收发与门禁通过；真实扫码/收发在切换窗口验证 |
| QQ | `qqofficial` | 未配置 | 代码保留；未配置、未验证 |
| 企业微信 | `wecom` | 未配置 | 代码保留；未配置、未验证 |
| 钉钉 | `dingtalk` | 未配置 | 代码保留；未配置、未验证 |
| 飞书 | `lark` | 未配置 | 代码保留；未配置、未验证 |

## 交付物

- `src/langbot/pkg/product/channels.py`：产品渠道服务（QR 登录、白名单、
  单轮询者、启停、审计日志）。
- `src/langbot/pkg/product/settings/channels_api.py`：渠道读/写/扫码/启停 API。
- `src/langbot/pkg/platform/sources/openclaw_weixin.py`：入站文件/图片、出站
  File、失败提示、过期重登、单轮询锁与旧桥探测。
- `src/langbot/pkg/api/application/product_operations.py`、`operation_docs.py`：
  `product.inbound.gate` 操作。
- `src/langbot/pkg/product/webchat.py`：路由 Workflow v3 门禁。
- `src/langbot/libs/openclaw_weixin_api/client.py`、`types.py`：登录结果补
  `user_id`。
- `src/langbot/pkg/platform/credential_setup.py`：把 `ilink_user_id` 存入
  扫码会话。
- `tests/product/test_step15_channels.py`、`tests/product/test_wechat_file.py`、
  `tools/smoke_channel.py`。
- 施工计划 v1.7、开发手册 2026-12-20 变更说明。

## 边界与残余

- **真实微信扫码**尚未在本轮执行：旧 Node 桥仍在轮询同一账号，需要用户约定的
  切换窗口。该窗口必须先停旧智能体/旧桥，再扫码；不得双跑。真实收发（文本/
  图片/文件、出站文件、token 过期重登）同样等该窗口复核。
- 模拟扫码由 `tools/smoke_channel.py` 的 `FakeCredentialSetup` 提供；它验证的是
  产品层 API、token 不回声、白名单种子和单轮询者，不替代真实 iLink 网络扫码。
  `OpenClawWeixinClient.login` 的 `ilink_user_id` 传递由单测覆盖。
- 旧会话/资料只读导入（第 14 步）保留；旧智能体的停用是切换动作，不在本步实际执行。
- 生产迁移、生产入口切换、fpk、镜像均未做；旧知识维护 worker 继续由旧 cron 运行。

## 独立复核

见 `review.md`。
