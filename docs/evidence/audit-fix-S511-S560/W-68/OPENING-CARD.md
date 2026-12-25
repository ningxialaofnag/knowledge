# W-68 开工卡 / S-581：更新检查剥到注释标签的提交（修同版本误报可更新）

- 时间：2026-12-26 06:52（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `cbcbb520`；版本 2.0.2；工作区干净。
- 依据：2.0.2 发布并本机升级后实测 `POST /api/update/check` 仍报 `update_available`（latest 2.0.2、version_relation=same）：`remote_commit=c06b6f52…`（tag 对象）vs `local_commit=af7914dd…`（提交），登记 **S-581（中，未修）**；用户持续指示按既定计划推进。下一项 W-68。
- 本轮只修 `update_engine.py::_ls_remote_tags_any()` 对注释标签的解析并补回归；不改版本/不改 UI/不动生产/不发布（修复随 2.0.3 发布）。不改 `_evaluate_archive` 的同版本判断语义、不改 self_update、不改 Gitee API 路径。

## 现象与根因（2.0.2 本机实测）

- 手动 DMG 安装 2.0.2 后，`.kb-release.json` 的 commit 是真实提交 `af7914dd…`（构建时取 `v2.0.2^{commit}`）；`/api/update/check` 报：
  `state=update_available, latest_version=2.0.2, version_relation=same, remote_commit=c06b6f52…（v2.0.2 注释 tag 对象）, local_commit=af7914dd…`。
- `_evaluate_archive()` 同版本规则：`tag_v == cur_v` 时，只要 `local_commit and sha and local_commit != sha` 就判「同版本补发」为可更新；因 `sha` 取的是 tag 对象而非提交，永远不等 → 反复提示升级同版本 2.0.2。2.0.1 手动升级后同理（其 tag 也是注释的）。
- 根因：`update_engine._ls_remote_tags_any()` 执行 `git ls-remote --tags --refs <url> 'refs/tags/v*'`；`--refs` 隐藏 `refs/tags/vX.Y.Z^{}` 的 peeled 行，只留下指向 tag 对象的行（S-581 证据 `docs/evidence/release-2.0.2-20261226/post-upgrade-status.json`）。Gitee API 兜底回的是 `commit.sha`（真实提交），不受影响。

## 最小修法（待实施）

- `_ls_remote_tags_any()` 的 `git ls-remote` 去掉 `--refs`，同时收 `refs/tags/vX.Y.Z` 与 `refs/tags/vX.Y.Z^{}` 两种行：同一 tag 有 peeled 行时用 peeled 的提交 SHA，没有（轻量 tag）用直连 SHA；仍按 `TAG_RE` 只认 `vX.Y.Z`。API 兜底不变。

## 验收/回归（先红后绿）

- `tests/test_update_engine.py` 新增 `test_annotated_tag_reports_commit_not_tag_object`：本地 bare 仓 push 一个注释 tag `v0.0.83`，断言 `_ls_remote_tags_any(self.remote)` 对 v0.0.83 返回 `git rev-parse v0.0.83^{commit}`，而不是 `git rev-parse v0.0.83`（tag 对象）。
- 先红（基线 `cbcbb520`）→ 修后：`./venv/bin/python tests/test_update_engine.py`（9+1）全绿；另跑 `tests/test_archive_update.py`（7）、`tests/test_self_update.py`（3）保持全绿；`py_compile`、`git diff --check`、`secret_scan`。
- 不启停生产、不发布、不改数据；真实 2.0.2→2.0.3 自升级验证放到 2.0.3 发布阶段。
