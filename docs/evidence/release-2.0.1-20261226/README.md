# 2.0.1 发布与本机生产升级记录（2026-12-26 06:10–06:40）

> 用户 06:10 明确指示：「我们不升级我们折腾啥？」「我们不就一个环境吗？不就是生产这个环境吗？」——作废原「是否发布 2.0.1」「是否升级生产 2.0.0」待决；本机即唯一生产环境，发布与升级一并执行。本文件不含任何密钥。

## 1. 版本与文档

- `kb_ver.sh` 2.0.0 → 2.0.1：`config.py`、`kb-next/pyproject.toml`、`kb-next/uv.lock`、`kb-next/src/kb_core/__init__.py`、`kb-next/src/langbot/__init__.py`、`kb-next/src/langbot/pkg/product/version.py`、`kb-next/builtin/extensions.json`（5 个内置扩展）、`kb-next/docs/UPSTREAM.md`、`CHANGELOG.md`。
- `CHANGELOG.md` 2.0.1 正文按 W-01～W-65 写入（草稿 `docs/evidence/audit-fix-S511-S560/PENDING-DECISIONS-20261226/RELEASE-NOTES-DRAFT.md` 补 W-63/W-64/W-65 与最新门禁数字）。
- README.md / README.en.md 当前版本与项目状态 → 2.0.1 / 2026-12-26 / `1451 + 173 passed`；docs/README.md、docs/安装-macOS.md（2 处）、docs/安装-飞牛NAS.md 当前版本 → 2.0.1。
- 发布提交 **e6b76a2f**（14 文件：版本源 11 + CHANGELOG + 5 份 README/安装文档）；之后 `docs/下载.md` 由 `kb_release.py` 重新生成（最新 v2.0.1 两包链接）。
- 门禁：`kb_ver.sh --check` ✓ 2.0.1；`kb_release.py --check-docs` ✓（当前 2.0.1）；`kb-next/scripts/check.sh` **1451 + 173 passed，rc=0**；`deploy/check_release_integrity.sh "$PWD" source` OK；`secret_scan` 阻断 0 / 提示 2；`git diff --check` OK；`cd kb-next && uv sync --frozen --offline` 后包元数据 2.0.1。

## 2. 两包（由 v2.0.1 标签提交 e6b76a2f 构建；首次在标签前构建，建标签后已重建）

| 包 | 字节数 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.1_all.fpk` | 87,552,263 | `3069f1954fd14c80c884767faa57f2e16ed9f5c416e0d695d789e0bc1664af22` |
| `dist/知识中枢-2.0.1-macOS.dmg` | 58,092,764 | `bf3ab16068a370c3c3711b913468c496706f9b2d2d153999fcd1d0982d6eeeac` |

- `deploy/build_fpk.sh` rc=0（载荷文件数 3274）；`mac/installer/build.sh` rc=0（安装器 2.0.1，内嵌 `KBBuild.commit = e6b76a2f70ff2d59e1b73e016f4626a3f2957952`，`strings` 核对）。

## 3. 推送与发布

- 注释 tag `v2.0.1`（tag 对象 `cae9b188c4549db12433dc26b158fb4cf38d0674` → 提交 `e6b76a2f…`）。
- Gitee：`./scripts/gitee.sh push` → `8336186f..e6b76a2f HEAD -> main`（快进，无强推）；`git push gitee v2.0.1` → `[new tag] v2.0.1`。
- GitHub：`./scripts/kb_gh_push.sh`（SSH over 443）→ `8336186f..e6b76a2f sync-055 -> main`；补推 tag（含 v2.0.1 与两个 handoff tag）；远端 main = e6b76a2f，版本 2.0.1。
- `python3 scripts/kb_release.py`：
  - Gitee：v2.0.1 两个附件均 ✓；清理旧 v2.0.0 发行版（id=1510911）。
  - GitHub：第一次 DMG 上传 `HTTP 000` 失败（FPK 已 ✓），旧版保留；`--site github` 重试后 DMG ✓（FPK 同名同大小跳过），清理旧 v2.0.0 发行版（id=496885374）→ ✓。
  - 下载页 `docs/下载.md` 已重生成并校验一致（最新 2.0.1）。

## 4. 本机生产升级（关键：先失败一次，再走官方手动 DMG 路径）

- 用户配置期间已关闭 App；服务端口 8765–8768 曾为 0。先备份生产数据：`~/Library/Application Support/知识中枢-backup-pre-2.0.1-20261226/`（`data/` 159M + `config.py`，目录 0700；保留备查，未删除）。
- 用生产自带的 `mac/kbctl start` 启动 2.0.0 服务（8765 / 8766 / 8770 / 8771）；`/api/about` = 2.0.0 / ea211e2b。
- 官方「系统更新」路径：`POST /api/update/check`（X-Requested-With: kb-update）→ check 到 `v2.0.1`（mode=archive，can_apply=true）；`POST /api/update/apply {confirm:true}` → 操作 `20261226-061821-8b722a`。
  - 下载 v2.0.1 归档 85.1 MB → 解压预检通过（pycheck 299 文件 OK、import app OK）。
  - **06:18:48 升级失败**：`[Errno 2] No such file or directory: '/Users/kevin/Library/Application Support/知识中枢/docs/shots'`；`rollback_ok=true`、`rollback_message=未改动程序文件`；生产仍 2.0.0 / ea211e2b，正常。
  - 根因（已登记 **S-578**）：`deploy/self_update.py::_program_files()` 用 `os.walk` 扫描，程序树里的悬空符号链接（`docs/shots -> ../shots`，payload 不含 `shots/`）被归类为文件 → `_backup_program()` 的 `shutil.copy2` 抛 FileNotFoundError。`_extract_archive()` 已跳过归档里的符号链接，但备份/复制清单没有跳过悬空链接。**代码未修、2.0.1 仍带此缺陷**（下次归档自升级会再次触发；待修并另行发布）。
- 改走文档中的官方**手动 DMG 升级**路径（「只替换程序代码，data 不动」）：
  1. `support/mac/kbctl stop`；`hdiutil attach -nobrowse -readonly -mountpoint /private/tmp/kb-dmg-201 dist/知识中枢-2.0.1-macOS.dmg`；
  2. 安装器载荷 `/private/tmp/kb-dmg-201/知识中枢 安装器.app/Contents/Resources/payload`（无 data 目录，69 MB）→ `ditto payload "$HOME/Library/Application Support/知识中枢"`；
  3. 复现安装器 `writeLauncherFile`：拷贝 `mac/KBShell` → `~/Applications/知识中枢.app/Contents/MacOS/知识中枢`（755）、`mac/AppIcon.icns` → `Contents/Resources/AppIcon.icns`、PlistBuddy 把 `CFBundleShortVersionString`/`CFBundleVersion` 改成 2.0.1；写 `.kb-release.json` = {version: 2.0.1, tag: v2.0.1, commit: e6b76a2f…}；
  4. `mac/install.sh --json`（与安装器相同的精简 env）→ python / venv / deps / model 全 ok；
  5. `mac/kbctl start` → `/api/about` 与 `/api/version` 均 **2.0.1 / e6b76a2f70ff2d59e1b73e016f4626a3f2957952**；`/api/health` ok；data 仍在（159M）。
  - 卸载 DMG 的外挂点（`/private/tmp/kb-dmg-201`）已在收尾时释放。
  - 注：本次由 CLI `kbctl` 启动，agent 端口用默认 8771；用户双击 App 时 AppShell 的 `stopStale()` 会按 `logs/*.pid` 结束这些服务并在自己的端口（8765–8768）重新拉起，属正常行为。

## 5. 本机模型配置（DeepSeek，用户 06:14 提供 key 并要求试配置；key 不在本文件/任何提交中）

- 用户已在产品设置里建好 provider（uuid `8718a750-b5a8-4a45-a0a3-833d7be508ac`，name deepseek，requester `deepseek-chat-completions`，base_url `https://api.deepseek.com`，api_keys_set=true），但 **llm 模型列表为空、默认模型为空** → 写作无模型可用（`_graph_for_run` 抛「默认写作流程尚未配置模型」）。
- 用 `X-KB-Shell: 1` 头走产品设置 API（经 127.0.0.1:8765 网关）：更新 provider 的 api_keys；创建两个 LLM 模型（`name` 必须等于 API 的模型 ID）：
  - `deepseek-flash` → uuid `d6cd4df0-f2e7-4647-b845-1b89b62cbb4b`
  - `deepseek-v4-pro` → uuid `a2d11b52-a7ec-41a9-be2f-bed9ffb577ef`
- `POST /api/product/settings/models/llm/<uuid>/test`：两个都 **200 {"ok": true}**；`PUT /api/product/settings/models/default {model_uuid: deepseek-flash}` → 200；`GET …/llm`：两个模型，`is_default` 标记在 deepseek-flash；`GET /api/models`（旧站投影）：`active=deepseek`、deepseek enabled、models=`['deepseek-flash','deepseek-v4-pro']`（产品库为权威，旧 models.json 已自动重投影）。
- 独立直连复核：`GET https://api.deepseek.com/models` → 200，实际可用模型 `['deepseek-flash','deepseek-v4-pro']`；`POST /chat/completions` 两个模型均 200，max_tokens=300 时均回复「可用」（返回含 `reasoning_content`；max_tokens=16 时 content 为空是思考 token 用尽，不是配置失败）。
- 另登记 **S-579**（低/中，未改产品界面）：① 添加服务商后还要另外建模型，模型「名称」必须填 API 的模型 ID，界面没有说明/自动发现；② 旧 `model_manager.PRESETS['deepseek']` 的模型清单（deepseek-v4-flash / deepseek-chat / deepseek-reasoner）与当前 API 实际返回（deepseek-flash / deepseek-v4-pro）不一致；③ 旧站残留 mock 服务商 `127-0-0-1-18999`（已停止生效，被投影 active=deepseek 取代）。建议后续：加「检测可用模型」并允许一键带入/明确说明名称=模型 ID/更新预设。

## 6. 收尾状态

- 生产：本机 `~/Library/Application Support/知识中枢` = 2.0.1，服务在 8765/8766/8770/8771 运行；数据目录未丢（升级前后 159M）；备份目录保留可回退。
- Git：main = e6b76a2f（含发布提交）；随后仅再提交 `docs/下载.md` 与证据/台账（文档类）。tag v2.0.1 已推两站。
- 未做（仍待用户决定）：S-566 B 历史重写并豁免禁强推；S-573 旧飞牛密码轮换/清旧值；S-561 其它部署（NAS 不可达）清洗口径。未动 NAS。
- 后续工程（登记未做）：S-578 修 self_update 对悬空符号链接的备份清单（建议随下个修订版发布）；S-579 模型设置易用性。
