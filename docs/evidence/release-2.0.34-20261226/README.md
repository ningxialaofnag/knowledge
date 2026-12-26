# 知识中枢 2.0.34 发布与本机升级证据

日期：2026-12-26 20:42（Asia/Shanghai）

## 本轮交付

1. **S-627 桌面壳归档自升级（2.0.33 起）**
   - 现象：本机 2.0.32 的 Info.plist 已是新版，壳二进制仍是 2.0.21；退出旧壳后 4 个服务继续监听。
   - 根因：归档自升级只刷 Info.plist/图标，源码归档没有 `mac/KBShell`；旧版更新器不会调用新版刷新逻辑。
   - 修法：预编译通用壳 `mac/KBShell` 入库并随源码归档分发；`build.sh` 逐字节校验，壳构建不嵌 commit（避免自引用）；新增 `launcher_sync.py` 做 Mach-O 校验、旧壳备份、同目录临时文件 + fsync + chmod 755 + `os.replace` 原子替换，随后原子写 Info.plist/图标；bundle 原先有 `_CodeSignature` 时在所有改动后重新 ad-hoc 签名并校验；`self_update` 预检坏壳、替换/回滚旧壳及旧 plist；`update_engine.sync_installed_launcher()` 为旧更新器升级后的新版本启动做壳对账兜底（只处理真实 Support 安装目录，不碰开发仓库）。
   - 代码：`64c827a3`（S-627 实现）、`929f98e9`（2.0.33 版本）、`c7e89a60`（壳构建解耦 + 2.0.33 壳）。
2. **S-616 残留：程序目录 logs 泄漏（2.0.34 收尾）**
   - 现象：2.0.33 升级后程序目录仍有 `logs/api.pid` 与 `logs/update.log`，`legacy_present=true`。
   - 根因：旧 API 写相对 `logs/api.pid`；`update_engine` 升级子进程 stdout/stderr 与 `self_update._log/_tail` 仍写死 `base/logs/update.log`。
   - 修法：API PID 写到 `config.LOG_DIR`；`update_engine._knowledge_log_dir()` 读知识根指针，有根时升级日志写 `<根>/日志/update.log`，旧安装回落 `base/logs`；子进程 stdio 与 `self_update` 日志读写统一使用；`api_server.py` 改动在 `892d370b`，日志修复在 `b1bc869a`，2.0.34 版本提交 `adedd727`（tag `v2.0.34`）。
   - 本机旧程序目录 `data/`（75 文件 138,157 B，其中 74 个技能文件与根内同名文件内容一致）和 `logs/`（2 文件 9,334 B）已整体移入 `知识中枢资料/系统数据/update/backups/legacy-app-dirs-20261226-2040/`，逐文件 SHA-256 记在该目录 `manifest.json`；没有删除。当前 `/api/storage/status`：`configured=true, usable=true, writable=true, legacy_present=false, issues=[]`，程序目录 `data/logs/sources/inbox/知识库位置.txt` 均不存在。
3. **按用户要求只留最新版**
   - 删除旧 `/Applications/知识中枢.app`（2.0.1）与 `dist` 中 48 个旧安装包（约 3.27 GB），随后随 2.0.33/2.0.34 发布清理本地旧包；当前 `dist/` 只有 `kb-agent_2.0.34_all.fpk`、`知识中枢-2.0.34-macOS.dmg`（与本轮用户手册）。
   - 最新版实体移到 `/Applications/知识中枢.app`，`~/Applications/知识中枢.app` 只是指向它的软链（保证更新器仍能定位），没有第二个实体副本；应用菜单/LaunchServices 已刷新。
   - 双站旧发行版已清理：最终 GitHub 仅 `v2.0.34`（release 498396863），Gitee 仅 `v2.0.34`（release 1519942），各含 FPK 与 DMG；远端清单见 `remote-github-releases.json`、`remote-gitee-releases.json`。

## 发布物

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `dist/kb-agent_2.0.34_all.fpk` | 88,005,420 | `985812be3bcfbe71cff94d8ad7323d4be884db9dc9ebd7148d7b3576d493c9e0` |
| `dist/知识中枢-2.0.34-macOS.dmg` | 52,281,411 | `cb3868522e8548f77dce5b3b75c7eb2f8aed04f40d3ae8e449ebfcfd18affff8` |

- DMG 只读挂载复核：安装器 Info.plist = 2.0.34，payload `config.py` 默认版本 = 2.0.34，payload `mac/KBShell` SHA-256 = `b5706db01e34dd70b5440ae6059d39ad865d188c35f0c345f231f3d3ee031e00`（410,192 B，universal x86_64+arm64）；见 `prod-verification.txt`。
- 双站 main 与 tag：Gitee、GitHub 均为 `adedd72728583cc56defd53f2a8b6a56f437fef4`，`v2.0.34` peeled 到同一提交；见 `remote-refs.txt`、`push-*.log`、`release-upload.log`。

## 本机升级与生产复核

- 2026-12-26 20:31 通过本机 2.0.32 的官方更新面板 API 路径升级到 **2.0.33**，操作 `20261226-203149-7efc39` done；2.0.33 只是过渡版，已随 2.0.34 被双站旧发行版清理。该次升级使用旧 2.0.32 更新器，新的 `sync_installed_launcher` 在启动时把 app 壳从旧 `9e797917…` 对账为新版，旧壳备份在 `知识中枢资料/系统数据/update/backups/launcher-sync-20261226-203257-7bd1dc/launcher/知识中枢`（SHA-256 `9e797917de6760a4a58a3793e91cc995c6003a14f5fd2c987ab1928bd8d3ae05`）。
- 2026-12-26 20:38–20:39 再通过官方自升级从 **2.0.33 → 2.0.34**，操作 `20261226-203831-2b92fb` done（`apply-response.json`、`post-update-status.json`）。升级后 `/api/about` = **2.0.34 / `adedd72728583cc56defd53f2a8b6a56f437fef4`**，`/api/update/status` = `current_version=2.0.34 / latest=2.0.34 / state=up_to_date`。
- 升级后重启核对：app 可执行文件、`Support/mac/KBShell`、仓库 `mac/KBShell` 三者 SHA-256 均为 `b5706db01e34dd70b5440ae6059d39ad865d188c35f0c345f231f3d3ee031e00`；应用从 `/Applications/知识中枢.app` 启动。运行进程名与 pid 在 `prod-verification.txt`。
- 2.0.34 壳退出清理复测：见下方「真实退出清理」。

## 真实退出清理

- 由 2.0.34 壳（从 `/Applications/知识中枢.app` 启动，PID 40903）实测 `osascript ... quit`：壳进程 **+0.11s** 消失，8765–8768 全部监听 **+0.37s** 消失，四个服务的后台进程 **+3.16s** 全部退出；之后复查无残留、旧目录 data/logs/sources/inbox/知识库位置.txt 均不存在。
- 随后重新打开 `/Applications/知识中枢.app`：健康检查 200（+5.19s），`/api/about`=2.0.34 / `adedd72728583cc56defd53f2a8b6a56f437fef4`，新壳 PID 41139（留在运行供用户使用）。原始输出见 `exit-cleanup.txt`。
- 独立 QA 的观察窗口（20:42:48）也记录到一次正常 `NSApplication terminate:` 后 8765–8768 全部退出，与本次实测相互印证。

## 独立 QA（@qa，只读 + 隔离回归）

- 结论：**P0 无、P1 无**；24/0、11/0、40/0、22/0 与 pycheck 588 OK 全部复跑通过；应用三处壳 SHA、版本/提交、存储根、升级操作、旧壳备份、发布物哈希、双站 Releases 仅 v2.0.34 均核对通过；临时资源已清理。
- P2-1（待用户口径，不擅自删）：远端**发行版**只保留 v2.0.34，但 Git 历史标签仍各 284 个（项目既有规则 `kb_release.py` 明写“清理旧发行版，Git 标签与 CHANGELOG 保留”）。本轮按既定规则保留历史标签；若用户要求连历史 tag 也全部删除，再按新指令处理。
- P2-2（只登记，未扩范围修）：DMG payload 含 `docs/shots -> ../shots` 悬空符号链接（`shots/` 被排除），因此安装器 `codesign --verify --strict` 失败（普通 `--verify`/`--deep` 通过，安装复制不受影响，ad-hoc 签名，非本轮引入）。已登记 S-628。
- P2-3（已按用户“旧版全部删掉”清理）：`static/knowledgehub.fpk`、`static/知识中枢.fpk`、`_nas-deploy/kb-app/knowledgehub.fpk` 三个 1.0.0 旧 FPK 已删除；当前本机仅剩 `dist/` 下 2.0.34 的两个安装包（与用户手册）。

## 测试与门禁

- 独立定向：`tests/test_archive_update.py` **24/0**（位于 `tests-test_archive_update.log`）、`tests/test_update_engine.py` **11/0**（`tests-test_update_engine.log`）、`tests/test_storage_root.py` **40/0**（`tests-test_storage_root.log`）、`deploy/tests/test_release_integrity.sh` **22 passed, 0 failed**（`tests-test_release_integrity.log`）。
- 完整产品门禁：`UV_NO_SYNC=1 hv kb-full-check-2034 bash kb-next/scripts/check.sh` → **1479 passed + 180 passed**，rc=0，耗时 58s，峰值内存 0.83GB，峰值 CPU 98%（`full-check.log`）。
- 静态与完整性：`tools/pycheck.py` OK（588 个文件）；`bash deploy/check_release_integrity.sh . source/mac` OK；`git diff --check` clean；`kb_ver.sh --check` ✓ 2.0.34。
- 未做：本轮未改界面，未跑 UI audit；未做新机器从 DMG 全新安装冷启动（本机是官方自升级链）；未动 NAS/Windows/外部渠道/真实 WPS/模型成稿。

## 环境发现（新 Mac，待后续治理）

- 迁移后的用户 PATH 里 `/Users/kevin/homebrew/bin/python3` 是 Homebrew Python 3.15.0（为 macOS 27 构建），在当前 macOS 26.6 上 `Symbol not found: _dup3`，`python3` 直接失败；本轮命令统一用仓库 `venv/bin/python` 或其 PATH，未改用户系统环境。
- `kb-next/scripts/check.sh` 需要 `uv`，但 `uv` 不在当前 PATH；本轮显式用 `UV=$HOME/.hermes/tools/uv-0.13.5-darwin-arm64/uv` + `UV_NO_SYNC=1` 跑通。`kb-next/.venv` 的 editable dist-info 仍是 2.0.32（离线 sync 因 hatchling 缓存缺失失败，未联网补装；`uv run` 用既有环境通过 1479+180 测试）。这些是开发机环境项，不影响产品运行时（产品自带 runtime/venv），留待后续收口。
