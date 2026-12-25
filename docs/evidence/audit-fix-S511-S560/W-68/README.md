# W-68 / S-581：更新检查剥到注释标签的提交（修同版本误报可更新）

- 时间：2026-12-26 06:52–06:55（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `cbcbb520`；版本 2.0.2（未升版本）。
- 依据：2.0.2 发布并本机升级后实测 `POST /api/update/check` 仍报 `update_available`（latest 2.0.2、version_relation=same），登记 **S-581（中，未修）**；用户持续指示按既定计划推进。开工卡见 [OPENING-CARD.md](OPENING-CARD.md)。
- 只改 `update_engine.py::_ls_remote_tags_any()` 与 `tests/test_update_engine.py`（+1 回归）；不改 `_evaluate_archive` 判断语义、不改 self_update、不改 Gitee API 路径、不发布/不动生产。

## 1. 现象与根因（2.0.2 生产实测）

2.0.2 装好后（`.kb-release.json` commit = 真实提交 `af7914dd…`）：
`POST /api/update/check` → `state=update_available, latest_version=2.0.2, version_relation=same, remote_commit=c06b6f52…（v2.0.2 注释 tag 对象）, local_commit=af7914dd…`。
`_evaluate_archive()` 同版本规则是「local_commit 与远端 sha 不同即当作补发更新」→ 会反复提示升级同版本 2.0.2。2.0.1 手动升级后同理。

根因：`_ls_remote_tags_any()` 用 `git ls-remote --tags --refs <url> 'refs/tags/v*'`；`--refs` 过滤掉了 `refs/tags/vX.Y.Z^{}`（peeled commit）行，只剩指向 tag 对象的行。Gitee API 兜底回 `commit.sha`（真实提交），所以只在有 git 的路径上出现。

## 2. 修法（+16/−6 行，两文件）

`update_engine.py::_ls_remote_tags_any()`：

- `git ls-remote --tags <url> 'refs/tags/v*'`（**去掉 `--refs`**）；
- 同时收集 `refs/tags/vX.Y.Z`（direct）与 `refs/tags/vX.Y.Z^{}`（peeled）；
- 同一 tag 有 peeled 行就用 peeled 提交 SHA，没有（轻量标签）用直连 SHA；仍只用 `TAG_RE` 认 `vX.Y.Z`；
- 其它（API 兜底、评估逻辑、self_update、重启/回滚）未改。

## 3. 先红后绿与证据

- [red-before.txt](red-before.txt)：新增 `test_annotated_tag_reports_commit_not_tag_object`（本地 bare 仓 push 注释 tag `v0.0.83`；断言列表返回 `v0.0.83^{commit}`）→ 基线 **FAILED (failures=1)**：期望提交 `e96462d3…`，实际拿到 tag 对象 `5d0eddf1…`，rc=1。
- [green-annotated.txt](green-annotated.txt)：修后同一回归 → `Ran 1 test ... OK`，rc=0。
- [full-update-tests.txt](full-update-tests.txt)：`tests/test_update_engine.py` → **10 tests OK**（原 9 + 新增 1）；`tests/test_archive_update.py` → **7 tests OK**；`tests/test_self_update.py` → **3 tests OK**；全部 rc=0。
- `python3 -m py_compile update_engine.py tests/test_update_engine.py` OK；`git diff --check` rc=0；`secret_scan` 见提交记录（[secret-scan-worktree.txt](secret-scan-worktree.txt)、[secret-scan-revHEAD.txt](secret-scan-revHEAD.txt)）。
- 说明：S-581 是 2.0.2 发布/升级实测中**新发现**的问题；本修复在 2.0.3 发布时生效。生产当前仍 2.0.2、会显示同版本可更新（直到装上 2.0.3）；本轮未改生产。

## 4. 边界与遗留

- 未升版本（仍 2.0.2）、未打包/推送/发布、未启停生产、未改生产配置/数据、未动 NAS。
- W-68 修复随 2.0.3 发布；2.0.2 自带 W-67（self_update 跳过悬空链接），**2.0.2→2.0.3 的自升级**是 S-578 修复的真实生效验证，记录在 `docs/evidence/release-2.0.3-20261226/`。
- 未动 S-580（旧站 PRESETS）、S-566 B / S-573 / S-561 等待用户决定项。
