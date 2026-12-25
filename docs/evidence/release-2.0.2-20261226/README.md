# 2.0.2 发布与本机升级记录（2026-12-26 06:40–06:50）

> 用户 06:10 已明确「我们折腾就是为了升级 / 只有一个生产环境」；本轮继续按既定计划发布；本文件不含任何密钥。

## 1. 版本、正文与文档

- `./scripts/kb_ver.sh` 2.0.1 → **2.0.2**（11 个版本源 + 内置扩展/UPSTREAM 同步）。
- `CHANGELOG.md` 2.0.2 正文：W-66 / S-579（模型设置易用性：服务商预设 + 自动发现模型 + 勾选导入 + 自动默认）、W-67 / S-578（macOS 归档自升级跳过悬空符号链接）；已知问题 S-580（旧站 PRESETS 旧清单）。
- README.md / README.en.md 当前版本 → 2.0.2，check 计数 → **1458 + 173 passed**；docs/README.md、docs/安装-macOS.md（2 处）、docs/安装-飞牛NAS.md 当前版本 → 2.0.2。
- 门禁：`kb_ver.sh --check` ✓ 2.0.2；`kb_release.py --check-docs` ✓；`deploy/check_release_integrity.sh "$PWD" source` OK；`kb-next/scripts/check.sh` **1458 + 173 passed，EXIT=0**；`secret_scan` 阻断 0 / 提示 2；`git diff --check` rc=0；`uv sync --frozen --offline` 后包元数据 2.0.2。
- 发布提交 **af7914dd**；注释 tag **v2.0.2**（tag 对象 `c06b6f52e248c7fee3555df1dda4a9ca9ab143be` → 提交 `af7914ddf41bd1e7c0feffac1d9c0e0cc3d50726`）。

## 2. 两包（tag 后构建）

| 包 | 字节数 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.2_all.fpk` | 87,558,435 | `4bdeaf96adf941936429b08f43e8e482bc4ae5fda46f0d7820fcd9375ed5fc7c` |
| `dist/知识中枢-2.0.2-macOS.dmg` | 57,875,254 | `8a271c55d551fe127bc77251b33b0fa552fcb2ace2a144abed2c6d0726bccefd` |

- `deploy/build_fpk.sh` rc=0（载荷 3274 文件）；`mac/installer/build.sh` rc=0；DMG 内安装器 `strings` 核对 commit `af7914dd…` ✓（[build-fpk.txt](build-fpk.txt)、[build-dmg.txt](build-dmg.txt)）。

## 3. 推送与发行版

- Gitee：`./scripts/gitee.sh push` → `8982ad60..af7914dd HEAD -> main`（快进，无强推）；`git push gitee v2.0.2` → `[new tag] v2.0.2`。
- GitHub：`./scripts/kb_gh_push.sh`（SSH over 443）→ main `8982ad60..af7914dd`，补推 tag（v2.0.2 与 handoff tag）；远端 main = `af7914dd`，版本 2.0.2（[gh-push.txt](gh-push.txt)）。
- `python3 scripts/kb_release.py` → **GitHub=✓，Gitee=✓，下载页=✓**（[release-upload.txt](release-upload.txt)）：GitHub 发行版 v2.0.2 id=497796623、两附件 ✓、清旧 v2.0.1（497774971）；Gitee 发行版 v2.0.2 id=1516312、两附件 ✓、清旧 v2.0.1（1516282）；`docs/下载.md` 重生成；两站只保留当前版本。

## 4. 本机生产升级（2.0.1 → 2.0.2）

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.2-20261226/`（`data/` 172M + `config.py` + `.kb-release.json`，0700；保留备查）。
- **先走官方归档自升级**（`POST /api/update/check` → v2.0.2 / can_apply；`POST /api/update/apply {confirm:true}` → 操作 `20261226-064518-f335a4`）。结果**如预期在 2.0.1 旧代码上再次命中 S-578**：预检通过后 `升级失败：[Errno 2] No such file or directory: '.../知识中枢/docs/shots'`；`rollback_ok=true`、未改程序文件，生产仍 2.0.1 / e6b76a2f。**原因：执行升级的是正在运行的 2.0.1 的 `deploy/self_update.py`（不含 W-67 修复）；W-67 只保护 2.0.2 及以后发起的升级。** 这同时验证了 W-67 发布后首次「2.0.2→2.0.3」自升级才是该修复的真实生效路径（见 2.0.3 发布记录）。
- 改走官方**手动 DMG 升级**（与 2.0.1 时同路径）：
  1. `~/Library/Application Support/知识中枢` 下 `bash mac/kbctl stop`（8765/8766/8770/8771 监听归 0）；
  2. `hdiutil attach` `dist/知识中枢-2.0.2-macOS.dmg` → payload（无 data）`ditto` 到应用支持目录；
  3. 复现安装器 `writeLauncherFile`：`mac/KBShell` → `~/Applications/知识中枢.app/Contents/MacOS/知识中枢`（755）、`mac/AppIcon.icns` → `Contents/Resources/AppIcon.icns`、PlistBuddy 版本 → 2.0.2；写 `.kb-release.json` = {version 2.0.2, tag v2.0.2, commit `af7914dd…`}；
  4. `bash mac/install.sh --json` → `ready:true`（python 3.12.16 / venv / deps / model 全 ok）；
  5. `bash mac/kbctl start` → 四个服务就绪。
  - 验证：`/api/about`（8765）= **2.0.2 / af7914dd**；`/api/version` = 2.0.2 / af7914dd；`/api/health` ok；`data` 186M 保留；模型配置仍在（provider `8718a750…` deepseek、`deepseek-flash` 默认 + `deepseek-v4-pro`）。`GET .../providers/<uuid>/scan-models` 真实调用 DeepSeek：`ok=true`，返回 `deepseek-flash`（已添加，func_call/vision/reasoning，context 1048576）与 `deepseek-v4-pro`（已添加，func_call/reasoning，context 1048576）——W-66 自动发现对真实 provider 工作。生产网关 `/agent-settings?embed=1&page=settings` 与 `/static/ui-v2/settings-agent.js` 已含新 UI（`agentProvPreset`/`agentScanResult`/`agentImportScanned`）。
- 卸载 DMG 外挂点。

## 5. 发现并登记 S-581（更新检查把注释 tag 对象当 commit）

- 2.0.2 装好后触发 `POST /api/update/check`：`state=update_available`、`latest_version=2.0.2`、`version_relation=same`，`remote_commit=c06b6f52…`（**tag 对象**）与 `local_commit=af7914dd…`（**提交**）不同 → 同版本被误判为「补发更新」，会反复提示 2.0.2 可升级。
- 根因：`update_engine._ls_remote_tags_any()` 用 `git ls-remote --tags --refs`，对注释标签拿到的是 tag 对象 SHA（`v2.0.2^{}` 行被 `--refs` 过滤掉）；`_evaluate_archive()` 拿它和 `.kb-release.json` 里的提交 SHA 比较，必然不等。手动 DMG 安装写入的是真实提交（构建时 `git rev-parse v2.0.2^{commit}`），因此 2.0.1 手动升级后同样可能被提示同版本可更新。登记 **S-581（中，未修；下一项 W-68）**。证据 [post-upgrade-status.json](post-upgrade-status.json)。
- 本文件只记录；修复与 2.0.3 发布另见 W-68 与 `release-2.0.3-20261226/`。

## 6. 边界

- 只发布 2.0.2 并在本机（唯一生产）升级；未动 NAS；未改 S-566 B / S-573 / S-561 / S-580。
- 生产现为 2.0.2，`data` 186M，升级前备份保留。2.0.2 起 `self_update` 已含悬空链接修复（W-67）。
- 本文件生成时 `docs/下载.md` 已由 `kb_release.py` 重生成（2.0.2 链接），随后随本条证据提交。
