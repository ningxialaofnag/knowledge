# 第 15 步独立复核

复核者：`step15-verifier`（只读；未修改文件、未提交、未触碰旧 `rag-stack`）。

## 最终复核（step15-verifier，2026-12-20）

结论：**pass**（0 blocker / 0 high / 0 medium；另记 3 项非阻塞低风险）。

首轮 F1–F4（`ce81468`）、F5–F7/F8（`ce81468`、`ec1eda2`、`c115b39`）与 F9 自身轮询锁回归（`78cd4f2`）均关闭。已启用 Bot 自身持 flock 时改名、换 token、重扫二维码全部成功并保持启用；跨账号冲突与“停→启”冲突仍被 409 拦截。HANDOFF/手册/ISSUES 已按用户新口径（不迁移旧 token、重新扫码、旧桥不作回退）重写。

验证：定向 **43 passed**；smoke **31/31**；`./scripts/check.sh` EXIT=0 = **705 passed + 54 passed**；证据见 `docs/evidence/step-15/`；kb-next 工作区干净，旧 `rag-stack` 未改，8765/8767 仍运行。

残余：真实微信扫码与收发、token 过期重登待切换窗口；群聊预检 `chat_type` 与适配器实际 `private` 的口径差异、`account_id` 空白比较、已启用但未运行时的外部锁探测为低风险加固项。

## 复核过程

### 第 1 轮：`cfc1a33` → needs_revision

4 medium：QR 原始响应可带 `bot_token` 进 debug 日志；审计读改写并发丢行；扫码成功但旧桥冲突时已启用 Bot 实际未停用；已启用 Bot 改配置绕过单轮询检查。低风险：提交计数/迁移口径笔误、HANDOFF/手册旧口径、`SOURCES` 缺 dingtalk、未授权入站可触发 CDN 下载。

修复：`ce81468` 修复 F1–F4、F7 与文档口径；`ec1eda2` 新增下载前 `precheck_inbound`，未授权不触发下载；`78cd4f2` 进一步加固 client 回调/CDN 日志与 JSON 形式令牌脱敏。

### 第 2 轮：`ce81468` 之后 → needs_revision（F9）

已启用 Bot 的适配器持有自身账号 flock 时，改名/换 token/重新扫码都会误报 `poller_conflict`，重扫还会被错误停用。`78cd4f2` 用 `check_lock` 只在“停→启”或 account_id 变化时探测 flock，并补两条自身持锁回归测试。

### 最终复验：`c115b39`（代码 HEAD `78cd4f2`）→ pass

F1–F9 全部关闭。F9 用真实 flock 复现：自身持锁改名+换 token 成功且 enabled；重扫返回 `status=success`、`enabled=True`、Bot 实际仍启用；改 account_id 撞另一启用 Bot 仍 `ChannelConflict(product_bot)` 且库未改；停用 Bot 持锁再启用仍被文件锁拦截且保持停用。

## 复核证据（当前 HEAD）

- `pytest tests/product/test_step15_channels.py tests/product/test_wechat_file.py -q` → **43 passed**。
- `tools/smoke_channel.py --json` → **31/31 checks true, pass=true**。
- `./scripts/check.sh` → **EXIT=0，705 passed + 54 passed**。
- `docs/evidence/step-15/` 的 43/31/705/54 与当前 HEAD 一致。
- `git status --short` 干净；旧 `rag-stack` 工作区干净；8765 `/api/health status=ok`、8767 `ok=true` 仍运行。

## 非阻塞低风险观察（记录，不阻塞第 16 步）

1. F8 预检在 `msg.group_id` 非空时传 `chat_type='group'`，但 `OpenClawWeixinEventConverter.target2yiri` 始终生成 `FriendMessage`，正式门禁实际收到 `chat_type='private'`；未来真实账号带 group_id 时可能出现预检跳过下载而正式门禁放行。当前群聊支持未实现也未真实验证，群聊落地前必须统一口径。
2. `update_channel` 的 `account_changed` 用原始 `account_id` 比较，锁身份用 `.strip()` 后值；若历史/手工数据带首尾空白，改为规范值时仍可能误判自身锁。产品写入的配置已 strip，不影响当前数据。
3. 已启用但当前未运行、且锁被未知外部进程持有时，改名/换 token 会在 API 层通过；适配器启动时仍会被自身 flock 拦住，不会双轮询。

## 残余（切换窗口）

- 真实微信扫码、真实文本/图片/文件收发、token 过期重登未做；旧 Node 桥仍在轮询同一账号。须先停旧智能体/旧桥，再扫码；不得双跑。
- 群聊/媒体预检异常时跳过下载但仍走正式门禁；预检与正式门禁之间白名单变化的竞态窗口仍存在。
- 第 17A 步二维码 UI、生产迁移/入口切换/fpk/镜像未做。
