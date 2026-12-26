# 待你拍板的三件事，外加一项低优先修复（2026-12-26 03:40 整理；04:45 补 B 的前置只读复核：强推规则冲突 + S-571/S-572）

> **2026-12-26 08:30 最新状态**：第 1 项（是否发布）已发布至 **2.0.7**（W-01～W-74 已修，含 W-51～W-54；2.0.7 = W-74/S-586，已自升级本机）；第 3 项 W-54/S-561 仅本机干跑（候选 0）并已加显式清洗入口，其它部署仍待用户口径；第 4 项 W-57 已应用；第 5 项 W-58 补丁已应用、**密码是否轮换仍待用户**。W-59/W-62 已修但**从未使用 `--force`**。**仍待用户回复的只有：S-566 B（公开历史重写；需用户明确豁免「禁止强制覆盖推送」并批准强推）/ S-573（旧历史明文密码是否轮换与清理）/ S-561（其它部署历史清洗口径）/ S-194（读图片 OCR 选 (a) 完整修并连同 S-588 一起发版 / (b) 只改降级文案 / (c) 暂不修）**；另有 S-510（cron 发布流程）、S-433（真实渠道凭据）等待用户项。详细现状见 [2.0.7 发布证据](../../release-2.0.7-20261226/README.md) 与 `docs/HANDOFF.md` 顶部。

> **现在等你回的 6 项（直接回编号即可）**
> 1. **S-194 读图 OCR**：回 **(a)** 完整修（补 PyObjC 依赖 + 可导入路径，并连同 S-588 自升级补依赖一起发版，演练已全过）／**(b)** 只把报错改成明确降级提示／**(c)** 暂不修。技术建议 (a)。
> 2. **S-566 B 重写公开历史**（清掉历史里的旧内网地址与明文密码）：批准 / 不批准；若批准，请同时明说「豁免禁止强制覆盖推送」并批准强推 Gitee+GitHub。不批准则历史保持现状（当前树已干净）。
> 3. **S-573 密码**：公开历史里泄漏的 Hnas `fnos` 登录密码是否轮换？建议换（两台 NAS 现均离线，需等可达后再改）。
> 4. **S-561 其它部署清洗**：NAS 可达后是否先干跑报数、再决定 `--apply`？备份表/审计原值保留多久？
> 5. **S-510 发布与 06:00 自动重启**：维持现状 / 版本提交推迟到确认后 / 发布窗口临时停用 06:00 重启（改 NAS cron）。
> 6. **S-433 真实渠道凭据**：是否提供 QQ/钉钉/飞书/企业微信的真实凭据并安排逐平台真实验收（勿在对话里贴密钥）。

> **2026-12-26 08:33 复核（只读）**：主线 `sync-055` 现为 **1450 提交 / 231 标签**（04:13 完整重写演练时为 1380 提交 / 175 标签；结论「绝大多数哈希改变、全部标签需重打、需强推」不变，本轮未重跑重写）；`git ls-remote gitee refs/heads/main` = `0837697b`，与本地 `gitee/main` 一致；GitHub SSH `ls-remote` 本次未通过（publickey），不影响已有发布记录。强推前置 S-571/S-572 已具备但**从未使用 `--force`**。NAS/Hnas 的 22/5666 与 ping 仍不可达（S-561 / S-573 现场核验仍做不了）。同日 08:33 已完成旧 dist/旧备份清理（约 3.6G，S-587），产品/版本未变。

> **2026-12-26 08:40 复核（只读）**：主线 `sync-055` = `939fca96`（**1452 提交 / 233 标签**）；`git ls-remote gitee refs/heads/main` = `939fca96`，与本地 HEAD 同点（镜像已同步到最新文档提交）。全部工程项已办、无未修代码项；余下只有需用户拍板的事项（见下）。
> **S-573 新事实（08:37–08:40 只读，未打印密码值）**：泄漏值去空白后 = `~/bin/.fnos_pass`（6 位）= `~/bin/.nas4_pass`，也内联在 `~/bin/nas4`，并出现在 `~/Documents/` 下 Hnas 部署说明（文件名含内网地址，此处不写） 第 5 行（「SSH 账号 `fnos`，密码 `***`（已给该账号配了 NOPASSWD sudo）」）→ **它是当前 Hnas（另一台 NAS）`fnos` 账号正在用的登录密码**，不是「旧的已转走账号」的遗留值（S-172 的 `getent passwd fnos` 为空是 KFNAS（另一台 NAS），两台不同机器）。本机与两台 NAS 同一内网网段（地址不写），但两台 NAS 的 ping、22、5666 全部不通，无法现场核验是否仍生效、也无法改密。**建议按已泄露立即更换**（Hnas 可达后改 `fnos` 密码，并同步更新 `~/bin/.fnos_pass`、`~/bin/.nas4_pass`、`~/bin/nas4`、`~/Documents/` 下 Hnas 部署说明（文件名含内网地址，此处不写） 内联值）；是否换、何时换仍待你回复。另：全盘只读扫值另 1 处命中在 scipy 自带测试数据文件（数字巧合，非凭据），其余命中即上述 4 处。
> **2026-12-26 08:41 复核（只读，补不可达原因）**：本机仍在原网段（默认网关 ARP 正常，同网段另外 4 台设备 ARP 可解析），唯独两台 NAS 的 ARP 项均为 `(incomplete)` → 不是路由/防火墙问题，是**两台 NAS 主机当前不在线**（断电或断网），需现场上电/接网后才能做 S-573 改密与 S-561 干跑。当前本地 HEAD = `67d2f34b`（1453 提交 / 234 标签），`git ls-remote gitee refs/heads/main` 与 GitHub（`kb_gh_push.sh --dry-run` SSH over 443）的 main 均为 `67d2f34b`，两镜像同点；本机生产 `/api/about` = 2.0.7（`b87b685f`）。本轮只读+改本页，未改密码/未改历史/未动 NAS。
> **2026-12-26 08:50 复核（只读演练，未改代码/依赖/venv）**：S-194 的「待决 8」做完只读演练——用 `kb-next/.venv` + 安装根 + 旧站 venv 的 PyObjC 13.1（不改任何环境），真正调用 `kb_core.tools.doc_read._read_image` 识别现有截图，**0.9s 返回 42 行**（含「知识中枢」「系统设置」等文字）；而现状是报 `No module named 'ocr_engine'`，只补根会变成 `Vision OCR 失败：No module named 'Vision'` 并把 0 字当「没认出文字」。修面已核实：kb-next 依赖加 PyObjC Vision/Quartz（仅 Darwin）并重导 `uv.lock`/`deploy/requirements-agent.txt`；`mac/kbctl:152` 与 `deploy/fpk/payload/run.sh:167` 两处 launcher 的 `PYTHONPATH` 追加安装根（重名冲突 0）；旧站没有现成 HTTP OCR 接口。证据 [s194-ocr-rehearsal-20261226.txt](s194-ocr-rehearsal-20261226.txt)。仍待你选 (a)/(b)/(c)。
> **2026-12-26 08:58 补丁演练（隔离 worktree，主仓未应用）**：把选项 (a) 做成补丁 [s194-ocr-fix.patch](s194-ocr-fix.patch)（6 文件，+123/-6）：`kb-next/pyproject.toml` 加 PyObjC Vision/Quartz（仅 Darwin），`uv lock` 新增 pyobjc-core/cocoa/coreml/quartz/vision 13.1 并重导 `deploy/requirements-agent.txt`（+19 行，darwin 标记）；`mac/kbctl:152` 与 `deploy/fpk/payload/run.sh:167` 的 PYTHONPATH 追加 `$ROOT`；`mac/install.sh` 两个依赖探针加 Vision/Quartz。隔离校验：`bash -n` OK、`uv lock --check` rc=0、`tests/test_requirements_closure.py` **95 通过 / 0 失败**、对主仓 `git apply --check` 通过；另以生产 `runtime/agent-venv` + 注入 PyObjC 13.1 只读真调 `_read_image`：42 行（冷启动 15.8s）。证据 [s194-ocr-patch-rehearsal-20261226.txt](s194-ocr-patch-rehearsal-20261226.txt)。未应用、未发版。
> **2026-12-26 09:05 补演（隔离 worktree，主仓未应用）**：S-194 选项 (a) 的环境缺口已闭合——本轮 files.pythonhosted.org 可达（轮子直下 HTTP 200 / 770376 字节），隔离 worktree 应用 `s194-ocr-fix.patch` 后 **`uv sync --frozen` rc=0**（从零建 venv，Python 3.12.13，装齐 pyobjc-core/cocoa/coreml/quartz/vision 13.1），`import Vision, Quartz` OK；按补丁 launcher 路径真调 `_read_image` → **42 行 / 0.53s**；`check.sh` **1461 + 173 passed，rc=0**。上一轮「uv 未能下载轮子」的临时网络问题已排除；主仓仍未应用/未发版。证据 [s194-ocr-uvsync-rehearsal-20261226.txt](s194-ocr-uvsync-rehearsal-20261226.txt)。
> **2026-12-26 09:18 复核＋补丁演练（新发现 S-588，隔离 worktree，主仓未应用）**：为 S-194 选项 (a) 复核「发版后现有安装能否经自升级真正修好」时发现：Mac 安装包版自升级 `deploy/self_update.py::_run_archive` 只比对并安装 `requirements-server.txt`（旧站），**不装 `requirements-agent.txt`**；生产 `runtime/agent-venv` 现缺 Vision/Quartz（实测 False/False）→ 选项 (a) 单独发布后自升级仍会 OCR 不可用（只有重跑 DMG 安装器才会补装）；FPK（Linux）路径已有 uv.lock stamp→uv sync 覆盖。已备补丁 [s588-selfupdate-agent-deps.patch](s588-selfupdate-agent-deps.patch)：archive 升级比对 requirements-agent.txt → 用 agent-venv 的 python 按镜像回退 `pip install -r deploy/requirements-agent.txt`，失败走已有回滚；3 条新回归。演练：`tests/test_archive_update.py` **13 passed**、`test_self_update.py` 3、`test_update_engine.py` 10、`uv sync --frozen` + `check.sh` **1461 + 173 passed, rc=0**。**选项 (a) 需连同本补丁一起批准才完整**；主仓未应用、未发版。证据 [s588-selfupdate-agent-deps-rehearsal-20261226.txt](s588-selfupdate-agent-deps-rehearsal-20261226.txt)。
> **2026-12-26 09:27 补齐最后一块演练（S-588 真 pip 安装；隔离副本，生产未动）**：此前 S-588 只有假 python 单测与 uv sync 演练，未验证它实际调用的 `<agent-venv>/bin/python -m pip install -r deploy/requirements-agent.txt`。本轮用生产 `runtime/agent-venv` 的 APFS 克隆副本（1.5G，单独路径）+ 打完 s194/s588 两补丁的临时 worktree 实跑：清华源 `pip install -r` **rc=0，2.62s**；副本内 5 个 pyobjc 包均为 **13.1**、`import Vision, Quartz` 成功；直接调用打完补丁的 `deploy/self_update.py::_install_agent_deps` → **True**（日志“新智能体依赖安装完成”）；按补丁 launcher 的 PYTHONPATH 真调 `_read_image(prod-settings.png)` → **42 行 / 15.40s 冷启动**。生产 agent-venv 未写（演练前 import Vision 仍失败）、未发版、未真自升级；副本与 worktree 已删。证据 [s588-pip-install-rehearsal-20261226.txt](s588-pip-install-rehearsal-20261226.txt)。



- 依据：用户「继续按当前任务和既定计划往下做……遇到需要用户决定的事，先做完自己能做且不越界的部分，把待决点写清楚留待用户回复」。04:22 在隔离克隆里把 2.0.1 升版后跑完了完整 `check.sh`，结果见 [release-dryrun-full-20261226.txt](release-dryrun-full-20261226.txt)；之后 W-56 修复了版本脚本缺口（主仓仍 2.0.0）。
- 04:28 按 W-56 提交 `0b4a2016` 重测待决 1 的镜像差距和提交数；本页这次更新只改文档，不改变代码/测试口径。**未升版本、未发布、未推送、未上传发行版、未升级生产、未访问 NAS 数据、未重写任何真实历史**。S-566 B 以两次隔离演练实测为准（04:02 公开 1289 提交：[rewrite-rehearsal-20261226.txt](rewrite-rehearsal-20261226.txt)；04:13 完整主线 1380 提交：[rewrite-rehearsal-full-20261226.txt](rewrite-rehearsal-full-20261226.txt)）。
- 04:33 补做全输入隔离演练：从主仓同步全部打包输入后，在副本里完成 2.0.1 升版 + README 三处 → `check.sh` **1433 + 173 passed** → 两包实建（FPK **87,520,462 字节 / 3269 文件**、DMG **57,155,101 字节 / 安装器版本 2.0.1**）均 rc=0；新发现 **S-569**（`kb_release.py` 写死 `~/知识中枢`，副本里跑 `--check-docs` 实际查主仓）已只登记未修。证据 [release-full-input-rehearsal-20261226.txt](release-full-input-rehearsal-20261226.txt)。

- 04:38–04:40 复核 S-569 时发现 `scripts/kb_download_page.py` 同样写死仓库路径（新登记 **S-570**，低）。在隔离克隆里演练两脚本的修复补丁（各 1 行 + 2 条回归）：未打补丁 2 failed、打补丁 2 passed，副本 `--check-docs` 改读副本；副本全量 `check.sh` **1435 + 173 passed，rc=0**，`ruff` 通过，补丁对当前主仓 `git apply --check` 通过。主仓代码未动（仍 2.0.0）。是否应用见待决 4；证据 [s569-s570-rehearsal-20261226.txt](s569-s570-rehearsal-20261226.txt)、补丁 [s569-s570-fix.patch](s569-s570-fix.patch)。

- 04:43 按刷新基线 `993a1fee` 复测并刷新本页数字：主线 1389 提交，领先本地 `gitee/main` **100 提交 / 635 文件（+48051 / -2380）**，`v2.0.0..HEAD` **102 提交**（非 docs 按路径 105 文件）；`0b4a2016` 之后 5 个提交只改 `docs/`，门禁/代码结论不变；`kb_ver --check` ✓ 2.0.0、`secret_scan --rev HEAD` 阻断 0/提示 2（均只读复跑）。未升版本、未发布、未动代码。

- 04:45 只读复核 S-566 B 的推送前置：两个公开镜像的脚本里，`scripts/gitee.sh` 明写 2026-12-13 用户规则「禁止强制覆盖推送」；`kb_gh_push.sh` 无强推参数（S-571）、HTTPS 兜底 `gitc` 自递归 SIGSEGV（S-572，隔离复现 rc=-11）。只登记、未改脚本、未访问远端。证据 [s566b-push-preconditions-20261226.txt](s566b-push-preconditions-20261226.txt)。

- 05:08 全历史敏感信息只读普查（新登记 **S-573 高** / **S-574 低**）：用本机真实凭据值逐一比对 `sync-055` 可达的 19,853 个 blob（949,458,177 字节），并按 `secret_scan.sh` 规则逐提交扫 1,392 个提交。结论：① 公开历史 `docs/ISSUES.md` 的 **115 个提交快照**（2026-12-14 22:00 `21d0470011d0` 至 2026-12-16 23:34 `cc78b0649b99`，全部在 `gitee/main` 可达历史里）明文写着飞牛登录密码（`FNOS/<6位>` / `fnos/<6位>` 形式，这里不复述）；该值与本机 `~/bin/.fnos_pass`（同 `.nas4_pass`）**完全一致**，是真实凭据；`9182ce0710c4`（12-17 09:03）才从快照中移除，HEAD 与 `gitee/main` tip 现已没有，但历史仍在；05:11 只读 ls-remote 实测 Gitee 与 GitHub 两镜像 main 均 = `8336186f`（泄漏提交在其历史里），远端历史确认包含。② 当前在用的 GitHub/Gitee 令牌、三把私钥、KFNAS kevin 密码**0 命中**（没有进过 git 对象）。③ 其余规则命中全是占位/夹具（10.x、172.16 测试地址；postgres 模板口令；sk- 示例；微信号是 README 指定的公开联系方式）。证据 [history-secret-census-20261226.txt](history-secret-census-20261226.txt)。本轮只读+登记，**未轮换密码、未改代码/历史/远端**。

- 05:40 **W-60 / S-575 已修**：`scripts/secret_scan.sh` 其余 BLOCK 规则占位豁免由整行（含路径）收窄到只看行内容（`warn` 不动）；12 个既有测试/旧证据夹具文件 29 行加 `# test placeholder` 标记、1 条旧用例改写为 5 条回归（净 +4）；先红（旧脚本放行 rc=0 → 新脚本阻断 rc=1）、全量 `check.sh` **1448 + 173 passed** rc=0、工作区 `secret_scan` 阻断 0/提示 2；新登记 **S-576（低，SDK 既有环境性失败，未修）**。仍 2.0.0、未发布/推送/重写/换密码/动 NAS；待决不变。证据 [W-60/README.md](../W-60/README.md)。
- 05:44 **W-61 / S-576 已修（测试桩）**：e2b 上传发布测试在 macOS 上因 `/tmp` 是指向 `private/tmp` 的符号链接、而 `file_io._parent_directory` 用 `O_NOFOLLOW` 逐段打开路径 → `NotADirectoryError: 'tmp'`。只改测试桩：建 `tmp_path/staging`，把 `/tmp/langbot-file-transfer-` 前缀映射到该真实目录（假 write 与假 run 命令文本），产品代码零改动。同文件 **133 passed**（原 1 failed/132 passed）；5 个 SDK 测试文件 **312 passed / 4 skipped / 0 failed**；全量 `check.sh` **1448 + 173 passed** rc=0；`secret_scan` 阻断 0/提示 2。仍 2.0.0、未发布/推送/重写/换密码/动 NAS；待决不变。证据 [W-61/README.md](../W-61/README.md)。
- 05:46 **W-62 / S-571 已修（仅补能力、未使用）**：`kb_gh_push.sh` 新增显式 `--force` 与 `push_remote()` 包装（仅 FORCE=1 时 main 与 tags 两处加 `--force`，并打印强制覆盖告警）；默认推送命令与旧脚本逐字一致，`--help`/未知参数提示同步。新增假 git 桩回归 3 条（默认无 force、force 作用于 main+tags、未知参数仍 rc=2）；先红 1 failed/2 passed → 修后 4 passed（含 W-59 的 gitc 回归）；全量 `check.sh` **1451 + 173 passed** rc=0；`secret_scan` 阻断 0/提示 2。**未运行 `--force`、未推送、未访问远端**；使用前仍需用户明确批准 B 并豁免「禁止强制覆盖推送」规则；Gitee 端强推未做。仍 2.0.0、未发布/重写/换密码/动 NAS；其余待决不变。证据 [W-62/README.md](../W-62/README.md)。
- 05:33 **S-573 只读复核**：泄漏值与 `~/bin/.nas4_pass` 相同、内联 `~/bin/nas4`，与当前 `~/bin/.nas_pass` 及 GitHub/Gitee 令牌不同；Hnas/KFNAS 22/5666 均不可达，旧账号是否仍有效无法现场核验（S-172 记 `getent passwd fnos` 无此用户）。证据 [s573-credential-reuse-check-20261226.txt](s573-credential-reuse-check-20261226.txt)。**是否换密码/清旧值仍待你回复**。
- 05:31 **S-572 已修（W-59）**：`kb_gh_push.sh` 的 `gitc()` 自递归改为调用 git，新增 1 条回归（旧函数下 1 failed / 探针 rc=139 → 修复后 1 passed）；全量 `check.sh` **1444 + 173 passed** rc=0；未加 `--force`、未推送、未访问远端。证据 [W-59/README.md](../W-59/README.md)。
- 05:29 **待决 5 第 2 项（S-574 扫描补丁）已办（W-58）**：补丁已应用到主仓，`check.sh` **1443 + 173 passed** rc=0，当前树/`--rev HEAD` 阻断 0/提示 2，新规则全历史 1,396 提交命中 **115 行 = 115 个泄漏快照、0 误报**；仍 2.0.0、未发布。**第 1 项（是否换密码）仍待你回复**。证据 [W-58/README.md](../W-58/README.md)。
- 05:24 **待决 4 已办（W-57）**：把已演练的 S-569/S-570 补丁应用到主仓；`check.sh` **1435 + 173 passed** rc=0，`ruff` ✓，`secret_scan` 阻断 0/提示 2；仍 2.0.0、未发布。证据 [W-57/README.md](../W-57/README.md)。
- 05:20 S-574 隔离演练（主仓未动）：补丁已备好——`scripts/secret_scan.sh` 新增「正文凭据（账号/值）」规则与 value 级占位豁免（只看实际命中的片段，不看路径/整行），个人微信号规则改用 value 级（同步把交付文档第 94 行两处微信号改成 `your_wechat`）+ 新回归 8 条。原脚本 4 failed / 8 passed → 补丁 12 passed；副本全量 `check.sh` **1441 + 173 passed, rc=0**；当前树 **0 阻断 / 2 提示**；新规则扫全部 1,394 个提交命中 **115 行 / 115 提交（docs/ISSUES.md）= 115 个泄漏快照、0 误报**；临时仓放真实泄漏快照：原脚本 0 阻断、补丁阻断 `docs/ISSUES.md:3105`。全局收窄其余规则的占位豁免会新增 36 个阻断（全为测试夹具），本补丁未做。证据 [s574-prose-credential-rehearsal-20261226.txt](s574-prose-credential-rehearsal-20261226.txt)、补丁 [s574-prose-credential-fix.patch](s574-prose-credential-fix.patch)。

- 05:11 把「远端现状」从本机记录升级为实测：只读 `git ls-remote`（Gitee HTTPS 与 GitHub SSH over 443）返回两个镜像 main 都 = `8336186f`；`21d0470011d0` 与 `cc78b0649b99` 都是它的祖先 → **两个公开镜像的远端历史都含这 115 个快照**（tip 树 0 命中）。未 push、未 fetch、未改远端引用。证据 [history-leak-remote-confirm-20261226.txt](history-leak-remote-confirm-20261226.txt)。

## 待决 1：是否发布

**已就绪（只读复核，全部通过）**

| 门 | 结果 |
|---|---|
| 全量回归（W-62 后） | `check.sh` **1451 + 173 passed，rc=0** |
| 隔离实例真实浏览器 | `audit.py` **100 页 / 0 失败，FAIL: 0**；`check_writing_composer.py` **PASS 10/10** |
| 版本 / 完整性 | 主仓 `kb_ver.sh --check` ✓ 2.0.0；2.0.1 副本 ✓；`check_release_integrity.sh` OK |
| 全输入构建（04:33，2.0.1 副本） | FPK **87,520,462 字节 / 3269 文件**、DMG **57,155,101 字节 / 安装器 2.0.1**，两包 rc=0；该副本 `check.sh` **1433 + 173 passed** |
| 敏感扫描 | 工作区与 `--rev HEAD` 均 **阻断 0 / 提示 2** |
| 文档链接 | `kb_release.py --check-docs` ✓；`kb_download_page.py --check` ✓（最新 2.0.0） |
| 与公开镜像差异（05:47 复测，基线 `f9b0da3f`） | 本地 `gitee/main` 引用 = `8336186f` 是祖先；落后 0、领先 **119 提交 / 687 文件（+50032 / -2407）**；`data/ sources/ logs/ shots/ venv/` 变更 **0** → 可直接快进，无需强推（未访问远端，按本地镜像引用计） |

**发布前必须知道的两点**

1. `dist/` 现有两个 2.0.0 包（`kb-agent_2.0.0_all.fpk` 87,392,412 字节、`知识中枢-2.0.0-macOS.dmg` 58,691,842 字节，2026-12-25 11:22 生成）是**从 `v2.0.0`（`ea211e2b`）构建的**，不含其后修复：按基线 `993a1fee` 计，`v2.0.0..HEAD` = **102 提交**，非 docs 按路径变更 **105 个文件**（`0b4a2016` 之后新增的 5 个提交全是文档）（`kb-next/src`、`kb-next/tests`、`scripts`、`deploy`、`mac` 等）。**若发布，两包必须按新版本重建，不能复用。**
2. 按 `AGENTS.md` §8，用户可见的改动要推一个修订号：先 `./scripts/kb_ver.sh` 升版（W-56 后已会自动同步 6 个版本源、5 个内置扩展版本、UPSTREAM 产品版本/回退文案和 CHANGELOG 空条目）并补 `CHANGELOG` 正文 → 人工更新 README 当前版本（中/英）与项目状态三处 → 复跑 `check.sh` → `./deploy/build_fpk.sh` + `./mac/installer/build.sh` 重建两包 → 提交 + `v<新版本>` tag → 推 Gitee → `./scripts/kb_gh_push.sh` → `python3 scripts/kb_release.py` 上传核对并清旧发行版 → 更新 `docs/下载.md` 并核验四个公开链接 → 推送收尾提交。

**04:11 补做打包实测**：隔离克隆里实跑 `./deploy/build_fpk.sh` 与 `./mac/installer/build.sh`，均 **rc=0**（FPK 80,667,679 字节 / 载荷 3237 文件；DMG 49,166,546 字节 / 通用二进制 x86_64+arm64 / ad-hoc 签名自检通过；约 1 分钟）。克隆缺主仓未跟踪的 27 个文件，所以包比现有 2.0.0 小（现有 FPK 87,392,412 / DMG 58,691,842）；**真发布须使用完整输入（主仓，或像 04:33 一样同步全部打包输入与模型的副本）**。证据 [release-build-dryrun-20261226.txt](release-build-dryrun-20261226.txt)。

**04:22 发布全流程演练（隔离克隆）**：只跑 `kb_ver.sh 2.0.1` 后，版本记录测试仍红 2 项（内置扩展 5 个、UPSTREAM 产品版本+回退文案）；补齐它们和 README 三处后，`check.sh` **1430 passed + 173 passed，rc=0**，`kb_ver --check` ✓ 2.0.1，`kb_release --check-docs` ✓，`deploy/check_release_integrity.sh source` OK。`--check-docs` 拦的是 **README.md 第 577 行项目状态**（`2.0.0（个人版）…`），不是第 11 行「当前版本」横幅（03:43 记录已校正）；两处和第 20 行英文横幅都要改。**S-568 已于 W-56 修复**：`kb_ver.sh` 现在会检查/升版内置扩展与 UPSTREAM 记录（新建回归 3 个，主仓全量 `check.sh` **1433+173 passed，rc=0**；隔离克隆真升 2.0.1 后版本记录测试 4 passed）；README 三处仍由发布时人工写实，`kb_release.py --check-docs` 继续负责拦旧版本号。**`--check-docs` 复核注**：该脚本的 REPO 写死为 `~/知识中枢`，在 clone 里直接跑会检查主仓；04:33 用临时 `HOME` 指向副本才真正校验了副本 2.0.1 README（已登记 S-569），因此 04:22 的该行 ✓ 结论在修正检查方式后仍成立。演练证据 [release-dryrun-full-20261226.txt](release-dryrun-full-20261226.txt)；修复证据 [W-56/README.md](../W-56/README.md)。

**04:33 全输入构建演练（修正 04:11 的输入缺口；只改副本）**：rsync 同步主仓完整工作树（含被忽略的图片/日志/手册与打包输入）并复制模型后，在隔离副本里用 `uv sync --frozen --offline` 建独立 venv；`kb_ver.sh 2.0.1` 自动同步版本，人工改 README 三处；`check.sh` 在该副本 **1433 + 173 passed，rc=0**；`deploy/check_release_integrity.sh source` OK；`deploy/build_fpk.sh` 与 `VERSION=2.0.1 mac/installer/build.sh` 均 **rc=0**。产物：FPK **87,520,462 字节 / 载荷 3269 文件**（对照 04:11 缺输入时的 3237、旧 2.0.0 包 3264）、manifest `2.0.1`；DMG **57,155,101 字节**、通用二进制 arm64+x86_64、签名自检通过、只读挂载 Info.plist 版本 `2.0.1`。与 04:11 相比包变大，证实副本缺输入会导致包偏小。新登记 **S-569**（kb_release.py 副本定位问题，未修；本轮用临时 `HOME` 验证 `--check-docs` ✓ 2.0.1）。证据 [release-full-input-rehearsal-20261226.txt](release-full-input-rehearsal-20261226.txt)。

**批准后要做的范围**：升修订号、CHANGELOG、重建两包、推两站镜像、上传发行版并清旧、下载页/文档；是否同时升级本机 / NAS 生产，请一并说明（NAS 当前不可达）。

**与待决 2 的顺序**：若发布与 B 同时批准，**先做 B 再做发布**——重写会把发布新产生的提交/标签也再改一次；先发布后重写还得重新打 tag、重算包内构建提交号。只批准发布时按上面顺序直接做。

## 待决 2：S-566 B —— 公开历史里的旧内网地址是否重写

**现状**

- 当前 HEAD 树：内网部署地址字面量 **0 处**（S-566 A + W-55 已处理当前树）。
- 公开 `gitee/main` 树：仍有 **3 个文件**含该字面量：
  - `docs/audit/2026-12-23-bug-ledger.md`（最早引入 `b3de502a`，2026-12-23 02:31）
  - `kb-next/tests/product/test_webhook_prefix.py`（最早引入 `b3de502a`）
  - `docs/evidence/docs-embed-all-tabs-1.6.6/measure-gateway.txt`（最早引入 `fc44f8f3`，2026-12-23 12:56）
- 内容性质：内网部署地址，**不是密码/令牌**；敏感扫描当前树已阻断 0。

**方案 B（重写历史）的真实影响面（04:02 公开演练 + 04:13 完整主线演练实测）**

- 公开 `gitee/main` 共 **1289 提交**（tip `8336186f`）。旧地址不只在 tip 的 3 个文件：它在全历史 **89 个不同路径**出现过，从历史最早的提交 `d426d762` 就存在（**03:40 写的“`b3de502a` 起 246 提交 / 28 标签”是低估，作废**）。
- 在隔离仓库里做**公开范围全量清洗**（所有提交的所有路径）：提交数 1289 不变，但 **1225 个提交（95%）哈希改变**；当时本机 174 个标签全部要重打（其中公开 main 可达 143 个；**04:13 完整演练时已是 175，以下节为准**）；tip 树只有 3 个文件 8 行变占位（与 W-55 一致）；重写后全历史搜旧地址 = 0；耗时约 **579 秒**（不含备份/强推/文档更新）。**注意：这是公开范围口径，最终执行按 04:13 完整主线口径（1380 提交 / 1316 改 / 175 标签）。**
- 只改 tip 那 3 个文件不行：演练显示会留下 **55 个提交**仍能搜到旧地址（虽然 tip 树干净）。
- 需**强推 Gitee + GitHub（含 tags）**；旧哈希全部失效，已有克隆要重新克隆；文档/证据里按旧哈希写的链接要同步更新。
- **⚠ 04:45 只读复核发现：强推直接撞 2026-12-13 用户明确的「禁止强制覆盖推送」规则**（`scripts/gitee.sh` 第 15-16、72-75 行；`docs/开源-Gitee仓库.md` 第 72/98 行，均写「不许 --force」）；且 `scripts/kb_gh_push.sh` 没有强推参数（新登记 **S-571**，中；仍待批），其 HTTPS 兜底 `gitc` 的自递归崩溃（**S-572**，低）已于 **W-59** 修复（未推送、未加 `--force`）。**要做 B，需在回复中同时明确豁免这条规则**并批准先修 S-571（否则 B 只能停在准备阶段）；证据 [s566b-push-preconditions-20261226.txt](s566b-push-preconditions-20261226.txt)。
- **05:08 补：历史里不只有内网地址，还有一条真实凭据**——`docs/ISSUES.md` 的 115 个提交快照明文写着飞牛登录密码（新登记 **S-573 高**）。重写会一并清掉；但**密码现在就该换**，不要等 B（见待决 5）。
- 另一条是保持现状（当前树已干净，历史仍可搜到旧地址）。内容是内网部署地址、不是密码；是否值得做取决于你的判断。

**04:13 补漏（完整主线 1380 提交 + 175 标签；上一轮只算公开 1289 提交）**

- 本机主线 `sync-055` 已有 **1380 提交**（公开 tip `8336186f` 之后多 **91** 个），本机 **175 个标签**。只重写远端，主线下一次推送会把旧历史带回；**主仓与两镜像必须一起处理**。
- 完整重写实测：1380 提交不变，**1316 个提交哈希改变**（公开部分 1225 + 领先的 91 个全部改变），**175/175 标签重打**，耗时 **444 秒**；重写后全历史搜旧地址 = 0，tip 树与旧 tip **空 diff**（W-55 已改好当前树）。
- **新增成本**：文档里的旧哈希引用会失效——主线 tip 已跟踪文件里 **1621 处 / 380 个文件**（1617 处旧提交 + 4 处旧 tag 对象；`docs/HANDOFF.md` 476、`docs/ISSUES.md` 104、`FINAL-GATE-SUMMARY.md` 57…）。可在重写后的 tip 加一趟普通提交按 old→new 映射批量替换（演练验证 old→new 可逐位对齐 1380/1380），已进入历史的旧文档仍留旧哈希。

**若批准 B，建议顺序**：主仓完整镜像备份（含全部分支/175 tags）→ 在**本机主线**按全历史所有路径替换旧地址（`--tag-name-filter cat`，仅 `sync-055` + tags；annotated tag 也重打）→ 验证（提交数 1380 不变、1316 提交/175 标签改变、全历史旧地址检索 0、tip 树与旧 tip 一致）→ 重写后的 tip 做一趟普通提交更新约 1621 处旧哈希 → 复跑扫描与门禁 → **强推** Gitee + GitHub（分支与 tags；需用户明确豁免 2026-12-13「禁止强制覆盖推送」规则，并先补强推支持 S-571/S-572）→ 已有克隆重取。未批准不做。

## 待决 3：W-54 / S-561 —— 其它部署的历史数据清洗口径

- 本机已安装 2.0.0 数据只读干跑：候选 **0**（install/version/audit 各 0 行，无 `skill_transforms` 目录），DB 哈希前后一致，无对象可清（W-54 证据）。
- 本轮只读连通性（03:39）：NAS 主机（KFNAS）ping 失败、22 端口超时 → NAS 仍未连上，候选数未知，未读任何 NAS 数据。
- 清洗入口已就绪：`scripts/cleanup_skill_source_urls.py` 默认干跑，`--apply` 才写（同库备份表 + 追加审计 + 可按 run_id 回滚）。
- 需要你定：① 是否等 NAS 可达后对其它部署执行（先干跑报数再 `--apply`）；② 备份表与审计原值保留多久；③ 其它部署（同事机 `Hnas` 等）是否同样处理。

## 待决 4：S-569 / S-570（发布脚本仓库根硬编码，低）——**已办（W-57，2026-12-26 已应用主仓，无需答复）**

- 已解决：`scripts/kb_release.py`、`scripts/kb_download_page.py` 两脚本 `REPO` 已改为跟随脚本位置；新增 `kb-next/tests/product/test_release_repo.py` 2 条回归；主仓 `check.sh` 1435+173 passed rc=0、`secret_scan` 阻断 0/提示 2。原补丁 [s569-s570-fix.patch](s569-s570-fix.patch)、演练记录 [s569-s570-rehearsal-20261226.txt](s569-s570-rehearsal-20261226.txt)。详见 [W-57/README.md](../W-57/README.md)。

## 待决 5：飞牛登录密码已在公开历史暴露（S-573 高）＋ 是否补扫描规则（S-574 低）——**第 2 项已办（W-58 已应用主仓）；第 1 项（密码）仍待答复**

- 事实：公开 `gitee/main` 可达的 `docs/ISSUES.md` 里有 115 个提交快照（2026-12-14 22:00 至 2026-12-16 23:34）明文写着飞牛登录验证用的 6 位密码；该值现在仍写在 `~/bin/.fnos_pass`、`~/bin/.nas4_pass`，`~/bin/nas4` 脚本里也内联了同值。`9182ce0710c4`（12-17）已把证据行改成不再复述密码；当前树没有该值，但历史里仍在（`docs/ISSUES.md` 一个路径、115 个提交）。`secret_scan.sh` 没拦住（正文写法不含 `password=` 赋值语法；另登记 S-574）。
- **要你定（不需要等发布/重写）**：
  1. 是否把这串密码当作已泄露并更换？本机记录说旧的 `fnos` 账号已转走（S-172），若确认失效，也可以只把这串仍留在本机的旧值清掉；若它还在别处有效或复用，必须换。
  2. ~~是否批准把已备好的 S-574 补丁应用到主仓~~ → **已办（W-58，2026-12-26）**：补丁已应用到主仓（「正文凭据（账号/值）」规则、value 级占位豁免、交付文档第 94 行改 `your_wechat`、8 条新回归）；`check.sh` 1443+173 passed rc=0；当前树 0 阻断/2 提示；新规则全历史 1,396 提交命中 115 行（= 115 个泄漏快照，0 误报）。其余规则的整行占位豁免暂维持（全局收窄实测新增 36 个阻断，全为测试夹具，需另行清理）。详见 [W-58/README.md](../W-58/README.md)。
- 注意：换密码与「是否做 B」是两件事——B 能把历史里的这 115 个快照清掉，但已公开数日的凭据应视为已泄露；换完再重写才是完整处置。

## 待决 6：S-510 —— 发布流程与 06:00 自动重启的闸门（流程，需你确认处理方式）

- 事实：2026-12-26 04:59 提交 2.0.0 后，生产（NAS 上的 `/etc/cron.d/trim-kb`）每日 06:00 的 `restart_app.sh daily-cron` 自动重启了 `kb-next`，在用户 07:31 确认前生产已加载新版本（用户 07:31 确认后旧站也已重启对齐，功能/数据无损）。
- 根因：生产直接运行工作树，每日 06:00 重启会加载最新已提交代码；需要人工闸门的版本发布把版本提交放在批准之后，或确认前暂停 06:00 重启。
- 本轮未改 cron/发布代码（只在 ISSUES 登记）。**要你定**：(a) 维持现状（照旧 06:00 自动重启）；(b) 每次发版若需人工确认，把版本提交推迟到确认后；(c) 在发布窗口临时停用 06:00 重启（需改 NAS 上的 `/etc/cron.d/trim-kb`，且目前两台 NAS 均不可达）。

## 待决 7：S-433 —— QQ/钉钉/飞书/企业微信真实渠道凭据

- 事实：1.1.0 已上线，适配器可导入、配置可保存/启停；但真实平台账号与凭据未提供（属外部前置条件：平台侧应用、权限、IP 白名单），没有做过真实入站与回复验收；验收前不能写「已可用」。
- **要你定**：是否提供四个平台的真实凭据（请勿在对话里贴密钥；按本机既有凭据存放方式放到指定位置即可）以及何时安排逐平台真实入站/回复验收。未提供前保持现状，不宣称可用。

## 附：当前状态（2026-12-26 08:40 更新）

- 产品：**2.0.7 / b87b685f** 已发布并已自升级本机（`docs/HANDOFF.md` 顶部）。W-01～W-74 全部已修并随 2.0.7 发布；S-569/S-570（W-57）、S-573 扫描规则（W-58）、S-572（W-59）、S-575（W-60）、S-576（W-61）、S-571（W-62）、S-483（W-64）、S-449（W-65）、S-586（W-74）等均已办。
- 主线 `sync-055` = `939fca96`（1452 提交 / 233 标签）；Gitee 远端 `refs/heads/main` 实测 = `939fca96`（08:35 只读 ls-remote），本地与公开镜像同点；当日旧 dist 包与旧备份清理（约 3.85G）已做。
- 当前**没有已批准但未执行的工程项**；旧登记未修代码项只剩 S-194（见待决 8，属早期改版计划外）；余下需你拍板的事项：S-566 B（公开历史重写，见待决 2）、S-573（Hnas 登录密码已随公开历史泄露，见待决 5 与顶部新事实）、S-561（其它部署历史清洗口径，见待决 3）、S-510（发布流程/cron，见待决 6）、S-433（真实渠道凭据，见待决 7）。
- 历史留存说明（早期只读演练记录，不是当前状态）：04:22 发布全流程 / 04:33 全输入构建 / 04:40 S-569 演练 / 04:45–05:44 W-56～W-62 等结论见本目录对应 `*.txt` 与 `evidence/audit-fix-S511-S560/W-*/README.md`。

## 待决 8：S-194 —— 新版智能体读图片 OCR 仍不可用（旧登记、计划外、未修）

- 现状（2026-12-26 08:43 只读核验，未改代码）：`kb-next/src/kb_core/tools/doc_read.py:346` `_read_image()` 里 `import ocr_engine`；`ocr_engine.py` / `ocr_mac.py` 只在仓库（安装）根，而 kb-next 进程的 `PYTHONPATH` 只有 `kb-next/src:kb-next/sdk/src`（生产进程 81364 实测），`sys.path` 不含安装根 → 读图片时 `ModuleNotFoundError: No module named 'ocr_engine'`，被包成「图片识别失败（OCR 不可用）：…」提示（不崩溃，但读图不可用）。
- 复核（08:44 加测）：把仓库根补进 `PYTHONPATH` 后 `import ocr_engine` 成功；但真调 `ocr_image()` 在 `kb-next/.venv` 报 `Vision OCR 失败：No module named 'Vision'`（0 字）→ **不止路径问题**：`kb-next/.venv` 与生产 `runtime/agent-venv` 都没装 `pyobjc-framework-Vision/Quartz`（旧站 `venv` 有，13.1）；`deploy/requirements-mac.txt:46` 列了 `pyobjc-framework-Vision==13.1`，但 `deploy/requirements-agent.txt`（自 `kb-next/uv.lock` 导出）与 kb-next 依赖里没有它。
- 为何未修：S-194 是早期改版登记，写明「非第 5 步范围、待后续资料/知识入口步骤迁移或明确降级文案」；不在本轮审计修复（S-511～S-560）已批准范围，按铁律只登记、不顺手修。
- **08:50 只读演练（未改代码/依赖/venv）**：用 `kb-next/.venv` + 安装根 + 旧站 venv 的 PyObjC 13.1 真正调用 `doc_read._read_image` 识别 `docs/evidence/release-2.0.5-20261226/prod-settings.png` → **0.9s、42 行**，实际识别出「知识中枢」「系统设置」「选择模型服务」等文字；同一图在现状下报 `ocr_engine` 缺失，只补根则 `ocr_engine` 吞掉 `No module named 'Vision'` 返回 0 字，界面显示「没认出文字」。修面：① `kb-next/pyproject.toml` 加 PyObjC Vision/Quartz（仅 Darwin）并重导 `kb-next/uv.lock`、`deploy/requirements-agent.txt`；② `mac/kbctl:152` 与 `deploy/fpk/payload/run.sh:167` 两处 launcher 的 `PYTHONPATH` 追加安装根（与 kb-next/src、sdk/src 顶层模块重名 0 冲突）；③ 可选在 `mac/install.sh` 的 `have_agent_deps` 加 Vision/Quartz 探针；④ 发新版。旧站无现成 HTTP OCR 接口（app.py/api_server.py 无 ocr 路由），改走接口反而要新写接口。证据 [s194-ocr-rehearsal-20261226.txt](s194-ocr-rehearsal-20261226.txt)。
- **08:58 补丁演练（隔离 worktree，主仓未应用）**：选项 (a) 的补丁已备好 [s194-ocr-fix.patch](s194-ocr-fix.patch)（228 行），改 6 文件：`kb-next/pyproject.toml`（+2 行依赖，`pyobjc-framework-Vision>=13.0`、`pyobjc-framework-Quartz>=13.0`，均 `sys_platform == 'darwin'`）、`kb-next/uv.lock`（新增 pyobjc-core/cocoa/coreml/quartz/vision 13.1；uv 0.12.0 写回顺带 revision 5→3 与一条 marker 括号重排）、`deploy/requirements-agent.txt`（+19 行，5 个 pyobjc 包带 darwin 标记）、`mac/kbctl:152` 与 `deploy/fpk/payload/run.sh:167`（PYTHONPATH 追加 `$ROOT`）、`mac/install.sh`（have_agent_deps / missing_agent_deps 各加 Vision、Quartz）。校验：三脚本 `bash -n` OK、`uv lock --check` rc=0、`tests/test_requirements_closure.py` 95 通过/0 失败、对主仓 `git apply --check` 通过；另生产 `runtime/agent-venv` + 注入 PyObjC 13.1 只读真调 `_read_image` 42 行（冷启动 15.8s）。**未应用、未装包、未改主仓 venv、未发版**；未跑全量 check.sh／未实建包／未在真安装器点装依赖。证据 [s194-ocr-patch-rehearsal-20261226.txt](s194-ocr-patch-rehearsal-20261226.txt)。
- **08:53 选项 (b) 补丁演练（隔离 worktree，主仓未应用）**：把「只改降级文案、不改导入路径/依赖」也做成补丁 [s194-ocr-degrade.patch](s194-ocr-degrade.patch)（3 文件 +115）：`doc_read._read_image` 在 `ImportError`（缺 `ocr_engine`/`Vision`）时给出「图片里的文字现在读不出来：当前运行环境缺少图像文字识别组件（OCR）……图片本身已经存下来了；把图里的文字直接发给我……」，不再显示 `ModuleNotFoundError` 技术栈、也不误报「没认出文字」；`ocr_engine.ocr_image` 在 macOS 分支把 `ImportError` 放行（原来被 `except Exception` 吞成 0 字）；新增 4 条单测。先红 3 failed/1 passed → 后 4 passed；`py_compile`、`ruff`（kb-next 改动文件）通过；邻近 doc_read 测试合计 7 passed；对主仓 `git apply --check` OK。主仓未应用、未改任何 venv/依赖/launcher/安装器、未发版、未跑全量 check.sh。证据 [s194-ocr-degrade-rehearsal-20261226.txt](s194-ocr-degrade-rehearsal-20261226.txt)。
- **09:00 选项 (a) 补丁全量门禁 + 实建两包 + 真 OCR 复演（隔离 worktree，主仓未应用）**：在隔离 worktree 应用 `s194-ocr-fix.patch` 后 `kb-next/scripts/check.sh` → **1461 + 173 passed，rc=0**（compileall/ruff/check_no_flask/check_no_cloud 全过）；按补丁 launcher 的 `PYTHONPATH` 顺序（`src:sdk/src:安装根`）真调 `doc_read._read_image(prod-settings.png)` → **42 行**（冷 15.26s / 热 0.57s，含「知识中枢」「系统设置」等）；rsync 补齐打包输入后 `./deploy/build_fpk.sh` rc=0（FPK **87,567,062 字节 / 3269 文件 / manifest 2.0.7**）、`VERSION=2.0.7 ./mac/installer/build.sh` rc=0（DMG **55,264,202 字节 / Info.plist 2.0.7 / 通用二进制**）。**环境限制**：`uv sync --frozen` 下载 `pyobjc-core==13.1` 轮子时网络不通（files.pythonhosted.org tunnel error）；隔离 venv 用主仓 `kb-next/.venv` 克隆 + 旧站 venv 的 PyObjC 13.1（与锁同版本）+ setuptools/wheel 离线补齐并修 shebang/重建 editable，故**未证明** uv 能从 PyPI 下载这 5 个轮子。主仓未应用、未装包、未升版、未发版、生产/NAS 未动；演练产物不用于发布。证据 [s194-ocr-full-gate-rehearsal-20261226.txt](s194-ocr-full-gate-rehearsal-20261226.txt)。
- **09:05 选项 (a) 真 `uv sync --frozen` 复演（隔离 worktree，主仓未应用）**：在 `/private/tmp/kb-s194-uvsync`（基线 6a5a5b16）应用 `s194-ocr-fix.patch` 后 `uv sync --frozen` **rc=0**（2.74s，从零 venv，Python 3.12.13；pyobjc-core/cocoa/coreml/quartz/vision 13.1 五个包）；`import Vision, Quartz` OK 且 `Vision.__file__` 指向隔离 venv；按补丁 launcher 路径 `PYTHONPATH=src:sdk/src:..` 真调 `_read_image(prod-settings.png)` → **42 行 / 0.53s**；`UV_NO_SYNC=1 ./scripts/check.sh` → **1461 + 173 passed，rc=0**。本轮 files.pythonhosted.org 恢复可达（cp312 wheel HTTP 200 / 770376 字节，与锁 size 一致），上轮「未证明 uv 能下载轮子」的环境限制已排除；**仍未做**真安装器点「安装依赖」、真自升级，因 (a) 仍未批准。主仓未应用、未改 venv/版本、未发版。证据 [s194-ocr-uvsync-rehearsal-20261226.txt](s194-ocr-uvsync-rehearsal-20261226.txt)。
- **09:18 新发现 S-588 + 补丁演练（隔离 worktree，主仓未应用）**：Mac 安装包自升级 `_run_archive()` 只装 `requirements-server.txt`，不装 `requirements-agent.txt`；生产 `runtime/agent-venv` 缺 Vision/Quartz → S-194 选项 (a) 单独发版后自升级仍修不好 OCR（重跑安装器才会补装）；FPK 路径已有 stamp 覆盖。补丁 `s588-selfupdate-agent-deps.patch`（+128/-1，2 文件）：archive 升级发现 requirements-agent.txt 变了 → 用 agent-venv 的 python 按 清华→阿里→PyPI 镜像回退 `pip install -r`，失败抛错走已有回滚；新增 3 条回归（改了就装 / 没改不装 / 装失败回滚）。演练（同时带 s194 补丁）：`tests/test_archive_update.py` **13 passed**（原 10+新 3）、`tests/test_self_update.py` 3 passed、`tests/test_update_engine.py` 10 passed、`uv sync --frozen` rc=0、`check.sh` **1461 passed + 173 passed, rc=0**；只读验证 `_agent_python(生产 base)` 返回生产 `runtime/agent-venv/bin/python`。本补丁只覆盖 archive 模式（Mac DMG 安装版）；git 源码模式/FPK 未改（FPK 已自有 stamp→uv sync）。**选项 (a) 应连同本补丁一起批准**；主仓未应用、未改 venv/版本、未发版。证据 [s588-selfupdate-agent-deps-rehearsal-20261226.txt](s588-selfupdate-agent-deps-rehearsal-20261226.txt)。
- **09:35 补全 S-588：git 源码模式也装新智能体依赖（隔离 worktree，主仓未应用）**：09:18 的补丁只覆盖 archive（Mac DMG 安装版）模式；同文件 `run()` 的 git 源码模式同样只比对 `deploy/requirements-server.txt`。补丁 `s588-selfupdate-agent-deps.patch` 升级为 **v2**（3 文件 +244/-3）：git 模式在 `git show <head|got>:deploy/requirements-agent.txt` 比对 sha256，变化时在旧站依赖之后、pycheck 之前用 agent-venv 的 python 按镜像 `pip install -r`（失败触发已有回滚）；`_rollback()` 新增可选参数，回滚代码与旧站依赖后，若新智能体依赖装过则按旧版清单再装回。`tests/test_self_update.py` 新增 2 条回归（变了要装且未变不重复装 / 回滚按旧清单装回）。隔离演练（worktree `/private/tmp/kb-s588-git` = 2d94f69e + v2 补丁）：先红 **2 failed**（换回 archive-only 版）→ 后绿 `test_self_update.py` **5 passed**、`test_archive_update.py` **13 passed**、`test_update_engine.py` **10 passed**；`uv sync --frozen` rc=0；`UV_NO_SYNC=1 ./scripts/check.sh` → **1461 passed + 173 passed，rc=0**；对主仓 `git apply --check` 通过。**选项 (a) 要连同 s588 v2 补丁一起批准/应用/发版**（archive 与 git 两种自升级路径都覆盖）。证据 [s588-selfupdate-agent-deps-git-rehearsal-20261226.txt](s588-selfupdate-agent-deps-git-rehearsal-20261226.txt)。
- **09:30 选项 (a) 整包发版演练（隔离 worktree `/private/tmp/kb-rel-a` = e1202730 + s194-ocr-fix.patch + s588 v2，用后删；主仓未应用）**：`./scripts/kb_ver.sh 2.0.8` 同步全部版本源并通过 `--check`；README 中/英改当前版本（4+3 处）、CHANGELOG 填演练草案；`kb_release.py --check-docs` ✓（当前 2.0.8）；`uv lock --check --default-index https://pypi.org/simple` rc=0；版本记录测试 **4 passed** + 版本脚本测试 **3 passed**；`UV_NO_SYNC=1 ./scripts/check.sh` → **1461 + 173 passed，rc=0**；rsync 补齐打包输入后实建两包：FPK **87,566,063 字节**（3269 文件，manifest `version = 2.0.8`，SHA-256 `60d54f67…`）、DMG **55,788,701 字节**（Info.plist 2.0.8，签名自检通过，SHA-256 `bc820fd1…`）；包内抽查 requirements-agent.txt 含 pyobjc、run.sh 的 PYTHONPATH 已含 `$ROOT`、mac/install.sh 探针含 Vision/Quartz。**发版链已演练走通；产物不用于发布，已随 worktree 删除。** 证据 [s194-a-release-rehearsal-20261226.txt](s194-a-release-rehearsal-20261226.txt)。
- 要你定（任选其一，未批准前不动）：(a) 完整修：应用已备补丁 `s194-ocr-fix.patch`（补依赖 + 可达性 + 安装探针）**并连同 `s588-selfupdate-agent-deps.patch` v2**（archive + git 自升级时安装 requirements-agent.txt）并发版——涉及代码 + 依赖 + 重新发版；(b) 只把报错改成明确的降级文案，不改导入路径；(c) 暂不修（保持现状）。
