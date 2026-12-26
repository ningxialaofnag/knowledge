# 知识中枢 2.0.43 发布与本机升级证据（S-632 / S-637）

日期：2026-12-26 23:23–23:34（Asia/Shanghai）

## 现象与根因

- **S-632（低）**：`gen_kpages` 候选不过滤 0 字节文件。工作目录里的 `0000test.txt`（0 B）按路径排序在最前，`gen_kpages limit=3` 被它占掉一个名额、报「内容不足」，首次失败后 `failed` 自动计满 2 次重试，后续永远跳过。根因：`knot.py::main()` 收集候选只看扩展名/隐藏文件，没有像 `fast_compile.candidates()` 那样跳过 `os.path.getsize(p) == 0`。原始证据：`docs/evidence/compile-real-20261226/manual_task-tail.txt`。
- **S-637（低，测试）**：2.0.43 全量门禁第一轮 1 failed：`test_writing_ui_alignment.py` 仍读取 `docs/界面一览-2.0.0.md`，但 A-14 已把图册改名为 `界面一览-2.0.42.md` → `FileNotFoundError`。根因：A-14 改名时同步了文档引用，漏改这条测试里写死的旧文件名。

## 修法（2.0.43）

- `knot.py::main()` 收集候选时跳过 `os.path.getsize(p) == 0` 或取大小抛 `OSError` 的文件，与 `fast_compile.candidates()` 一致；0 字节文件不占 `limit`、不进 `failed`、不计重试。
- 新增 `kb-next/tests/product/test_knot_zero_byte_candidates.py`：直接跑真实 `knot.main()`（临时 `SRC_ROOT` / `PAGES_DIR` / `STATE` + 假 `gen_page`，不调模型），覆盖 0 字节被跳过、非空文件进入生成并写页、`state.json` 不记失败。
- `kb-next/tests/product/test_writing_ui_alignment.py` 改为在 `docs/界面一览-*.md` 中取最新一份（当前 2.0.42），不再随图册改名失效。
- 版本 2.0.43：`config.py`、`kb-next/pyproject.toml`、`kb-next/src/langbot/pkg/product/version.py`、`kb-next/src/langbot/__init__.py`、`kb-next/src/kb_core/__init__.py`、`kb-next/uv.lock`、`kb-next/src/knowledgehub.egg-info/PKG-INFO`、`kb-next/builtin/extensions.json`、`kb-next/docs/UPSTREAM.md`、`CHANGELOG.md` 全部同步；`mac/KBShell` 随版本重建并提交。

## 测试与门禁

- **先红**：旧 `knot.py` 下 S-632 新测试 **1 failed**（候选里同时出现 `0000test.txt` 与 `a-good.txt`）→ 修后 **1 passed**；`./venv/bin/python -m py_compile knot.py` OK。
- **先红**：2.0.43 全量门禁第一轮 **1 failed / 1494 passed**（`docs/evidence/release-2.0.43-20261226/full-check-before-s637.log`）→ 修 S-637 后目标测试与 S-632 测试 **3 passed**。
- **全量门禁** `kb-next/scripts/check.sh`：**1495 passed + 180 passed**（83s，峰值 0.79GB，CPU 96%，rc=0）；日志 `full-check.log`。
- 源码完整性：`bash deploy/check_release_integrity.sh . source` → 两行 OK（`integrity.txt`）；`scripts/secret_scan.sh` 阻断 0、提示 2（`secret-scan.txt`）；`git diff --check` rc=0；`pycheck`/compileall/ruff 在 check.sh 内通过。
- 备注（开发机环境）：`kb_ver.sh` / git pre-commit 的 `python3` 在本机 PATH 指向 Homebrew Python 3.15，报 `_dup3`；本轮用 `PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin` 走系统 Python 后通过，未改用户系统环境。`kb-next/.venv` 离线 `uv sync --frozen --offline` 因缓存缺 hatchling 失败，未用于门禁结论。

## 发布物

- 版本 `2.0.43`，发布提交 `2cda659169fd91f3237d2eeb656b854bab637326`，tag `v2.0.43`（annotated tag 对象 `449125425eb078b71a413af8a4a542693b588945`）。
- FPK：`kb-agent_2.0.43_all.fpk`，**87,542,198 B**，SHA-256 `b1ab454f73d3acc809a4220b2b8d25311471271c2c0f41d842c1ed019e75ddd9`。
- DMG：`知识中枢-2.0.43-macOS.dmg`，**52,702,444 B**，SHA-256 `617e3e4f029d8c4a40e73c4556126e53dc5e00e840a24638d7ce4c822825438e`；严格验签通过。
- KBShell：**410,192 B**，SHA-256 `a15f00139fd04b2f4b48999bd3efe94565c00062e9a066b7054b1d2c3cb66af8`；随 2.0.43 版本重建并入库。DMG 首次构建因仓库壳仍旧（f616d198…）被门禁拒绝（`build-dmg-failed-old-shell.log`），`bash mac/installer/build_shell.sh` 重建后构建通过（`build-shell.log`、`build-dmg.log`）。
- GitHub release **498561823**（v2.0.43）；Gitee release **1520931**（v2.0.43）；两站旧发行版 v2.0.42 已清理。`release-upload.log`。
- 远端 main 与 tag 对齐：`remote-verify.txt`（两站 main=`2cda6591…`、唯一 tag `v2.0.43`）；旧 tag `v2.0.42` 本地与两站已删（`push-and-tag-replace.log`）。
- `docs/下载.md` 已由 `scripts/kb_release.py` 更新到 2.0.43，随后并入收口提交。

## 本机升级与生产复核

- 官方自升级操作 **`20261226-233242-7157fd`**：2.0.42 → 2.0.43，`state=done`，`phase=升级完成`，`message=已升级到 2.0.43`（`apply-response.json`、`post-update-status.json`）。
- 升级后 `GET /api/about`：`version=2.0.43`、`commit=2cda659169fd91f3237d2eeb656b854bab637326`（`post-about.json`）；`POST /api/update/check` 后 `current_version=2.0.43`、`latest_version=2.0.43`、`can_apply=false`、`update_available=false`（`post-update-check-status.json`）。
- 三处壳 SHA-256 全部 `a15f00139fd04b2f4b48999bd3efe94565c00062e9a066b7054b1d2c3cb66af8`：`/Applications/知识中枢.app/Contents/MacOS/知识中枢`、`~/Library/Application Support/知识中枢/mac/KBShell`、仓库 `mac/KBShell`（`launcher-hashes-after.txt`）。
- 安装后的运行代码 `/Users/kevin/Library/Application Support/知识中枢/knot.py:192-193` 含 `S-632` 注释与 `if os.path.getsize(p) == 0: continue`；`config.py:288` `VERSION = _env('KB_VERSION', '2.0.43')`。
- `GET /api/health`：`status=ok`、`version=2.0.43`（2026-12-26 23:33:52，uptime 14.5s）。

## 清理

- 删旧 dist：`kb-agent_2.0.42_all.fpk`、`知识中枢-2.0.42-macOS.dmg`；`dist/` 只剩 2.0.43 两包 + 用户手册。
- 删 `deploy/.build`（252M）、`mac/installer/.build`（5.3M）、升级备份 `系统数据/update/backups/20261226-233242-7157fd`（164M，升级成功并验证后）。
- 删本轮 `/tmp/kb-*-2043-bill.txt` 与 `/private/tmp/` 对应副本；`cleanup.txt`。

## 未做 / 边界

- 未批量编译剩余 222 篇（未获全量指令）；本轮只做候选过滤修复与门禁，没有新增模型调用或知识页。
- 未重跑全页 UI 审计（本轮无界面改动；2.0.42 的 48 项 quick FAIL:0 仍有效，本轮不宣布新的 UI 审计通过）。
- A-01/A-03/A-06/A-07/A-09/A-12 旧入口与数据去留仍待用户决定；A-10 Windows、A-13 真实 WPS/外部渠道未验收；NAS/Hnas 未动。
- **QQ 语音去噪补丁真实端到端仍待用户再发一条 QQ 语音确认**（见 `docs/evidence/qq-voice-clean-20261226/`）；补丁后最近入站仍为 23:09:16。
