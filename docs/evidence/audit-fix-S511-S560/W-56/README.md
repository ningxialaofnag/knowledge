# W-56 / S-568：kb_ver.sh 覆盖内置扩展与 UPSTREAM 版本记录

- 时间：2026-12-26 04:24–04:27（Asia/Shanghai）
- 开工卡：[OPENING-CARD.md](OPENING-CARD.md)
- 范围：只修版本入口的检查/升版与回归测试；不发布、不升主仓版本、不改 README/下载页/发布策略、不重写历史、不动数据/服务/NAS。

## 现象/根因

`scripts/kb_ver.sh` 的版本源只列 6 个代码版本文件 + egg-info + CHANGELOG；而 `kb-next/tests/product/test_version_records.py` 还钉住：
1. `kb-next/builtin/extensions.json` 的 5 个内置扩展 `version` 必须等于产品版本；
2. `kb-next/docs/UPSTREAM.md` 的产品版本行与「找不到时回退」文案必须等于产品版本。

04:22 发布演练里只跑 `kb_ver.sh 2.0.1` 后这两项测试失败；升版入口不能自动保持版本记录一致。

## 修法

- `scripts/kb_ver.sh --check` 增查两类记录：内置扩展版本（逐个 kind=builtin 比对）、UPSTREAM 产品版本与回退文案。
- 升版时同步 5 个内置扩展的 `version`（只改 kind=builtin，保留原 JSON 排版与外部扩展版本）、UPSTREAM 产品版本与回退文案；内置扩展缺失/JSON 非法/找不到版本时明确失败、不静默。
- 新增 `kb-next/tests/product/test_version_script.py` 3 个回归（假仓库跑真实脚本）：升版后三类测试记录同步且外部扩展不动；--check 能分别拦住内置扩展、UPSTREAM 回退文案漂移。
- 不做：不自动改 README 当前版本/项目状态（发布时人工写实，`kb_release.py --check-docs` 仍拦旧版本），不改 `kb_release.py`。

## 证据（先红后绿）

修复前（只跑 kb_ver.sh 2.0.1 的旧行为）：
```
$ ./.venv/bin/python -m pytest tests/product/test_version_script.py -q
FAILED tests/product/test_version_script.py::test_kb_ver_bump_updates_builtin_extensions_and_upstream
FAILED tests/product/test_version_script.py::test_kb_ver_check_rejects_builtin_extension_drift
FAILED tests/product/test_version_script.py::test_kb_ver_check_rejects_upstream_doc_drift
3 failed in 0.44s
RC=1
```
修复后：
```
$ bash -n scripts/kb_ver.sh        # syntax OK
$ ./.venv/bin/python -m pytest tests/product/test_version_script.py tests/product/test_version_records.py -q
7 passed in 1.59s
$ ./scripts/kb_ver.sh --check
  ✓ kb-next/builtin/extensions.json（内置扩展版本）: 2.0.0
  ✓ kb-next/docs/UPSTREAM.md（产品版本）: 2.0.0
  ✓ kb-next/docs/UPSTREAM.md（回退文案）: 2.0.0
✓ 版本一致：2.0.0
RC=0
```
隔离克隆真实升版（复制新脚本到基线 `1ef2b39e` 的临时克隆，跑 `./scripts/kb_ver.sh 2.0.1`）：
- bump rc=0，`--check` 全 ✓ 2.0.1（含内置扩展/UPSTREAM 三项）；
- `git diff -- kb-next/builtin/extensions.json` 只有 5 行 `"version": "2.0.0"` → `"2.0.1"`（未重排 JSON）；
- `tests/product/test_version_records.py` → **4 passed**（不再需要手工补这两类记录）。
- 临时克隆已删除。

主仓完整门禁（修复后）：
```
$ cd kb-next && ./scripts/check.sh
1433 passed, 15 warnings in 58.05s
173 passed, 7 warnings in 1.92s
CHECK_RC=0
```
（1430 → 1433 正是新增 3 个回归；旧测试未去掉。）

## 边界

主仓仍 2.0.0；未发布、未打包、未推送、未重写历史、未改 README/下载页、未启停服务、未访问 NAS/远端。待决仍是三项：是否发布、是否重写历史、其它部署清洗口径。
