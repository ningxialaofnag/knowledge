# 搬家后 macOS 生产恢复（2026-12-27）

无产品代码改动，无新版本。搬家后核对与恢复记录，最终版本仍为 2.0.72。

## 现象

- 新机 `kevin-mac-mini.local`，macOS 26.7.5（arm64），`/Applications/知识中枢.app` 已是 2.0.72。
- 仓库 `/Users/kevin/知识中枢`：`sync-055` 干净，HEAD `a93ba5d77`（`v2.0.72` 标签之后 6 条 A-10 追加提交），Gitee `main` 同 hash。2.0.72 的 DMG/ZIP/FPK 哈希与发布清单一致，A-10 证据目录都在。
- 但 `8765/8766/8767/8768/8770/8771` 全未监听，无知识中枢进程；`~/Library/Application Support/知识中枢` 整个目录不存在（搬家未带过来）。搬家前日志显示代码与运行时就在该目录。
- 丢失的是应用级目录：官方 payload、`runtime/`（Python 3.12.16、两套 venv、向量模型）与 `知识存储位置.txt` 指针都缺。知识数据 `~/知识中枢资料`（811M，239 篇文档）仍在。
- 备份卷 `/Volumes/备份/Home/Library/Application Support/知识中枢/runtime` 是 2026-12-26 的快照，只有运行时、没有 2.0.72 payload，且缺 2.0.72 新依赖。

## 恢复步骤

1. 只读挂载本机 `dist/知识中枢-2.0.72-macOS.dmg`（SHA-256 `a166204085723b1f2529879a93d593e85a616bd4755b43015e170d289e336799`，与本次发布 `artifacts-sha256.txt` 一致），确认 payload `config.py` 的 `VERSION` 为 `2.0.72`（2968 个文件）。
2. 用 `rsync -a` 把 payload 铺进 `~/Library/Application Support/知识中枢/`；代码来自本机 2.0.72 官方发行包，不用备份里的旧代码。
3. 用 `hv` 把备份卷 `runtime/` 原路径 `rsync -a` 回 `~/Library/Application Support/知识中枢/runtime/`（2.6G、37s、峰值内存 0.11G、退出 0）。`venv` / `agent-venv` 的绝对路径 symlink 因此仍然有效，两个 Python 均报 3.12.16。
4. 恢复 `知识存储位置.txt`，首行为 `/Users/kevin/知识中枢资料`（与知识根内 `.knowledgehub-root.json`、`系统数据` 结构一致）。
5. 运行 `mac/install.sh --check`：Python、两套 venv、向量模型 ✓；缺 `Vision`/`Quartz`。按 `deploy/requirements-agent.txt` 的版本 `13.1` 给 `agent-venv` 补装 `pyobjc-core / pyobjc-framework-cocoa / coreml / quartz / vision`，再检全部 ✓（`check_rc=0`）。
6. 打开 `/Applications/知识中枢.app`；桌面壳 `AppShell.swift` 用 `KB_HTTP_PORT=8765 / RAG_API_PORT=8766 / KB_LEGACY_PORT=8767 / KB_AGENT_PORT=8768` 调 `mac/kbctl start`。四个服务全部就绪。
7. 用 macOS System Events 加入登录项：`知识中枢 | /Applications/知识中枢.app | hidden=false`。未做真实重启/重新登录验证。
8. 发现搬家同样漏了 `~/.config/knowledgehub`（备份卷 `/Volumes/备份/Home/dotfiles/.config/knowledgehub` 有、新机不存在，内含 `git-credentials`、`gitee-token`、`github_pat`、`gh_deploy_key` 等）。整目录 `cp -Rp` 回 `~/.config/knowledgehub`，目录 700、密钥文件 600；未打印任何内容。
9. 凭据补回后重推：Gitee 用 git 自带 store helper 指定恢复出的 `git-credentials`，`a93ba5d77..53f1b0464 sync-055 -> main`；GitHub 用 `scripts/kb_gh_push.sh` 的 SSH over 443 通道，`a93ba5d77..53f1b0464 sync-055 -> main`，tag 已是最新。

## 验收（2026-12-27 21:43 CST）

| 项目 | 结果 |
|---|---|
| `/api/about` | `version=2.0.72`，`ok=true` |
| 四服务 `/health` | 8765=200、8766=200、8767=200、8768=200 |
| `mac/kbctl status`（带 App 的 8767/8768 端口环境） | app 8767、api 8766、agent 8768、gateway 8765 全部正常 |
| `/api/stats` | docs=239、chunks=28629、nodes=1443、edges=6354、workdocs=239 |
| `/api/search?q=国电电力北京分公司&k=3` | hybrid，count=3，bm25_ready=true |
| 首页 `/` | HTTP 200（663,450 字节） |
| App 启动后 `app.log` | 21:42 起 ERROR/Traceback = 0 |
| 登录项 | 知识中枢 → `/Applications/知识中枢.app` |
| 两端镜像 | Gitee `main` = `53f1b0464`；GitHub `main` = `53f1b0464`（`kb_gh_push.sh` 自检：远端 main 与本地 HEAD 一致） |

## 冷启动复验（2026-12-27 21:45 CST）

- 先 `osascript` 让 App 正常退出：桌面壳 `applicationWillTerminate` 调 `stopOwnService()`，App 进程与四个服务全部退出，8765–8768 均无监听、无残留进程。
- 再 `open -na /Applications/知识中枢.app` 从零冷启动：**8 秒**四服务全部就绪（8765 网关、8766 API、8767 旧站、8768 智能体）。
- `/api/about`：`version=2.0.72`、`ok=true`；`/api/stats`：docs=239、chunks=28629、nodes=1443、edges=6354。
- `/api/search?q=国电电力北京分公司&k=3`：hybrid，count=3，bm25_ready=true。
- 冷启动后 `app.log`：ERROR/Traceback = 0；`agent.log` 仅有旧 LangBot 子进程退出时的一条「标准输出流已关闭」（进程退出噪声，非功能报错）。
- 登录项仍为 `知识中枢, 豆包`；真实重启/重新登录后的自动拉起未验证（避免中断当前会话，不做真实重启）。
- 说明：普通 `git ls-remote gh`（HTTPS）仍受本机 `http.https://github.com:443.proxy=127.0.0.1:8899` 影响（该代理未运行），GitHub 同步以 `scripts/kb_gh_push.sh` 的 SSH 通道为准。

## 补验：界面与 OCR（2026-12-27 21:47–21:49 CST）

- **桌面 App 界面已真实渲染**：只读无障碍树（窗口 1280×872，WebArea `http://127.0.0.1:8765/?page=agent`）显示「智能写作」「服务正常」「已是最新，v2.0.72」、最近对话与全部导航入口。本机未授予 CUA 截屏所需「屏幕录制」权限，因此未截屏，未改任何权限。
- **只读接口抽查**：`/`、`/api/health`、`/api/version`、`/api/stats`、`/api/docs`、`/api/kpages`、`/api/graph`、`/api/ingest/progress`、`/api/workdir` 均 HTTP 200；`/api/health` 为 `status=ok`。（同时猜测的 `/api/settings`、`/api/agent/health`、`/api/tasks` 为 404，仅为路径不存在，非故障。）
- **系统 Vision OCR 可用**：`runtime/venv` 与 `runtime/agent-venv` 均 `import Vision, Quartz` 成功；用 `ocr_engine.ocr_image()` 对仓库内证据截图 `docs/evidence/audit-fix-S511-S560/FINAL-RECHECK-20261226-B/1440x900_agent.png` 实测识别出 **285 字、0.75s**（含「知识中枢」「服务正常」「知识概览」等），证明补装的 pyobjc 13.1 生效。
- 写入落点：应用运行目录 `~/Library/Application Support/知识中枢/data` 不存在，21:45 后的新写入全部落在知识根 `~/知识中枢资料`（`系统数据/*`、`系统数据/product/langbot.db` 等）。

## 漏迁补齐：镜像自动同步 launchd（2026-12-27 21:50 CST）

- 扫描备份卷 `~/Library/LaunchAgents` 共 23 个 plist，唯一指向知识中枢的是 `com.kevin.kbsync.plist`：`/bin/bash /Users/kevin/知识中枢/scripts/kb_sync_all.sh`，`StartInterval=1800`、`RunAtLoad=true`，日志 `~/Library/Logs/kbsync.{log,out.log,err.log}`。新机 `~/Library/LaunchAgents` 原本只有 `sh.brew.colima.plist`，该代理未随迁。
- 清单 `~/.config/knowledgehub/sync-repos.conf` 里只有 `/Users/kevin/知识中枢` 一个仓库。脚本无强制推送，推送前先过 `secret_scan.sh` 与通用密钥/内网地址闸门。
- 已从备份卷原样复制 plist 到 `~/Library/LaunchAgents/com.kevin.kbsync.plist`（644），按 HANDOFF「自动同步」章节的重新安装方法 `launchctl bootout` + `launchctl bootstrap gui/$(id -u)` 加载。
- 加载后首轮实测：`launchctl print` 显示 `runs = 1`、`last exit code = 0`、`state = not running`（正常退出）、`run interval = 1800 seconds`；日志 21:50:03–21:50:23 记录 GitHub/Gitee 均「已同步（bc6365a / 1 tag）」、「本轮结束：1 个仓库，失败 0 个」；`kbsync.err.log` 为 0 字节。
- 说明：首轮因两端本来就同点，没有真正执行 push；下一次有新提交时由该代理自然推送，届时再核对两端远端 hash。

注：不带 App 环境直接 `mac/kbctl start` 会用默认 `8770/8771` 起旧站/智能体；打开 App 后 AppShell 会按自己的 `8765-8768` 选择重新接管，与搬家前 17:01 的运行形态一致。后续重启请直接打开 App，避免两次起服务。

## 补充实测：含新提交后的真实推送（2026-12-27 22:10 CST）

- 提交 `9ab213d0f` 后 `com.kevin.kbsync` 定时轮（21:56、22:02）实测：Gitee 自动推成功（`bc6365af9..9ab213d0f`），GitHub 自动推失败两次。`~/Library/Logs/kbsync.err.log` 原文：`unable to access 'https://github.com:443/ningxialaofnag/knowledge.git/': Empty reply from server` 与 `Recv failure: Can't assign requested address`。
- 根因：`scripts/kb_sync_all.sh` 的 GitHub 分支推送仍走 HTTPS + 钉 IP（`norm_gh_url` 得 `https://github.com:443/...`，`GH_CFG` 加 `curloptResolve`），而 `scripts/kb_gh_push.sh` 注释已写明该通道对持续传输会被掐、传输应走 SSH over 443；`kb_sync_all.sh` 没有调用 `kb_gh_push.sh`。
- 手工补推：`bash scripts/kb_gh_push.sh` 显示「通道：SSH over 443 → ssh.github.com」，`bc6365af9..9ab213d0f sync-055 -> main`，退出码 0，回显「远端 main = 9ab213d0f627af9e7fc444722192019636a1c74e（与本地 HEAD 一致）」。
- 补推后核对：本地 HEAD `9ab213d0f`；`git ls-remote gitee refs/heads/main` = `9ab213d0f627af9e7fc444722192019636a1c74e`；`kb_gh_push.sh --dry-run` 补推前 GitHub 远端为 `bc6365a`，手工补推后两端一致。
- `launchctl print gui/$(id -u)/com.kevin.kbsync`：`state = not running`、`runs = 1`、`last exit code = 1`（对应 22:02 那轮 GitHub 失败）、`run interval = 1800 seconds`。
- 按 AGENTS.md 铁律，未改 `scripts/kb_sync_all.sh`，问题已登记 `docs/ISSUES.md` S-712（待批准后改走 SSH over 443 并复验）。
- 搬家范围说明：本轮仅同步 DSH 自己的数据（`~/.dsh`、`知识中枢资料`、应用运行数据、`bin`、`Documents/deepseek-harness` 等）；未再碰任何其他项目目录。

## 补充实测：S-712 登记与闸门退化（2026-12-27 22:12–22:31 CST）

- 22:12:32 手工 `launchctl kickstart -k gui/$(id -u)/com.kevin.kbsync` 触发第 2 轮（`runs=2`）：脚本探测到 GitHub IP `20.6.7.17`，但 HTTPS `ls-remote` 无结果，`rsha` 为空。
- 闸门因此退化为逐文件扫描全树（`git ls-files` 共 8149 个文件），约 22:30:03 输出 `[闸门] ✗ 知识中枢 待推送内容里疑似有密钥/内网地址，本轮不推`，列出 12 个 `docs/evidence/...` 历史文件的行号（逐行核对：全部为误报——sha256 哈希串里的 11 位连续数字被手机号规则 `1[3-9][0-9]{9}` 命中（`summary.json`、`matrix.json`、`case.json`、`confirm-events.json` 等）；`docs/evidence/audit-fix-S511-S560/W-60/README.md` 命中为描述密码夹具的说明行。项目自带 `secret_scan.sh` 未阻断，这些文件也早已在两端仓库中，不是本轮新泄露。
- 22:30:07/22:30:12 最终校验两端「已同步（9542301 / 1 tag）」，22:30:12 本轮结束「失败 1 个」，`launchctl print` 显示 `last exit code = 1`、`state = not running`。
- 同轮前（22:10）已登记 S-712 并提交 `9542301c1`；22:31 追加 S-712 误报核对与文档同步，提交 `aacd1f314`。
- 已再用手工通道推送：`git push gitee sync-055:main` rc=0；`bash scripts/kb_gh_push.sh` 走 SSH over 443 rc=0，远端 `main = aacd1f3145c0b3b8b61a87bbf91ad61140d12bf7`，与本地 HEAD、Gitee `main` 一致，`git status --short` 为空。
- 当前 `com.kevin.kbsync` 仍每 1800 秒自动运行；在 S-712 获批修复前，GitHub 自动推仍可能失败并触发全树扫描。

## 收口只读校验（2026-12-27 22:31–22:35 CST）

- 登录项（System Events）：`DeepSeek Harness, 豆包, 知识中枢, WorkBuddy`；`com.kevin.kbsync.plist` 在 `~/Library/LaunchAgents`（899 B、644）；launchd 代理已加载、`runs=2`、`state = not running`、`last exit code=1`（触发轮结果，见上）。
- `git`：本地 `8994a7843`，工作区干净；Gitee 与 GitHub `main` 均 `8994a784373fa7940246b0a967940804289e8f37`。
- 版本自检：直接用默认 `python3` 跑 `scripts/kb_ver.sh --check` 得 rc=134 —— 默认 `python3` 是 Homebrew python@3.15 `3.15.0`（为 macOS 27.0 构建），本机 macOS 26.7.5 报 `dyld: Symbol not found: _dup3`。改用项目 venv（`PATH="$PWD/venv/bin:/usr/bin:/bin:/usr/sbin:/sbin" ./scripts/kb_ver.sh --check`）后 rc=0，11 项全 ✓，版本一致 `2.0.72`。已登记 `docs/ISSUES.md` S-713（仅登记未修）。


## S-712/S-713 修复与验证（2026-12-27 22:40–22:46 CST）

用户同意继续处理后，把搬家恢复登记的两条待修在主线修完；不升版本（仍 2.0.72），无生产重启/数据改动。

- **提交**：`8e9441386`（`sync-055`），本地/Gitee/GitHub `main` 均为 `8e9441386cdfd727fc33a5f00aa23e1725761977`，工作区干净。
- **S-712（`scripts/kb_sync_all.sh`）**：GitHub 推送先走 SSH over 443（与 `kb_gh_push.sh` 同通道/密钥环境变量，未直接调用它，避免绕过安全闸门），失败退回 HTTPS 钉 IP；`ls-remote --symref ... HEAD refs/heads/*` 一次取回分支列表，远端引用读不到或目标分支缺失时跳过本轮（`rc=1`，不再全树扫描）；仅空仓首推才全树过闸门。新增 `kb-next/tests/product/test_sync_all_git_channel.py` 6 条本地裸仓回归。
  - 模拟：SSH 首选 + 闸门只扫新增、远端不可读、目标分支缺失、空仓首推、HTTPS 钉 IP 兜底、新增敏感文件仍被拦、Gitee 正常推/不可达 —— 全部符合预期。
  - 真实网络 `--dry-run --repo /Users/kevin/知识中枢`：rc=0，日志 `用 SSH over 443`，github/gitee 已同步（`s712-dryrun.log`）。
  - 真实 `launchctl kickstart -k gui/$(id -u)/com.kevin.kbsync` 第 3 轮：22:44:29–22:44:58（约 29 秒），`github 已同步（8e94413 / 1 tag）`、`gitee 已同步（8e94413 / 1 tag）`、`本轮结束：1 个仓库，失败 0 个`；`launchctl` `state = not running`、`runs = 3`、`last exit code = 0`（`s712-kbsync-round3.log`）。
  - 额外修复（测试暴露）：新增提示中 `$target，` 在 macOS 自带 bash 3.2 + UTF-8 locale 下被误解析为变量 `target` 加中文逗号字节而 `unbound variable`；改为 `${target}` 后通过（坏/好 locale 对照确认）。
- **S-713（`scripts/kb_ver.sh`）**：`PY` 优先 `$ROOT/venv/bin/python`，否则退回 `command -v python3`；新增 1 条回归。默认 PATH（`python3` 仍是坏的 Homebrew 3.15）下 `./scripts/kb_ver.sh --check` rc=0、11 项全 ✓ 2.0.72（`s713-kb-ver-check.log`）。
- **测试**：`pytest -v kb-next/tests/product/test_sync_all_git_channel.py test_version_script.py test_gh_push_force.py test_gh_push_gitc.py` → 14 passed（`s712-s713-pytest.log`）。
- **S-714（已修）**：本地 `.git/hooks/pre-commit` 与仓库源文件 `scripts/pre-commit` 同源，均改为优先探测项目 venv Python（`kb-next/.venv/bin/python` → `venv/bin/python` → PATH `python3` → `/usr/bin/python3`，需能真正执行 `import sys`），并重装钩子；`scripts/kb_ver.sh` 同步加可用性探测；新增 `test_pre_commit_hook.py` 回归。默认 PATH 下定向 pytest 15 passed，`kb_ver.sh --check` rc=0，普通 `kbc.sh` 提交成功（证据 `s714-hook-and-ver.log`）。

## 重启前自启就绪核对（2026-12-27 22:50，只读）

- 当时 Mac 尚未重启（boot 20:52:57，uptime 1:58）；22:50 DSH 宿主重启后四服务仍全 200。
- 登录项「知识中枢」enabled/allowed；`/Applications/知识中枢.app` 2.0.72 运行中，21:45:44 启动后 1 秒内拉起 8765–8768（全 200，`/api/about` 2.0.72 ok=true）。
- `~/Library/LaunchAgents/com.kevin.kbsync.plist`：`RunAtLoad=true`、`StartInterval=1800`。
- 待 Mac 重启后验证：登录后不手动操作，四服务是否全 200 且 2.0.72；kbsync 是否按时运行且 last exit code=0。
- 证据：`pre-reboot-autostart-readiness.log`。

## 真实重启后自启验证（2026-12-27 23:20，通过）

- 系统升级重启完成：boot 23:03:30，控制台登录 23:04；23:14:15 `loginwindow` `PersistentAppsSupport` 自动打开 `/Applications/知识中枢.app`（launchd `Successfully spawned 知识中枢[1935]`），随即拉起 8765–8768。
- 本轮只做只读命令，未手动启动任何服务：四服务全 200，`/api/about` 2.0.72 ok=true。
- `com.kevin.kbsync`：重启后首轮 `runs=1`，23:15:20–23:19:27，`失败 0 个`、`last exit code=0`；Gitee 已同步，GitHub 经 SSH over 443 推送并同步成功；本地/Gitee/GitHub main 均 `c57078f40`。
- 重启后高负载下 `secret_scan --rev HEAD` 全树约 3 分 42 秒（正常轮约 29 秒），非卡死。
- 证据：`post-reboot-autostart-verified.log`。

## S-714 补跑完整门禁（2026-12-27 23:24，通过）

- `hv kb-check-s714-final bash kb-next/scripts/check.sh`：**1660 passed**（product+native_agent）+ **182 passed**（kb_core+legacy），rc=0。
- 92 秒、峰值内存 1.06GB；compileall / ruff / check_no_flask / check_no_cloud 全通过。
- 证据：`s714-full-gate.log`；hv 原始日志在 `~/Library/Logs/heavy/20261227-232313_kb-check-s714-final.log`。

## 重启后第二轮周期同步（2026-12-27 23:50，通过）

- `StartInterval=1800` 生效：首轮 23:19:27 结束后，第二轮于 23:49:37 自动开始、23:50:10 结束（约 33 秒）。
- 日志：`github 已同步（68159d6 / 1 tag）`、`gitee 已同步（68159d6 / 1 tag）`、`本轮结束：1 个仓库，失败 0 个`；
- `launchctl print`：`state = not running`、`runs = 2`、`last exit code = 0`。
- 证据：`post-reboot-round2-periodic.log`；一次性后台校验脚本按计划在 23:52 读取后自行退出。
