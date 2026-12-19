# 知识中枢 · kb-next 交接单

更新时间：**2026-12-20 01:05**（产品版本 0.1.0-dev.1；第 15 步通过；独立复核 pass；标签 `handoff-lead-20261220-0105`）

## 当前状态

- **用户 2026-12-20 变更（优先）**：旧智能体整体停用；**不做旧微信 `token.json` 登录态迁移/映射**；新版本升级后重新扫码登录。旧 Node 通道只保留“是否仍在轮询”的健康探测，用于阻止同账号双轮询；切换时停用，**不再作为回退**。旧会话/资料第 14 步只读导入不受影响。
- **第 15 步（微信渠道接入）代码完成**：产品层扫码登录、入站白名单、同一 iLink 账号单轮询者、适配器文件/图片收发与失败降级、token 过期重登。旧 token 迁移入口不存在（`migrate_legacy.py` 仅有 `models/sessions/materials`；产品 API 无 `import-legacy`）。
- **扫码登录**：`POST /api/product/settings/channels/wechat/qr` 启动，`GET .../wechat/qr/<session_id>` 轮询，`POST .../cancel` 取消。扫码确认后服务端把 token/baseUrl/accountId 写入 LangBot bot，客户端响应不回显 token；登录结果新增 `ilink_user_id`，作为产品白名单 owner 种子。
- **单轮询者**：同 iLink 账号已有 enabled Bot 或旧 Node 桥仍轮询（健康口同 accountId）时，启用/改配置返回 409 `poller_conflict`；扫码已成功但冲突时先保存为停用。已启用 Bot 自身持有的 flock 不再误判为冲突：改名/换 token/重新扫码不会把本无其他轮询者的 Bot 停用。
- **白名单**：空名单拒绝、未命中拒绝、群聊默认拒绝、读取失败 fail-closed；完整路由 Workflow v3 在 `ensure`/Agent/模型前执行 `product.inbound.gate`，未授权只回提示、不建会话、不调模型。适配器在下载 CDN 媒体前做无审计预检，未授权不触发下载；正式门禁仍负责审计与放行。
- **适配器**：`openclaw_weixin` 入站文本/图片/文件下载与 MIME/大小检查，下载失败或超 10MB 明确降级；出站 File 与失败提示；token 过期重登；单轮询 flock。异常日志统一脱敏（含 JSON `bot_token` 形式）。
- **验证（2026-12-20 00:56）**：定向 `tests/product/test_step15_channels.py + test_wechat_file.py` **43 passed**；`tools/smoke_channel.py --json` **31/31**；`./scripts/check.sh` EXIT=0 = **705 passed + 54 passed**。证据见 `docs/evidence/step-15/`。
- **独立复核**：`step15-verifier` 首轮对 `cfc1a33` 给出 needs_revision（4 medium + lows）；`ce81468` 修复 F1–F4/F7、`ec1eda2` 关闭未授权下载、`78cd4f2` 修复 F9 自身轮询锁误伤并加固日志；最终对 `c115b39`（代码 HEAD `78cd4f2`）给出 **pass**（0 blocker/high/medium，3 项非阻塞低风险见 `review.md`）。
- **旧系统**：`rag-stack` 0.0.109 仍运行，工作区未改；8765 `/api/health status=ok`、8767 旧通道 `ok=true`。旧 Node 桥仍在轮询，**真实微信扫码/收发要等切换窗口**；本步未停旧智能体、未打 fpk、未推镜像。

## 本步交付（第 15 步）

| 项 | 结果 |
|---|---|
| 扫码登录 | `product/channels.py` 的 `start_wechat_qr`/`poll_wechat_qr`/`cancel_wechat_qr`；`settings/channels_api.py` 三个路由；token 只在服务端，响应无回声。 |
| 白名单 | `inbound_allowlist_json`；`gate_decision`/`inbound_gate`/`precheck_inbound`；路由 Workflow v3 首节点门禁；审计 `channels/inbound-audit.jsonl`。 |
| 单轮询者 | DB enabled Bot 查重、旧桥健康口探测、账号 flock；仅“停→启”或 account_id 变化时探测 flock，避免目标自身误伤。 |
| 适配器 | `openclaw_weixin.py` 入站图片/文件/语音下载、出站 File、失败提示、token 过期重登、单轮询锁、日志脱敏、下载前预检。 |
| 登录结果 | `openclaw_weixin_api/types.py` `LoginResult.user_id`；`client.py` 从 `ilink_user_id` 填充；`credential_setup.py` 存入扫码会话。 |
| 操作/文档 | 注册 `product.inbound.gate` 操作与 `OPERATION_DOCS`；施工计划 v1.7；开发手册 2026-12-20 渠道变更加注。 |
| 测试/证据 | `tests/product/test_step15_channels.py`、`test_wechat_file.py`、`tools/smoke_channel.py`、`docs/evidence/step-15/`。 |

## 本步实测修掉的缺陷

- **S-304**（复核 F1）：QR 调试日志打印原始响应可带 `bot_token`；改为只记 status+token 是否存在，适配器异常日志统一脱敏并移除 traceback。
- **S-305**（复核 F2）：入站审计读改写并发可能丢行/共用临时文件；加 `_audit_lock` 并改用 pid/线程唯一临时文件。
- **S-306**（复核 F3）：扫码成功但旧桥冲突时，已启用 Bot 实际未停用；`enable=False` 现在真正写 `enable=False`。
- **S-307**（复核 F4）：已启用 Bot 改配置可绕过单轮询检查；`update_channel` 持锁并按最终 config+enable 检查。
- **S-308**（复核 F5）：初版提交信息写 42/42（实际 31/31）且声称删除了基线不存在的迁移入口；在 `ce81468` 提交信息中更正。
- **S-309**（复核 F6）：HANDOFF/手册仍写旧 token 映射与回退；本文件已重写，手册表行改为“不导入、重新扫码”。
- **S-310**（复核 F7）：`SOURCES` 缺 `dingtalk`，钉钉放行后会卡在 ensure；已补。
- **S-311**（复核 F8）：未授权发送者仍触发适配器 CDN 下载；新增下载前预检（无审计、正式门禁不替代）。
- **S-312**（复核 F9）：已启用 Bot 自身 flock 被当冲突，改名/换 token/重扫失败甚至被停用；仅停→启或换账号时探测 flock，补自身持锁回归测试。另补 JSON 形式令牌脱敏。

## 当前已知 / 偏差

- **真实微信扫码、真实文本/图片/文件收发、真实 token 过期重登**未做：旧 Node 桥仍在轮询同一账号，须用户约定的切换窗口先停旧智能体/旧桥，再扫码；不得双跑。模拟扫码由 `tools/smoke_channel.py` 的 `FakeCredentialSetup` 提供，不能替代真实 iLink。
- 渠道设置页二维码 UI 属第 17A 步；本步做到 API。QQ/企微/钉钉/飞书适配器保留但未配置、未验证，不在验收单写“可用”。
- 旧会话/资料只读导入保留；旧智能体停用是切换动作，本步未执行。真实生产迁移、入口切换、fpk、镜像均未做；旧知识维护 worker 继续由旧 cron 运行。
- 用户壳 `main.py` 仍是第 4 步最小开发核心；页面（`/agent`、资料区、设置六节、`/writing`）与飞牛入口按 WBS 在第 16/17 步接线并经另机验收。

## 下一步

进入 **第 16 步：用户壳迁 Quart、路由逐条去向、`/writing` 与飞牛入口**。真实微信扫码切换窗口并入第 20 步（需用户确认）；在此之前不停旧智能体。第 15 步非阻塞低风险项见 `docs/evidence/step-15/review.md`，群聊/锁身份等留待第 17A/19 步统一收口。
