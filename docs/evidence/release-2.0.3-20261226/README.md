# 2.0.3 发布与本机自升级记录（2026-12-26 06:53–06:56）

> 2.0.3 修复 S-581（更新检查注释标签误报）；发布后从 2.0.2 走**真正的系统更新**升级本机，用来验证 2.0.2 自带的 S-578 修复。本文件不含密钥。

## 1. 版本、正文与文档

- `kb_ver.sh` 2.0.2 → **2.0.3**（11 版本源 + 内置扩展/UPSTREAM）。
- CHANGELOG 2.0.3：W-68 / S-581（更新检查对注释标签取 peeled 提交，修同版本误报可更新）+ 已知问题 S-580。
- README.md / README.en.md / docs/README.md / docs/安装-macOS.md / docs/安装-飞牛NAS.md → 2.0.3；README 计数保持 1458+173。
- 门禁：`kb_ver.sh --check` ✓ 2.0.3；`kb_release.py --check-docs` ✓；integrity OK；`check.sh` **1458+173 passed，EXIT=0**；`secret_scan` 阻断 0/提示 2；`git diff --check` OK；`uv sync --frozen --offline` 元数据 2.0.3。
- 发布提交 **8bc8f6d4**；注释 tag **v2.0.3**（tag 对象 `0db1a097004afe0a9bd5d4df9eff69141129c2b6` → 提交 `8bc8f6d46db0f7329137e8898881e2915aca0f41`）。

## 2. 两包

| 包 | 字节数 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.3_all.fpk` | 87,561,635 | `7b17793b5f9c29101706352b3c1fa8e1ad5b115e89eb49346bc7e781a8e149f1` |
| `dist/知识中枢-2.0.3-macOS.dmg` | 57,066,454 | `4eb7aee8108425a3d743a7f6bd1516a0282a5524b9dfe6d95f892ef6b1473cda` |

- `deploy/build_fpk.sh` rc=0（载荷 3274）；`mac/installer/build.sh` rc=0（[build-fpk.txt](build-fpk.txt)、[build-dmg.txt](build-dmg.txt)）。

## 3. 推送/发行版

- Gitee：main `af7914dd..8bc8f6d4`（快进）+ tag v2.0.3。
- GitHub：`kb_gh_push.sh` main 8bc8f6d4 + tags（[gh-push.txt](gh-push.txt)）。
- `scripts/kb_release.py`：GitHub 发行版 v2.0.3 id=497802568（FPK+DMG ✓，清旧 v2.0.2 497796623）；Gitee 发行版 v2.0.3 id=1516321（两附件 ✓，清旧 v2.0.2 1516312）；`docs/下载.md` 重生成 2.0.3；`GitHub=✓，Gitee=✓，下载页=✓`（[release-upload.txt](release-upload.txt)）。

## 4. 本机自升级 2.0.2 → 2.0.3（验证 W-67；在 S-582 处被拦并回滚）

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.3-20261226/`（data 185M + config.py + marker，0700）。
- `POST /api/update/check`（2.0.2 自带旧 `update_engine`，`--refs` 未剥注释标签）：`latest 2.0.3、remote_commit=0db1a097…（v2.0.3 tag 对象）、local_commit=af7914dd…、version_relation=newer` → can_apply。
- `POST /api/update/apply {confirm:true}` → 操作 **`20261226-065353-1afcb5`**（[self-update-apply-response.json](self-update-apply-response.json)）。
- 进度：`fetching`（下载 Gitee v2.0.3 源码归档）→ **`updating`（正在切换代码：程序文件替换成功，W-67 悬空链接修复生效，没再报 docs/shots）** → `checking`（运行 pycheck）→ **`failed` → `rolling_back` → 回滚成功**。
- 失败原因（[self-update-failed-status.json](self-update-failed-status.json)）：
  `静态检查未通过，不重启：[pycheck] 未安装 pyflakes，只做了语法检查 … [pycheck] 发现 1 处 … runtime/agent-venv/lib/python3.12/site-packages/aenum/_py2.py:5: 语法错误: invalid syntax；回滚成功`。
  `rollback_ok=true`、`rollback_message=已回滚并重启旧版`；回滚后 `/api/about` = **2.0.2 / af7914dd**，服务正常。
- **根因（新登记 S-582，中，未修）**：`tools/pycheck.py` 的 `SKIP_DIRS` 只跳过 `venv/.venv/...`，没有跳过安装版的 **`runtime`** 目录；安装版运行时（`runtime/venv`、`runtime/agent-venv` 及依赖 site-packages）就在程序根下。归档预检对解压目录跑 pycheck（归档不含 runtime）→ 通过；**程序文件替换后**再对安装根跑 pycheck（含 runtime）→ 扫到第三方包里的 Python 2 兼容文件 `aenum/_py2.py` 语法错 → 误判新版本不合格 → 回滚。开发仓库的 venv 在根 `venv/`、被跳过，所以平时测试/演练没暴露。
- 说明：本次已证明 **W-67 的悬空链接修复在真实升级里生效**（进入了 `updating`、备份/替换阶段通过，不再停在 docs/shots）；但 2.0.2 的 `self_update` 在替换后调用的是**新版本的 pycheck.py**，因此修复 pycheck（W-69）并随 **2.0.4** 发布后，2.0.2→2.0.4 的同一路径就不应再被拦。W-68（2.0.3）的 peeled 提交修复在升级检查阶段不是必须，将在 2.0.4 上验证同版本误报消失/自愈。

## 5. 边界

- 生产仍是 **2.0.2 / af7914dd**（升级失败已自动回滚，程序文件与数据未损；data 185M 级）；未动 NAS；未改待决项 S-566 B / S-573 / S-561 / S-580。
- 2.0.3 已发布到两站但本机尚未装上（被 S-582 拦住）；下一项 **W-69 修 pycheck 跳过 runtime**，再发 2.0.4 并重新升级本机。
