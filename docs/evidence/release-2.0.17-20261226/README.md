# 知识中枢 2.0.17 发布与本机升级证据

日期：2026-12-26（Asia/Shanghai）
版本：**2.0.17（个人版）**；发布提交 `004b17a3d7b80ef6485cc6602693e735656e89dd`；注释 tag `v2.0.17`（对象 `07718d846dfc049d87bb0527d4566b66087e8bb2`）。
前序：`67e49e54` 为 S-609 实现，`d48ab87b` 为 2.0.16 发布提交（上线后现场发现取消登录竞态，已被 2.0.17 取代并从两站发行版清理；Git 标签与历史保留）。NAS 及 Hnas 未动。

## 本版内容

- **S-609 应用内豆包登录与同步**：在「系统设置 → 对话记录 → 豆包聊天记录」点「登录豆包」，用手机抖音扫码确认（豆包账号通用），不需要电脑版豆包，也不依赖 `Downloads` 外部守护。
  - 登录后可选同步到：知识中枢的「对话记录」（写入 `data/conversations/`，可在旧壳「对话记录」页查看）或本机文件夹（包括移动硬盘/U盘，只导出 Markdown，不写入知识中枢对话记录）。
  - 同步时间：仅手动、每 N 分钟、每天固定时间（`HH:MM`）；只在知识中枢应用进程运行期间执行。首次完整同步、之后只补新消息。
  - 目标文件夹不可写/拔盘/未挂载时本轮直接失败并保留缓存与已导出文件；接回后重试继续。写入用同目录临时文件 + 原子改名；换目标时不拿旧清单删新目录文件。
  - 登录 Cookie 只写本机 `data/doubao_session.json`（0600），接口、状态与日志不返回/不记录；`data/doubao_cache` 只缓存纯文本消息。
  - 长会话分块：≤800 条一份；更大按历史月份、单月超过 4000 条再按 3000 条，首轮之后的新消息按天。消息时间到秒，避免同分钟相同内容被当作重复（本机 13005 条全部保留）。
  - 旧的「选择豆包导出的文件…」主入口已移除；旧后端上传接口保留兼容。
- **2.0.17 补漏（取消登录竞态）**：2.0.16 生产验证时发现，点「取消登录」后仍在飞的 `check_qrconnect` 请求返回会把状态从 `idle` 覆盖回 `waiting_scan`。修复：取消/重新登录立即作废旧代次；轮询线程每次网络请求返回后、保存登录态前都复核代次与停止标记；新增“卡在扫码请求中途再取消，2 秒后仍为 idle”的回归（`tests/test_doubao_sync.py` 67/0）。

## 测试与巡检

| 项目 | 结果 | 证据 |
|---|---|---|
| kb-next 全量门禁 | **1476 passed + 180 passed，rc=0**；hv 80s、峰值内存 0.53GB、峰值 CPU 97% | `full-check.txt` |
| 根工程相关回归 | `test_doubao_sync.py` **67/0**（扫码状态机、取消竞态、Cookie 0600/不泄漏、首次/增量、两种目标、拔盘失败、分块、秒级时间、调度、配置、路由、界面）；`test_workdir.py` **43/0**；`test_conv_sync_simplify.py` **23/0**；`test_dirsync.py` **29/0**；`test_upload_dir_safety_1212.py` / `test_conv_auto` / `test_conv_sync_lock` / `test_conv_sources` / `test_conv_dedupe` / `test_paths_env_1212` 全过 | `root-tests.txt` |
| 隔离真实登录态实跑 | 18 个会话，首次 104.7s / 13005 条消息 / 40 个 Markdown / 16.79MB；第二次 3.0s / 新增 0 / 更新 0；峰值内存 0.19GB；秒级时间戳重渲染 13005/13005 全部入库 | `docs/evidence/s609-doubao-inapp-20261226/live-sync-isolated.txt`、`regen-seconds-check.txt` |
| 隔离实例界面巡检 | 旧壳设置页 1440x900 / 390x844 / 768x1024 均 **FAIL:0** | `docs/evidence/s609-doubao-inapp-20261226/ui-audit-settings-*.txt` |
| 2.0.17 生产设置巡检 | **107 项 ok、0 失败，`== SETTINGS: OK ==`**（5 档宽度、17 节逐一切换、控制台无报错） | `prod-settings-check.txt` |
| 2.0.17 生产登录取码/取消 | 生产 `start` 返回二维码（不把二维码内容写入证据）；`cancel` 后 2 秒 `state=idle`、`connected=false`；修复前 2.0.16 实测为 `waiting_scan` | `prod-login-cancel-check.txt` |
| 2.0.17 生产接口 | `/api/about` = **2.0.17 / 004b17a3…**；`/api/health`、`/api/version`、`/api/workdir`、`/api/classify/status`、`/api/conv/sync/status`、`/api/conv/sync/doubao/status`、`/?page=settings`、`/agent-settings?embed=1&only=classify` 全 200；页面含 `csDoubaoSlot` / 「登录豆包」，旧选导出文件主入口不在页面中；升级后再查更新 `up_to_date` | `prod-api-check.txt`、`about-after.json`、`update-status-after.json`、`update-check.json` |

## 安装包

| 包 | 字节 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.17_all.fpk` | 88,031,184 | `c5627bd229e3152592649c58b4155ad9d5bde7b6fb51da950d2c1658feedb85f` |
| `dist/知识中枢-2.0.17-macOS.dmg` | 57,984,031 | `8f9d9429bb6ee1a12a1609cae8d5086b06fa049fff80d42c0fb08d7b2da20612` |

- FPK manifest `version = 2.0.17`，载荷含 `kb/doubao_sync.py`、`kb/templates/main.html` 及 `csDoubaoSlot`。
- DMG Info.plist `CFBundleShortVersionString` / `CFBundleVersion` = 2.0.17，payload 内 `doubao_sync.py` 含 `_login_still_current`（5 处）。
- 构建日志见 `build-fpk.txt`、`build-dmg.txt`、`package-version-check.txt`。

## 发布

- `release-upload.txt`：GitHub 发行版 `v2.0.17` id **498064812**，两附件 `uploaded`；清理旧发行版 v2.0.16。Gitee 发行版 `v2.0.17` id **1517559**，两附件上传成功；清理旧发行版 v2.0.16。两站最终只剩 v2.0.17（Gitee 另自动带源码 zip/tar.gz）。
- `release-remote-check.txt`：GitHub 远端 main = `004b17a3…`、tag = `07718d84…`，两附件大小与本地一致（88,031,184 / 57,984,031）；Gitee 附件 HTTP 实际 Content-Length 同本地一致；Gitee release 列表只有 v2.0.17。
- `gh-push.txt`：GitHub 镜像推送成功，版本 2.0.17。
- `docs/下载.md` 已由 `kb_download_page.py` 更新为 2.0.17，并 `--check` 通过。
- 2.0.15 之前的本机生产是 2.0.14；本轮先官方自升级到 2.0.16（操作 `20261226-130242-37386f`，2.0.14→2.0.16），再升级到 2.0.17（操作 **`20261226-131044-26235a`**，2.0.16→2.0.17，state=done，from_version=2.0.16，message=已升级到 2.0.17）。最终 `/api/about` = **2.0.17 / 004b17a3…**；再查更新 `up_to_date`。
- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.16-20261226`（473M，0700）与 `知识中枢-backup-pre-2.0.17-20261226`（474M，0700），含 `.kb-release.json`、`config.py`、`data/`。

## 边界和待用户操作

- **真实手机扫码确认尚未由用户完成**：生产 `/api/conv/sync/doubao/status` 目前 `connected=false`、`configured=false`，生产 `data/` 没有 `doubao_session.json`。账号登录后的真实会话同步已在 `/tmp` 隔离目录用本机既有豆包登录态实跑验证；不把它写成用户已扫码/已验收。
- 旧的 `com.kevin.doubaosync`（`~/Downloads/doubao/tools/sync.mjs --daemon`）仍是运行中的旧方案，**本轮没有停它**，免用户在扫码前断档；用户在新界面扫码登录成功后，再停旧守护并清掉它的 LaunchAgent，避免两套同时同步。旧守护目录/脚本未纳入安装包，也未删除用户文件。
- 未改 NAS、Hnas、WPS/真实模型/外部渠道授权；未改 Windows。
- 「即时同步全部」在已应用内登录豆包时会在后台顺手启动豆包同步；没有登录时仍只同步 DeepSeek Harness / WorkBuddy 等原有来源。
