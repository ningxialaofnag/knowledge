# W-59 / S-572：kb_gh_push.sh 的 gitc 递归崩溃修复

- 时间：2026-12-26 05:34–05:40（Asia/Shanghai）
- 范围：只修 `scripts/kb_gh_push.sh` 的 `gitc()` 一行 + 1 条回归；不加固推参数（S-571 仍待用户）、不推送、不访问远端。

## 现象 / 根因

- `scripts/kb_gh_push.sh` 第 97 行：`gitc() { ... then gitc "$@"; ... }`——GIT_CFG 非空（`--via https` 兜底）时调用自己而不是 git，无限递归 → SIGSEGV（旧探针 rc=139 / 隔离记录 rc=-11）。

## 修法

- `gitc() { if [ "${#GIT_CFG[@]}" -gt 0 ]; then git "${GIT_CFG[@]}" "$@"; else git "$@"; fi; }`
  （保留空数组分支，避开 macOS bash 3.2 + `set -u` 的 unbound variable）。
- 新增 `kb-next/tests/product/test_gh_push_gitc.py` 1 条回归：从脚本提取 `gitc()` 定义，用 bash 函数覆盖 `git`，验证空数组与非空数组都正确调用 git 且参数完整。

## 证据（先红后绿）

```
旧 gitc（临时还原）：
$ ./.venv/bin/python -m pytest tests/product/test_gh_push_gitc.py -q
1 failed in 3.19s      (旧探针 /tmp 复现 rc=139 Segmentation fault)

修复后：
$ ./.venv/bin/python -m pytest tests/product/test_gh_push_gitc.py -q
1 passed in 1.95s
$ ./.venv/bin/python -m ruff check tests/product/test_gh_push_gitc.py
All checks passed!
$ bash -n scripts/kb_gh_push.sh
OK
$ ./scripts/check.sh
1444 passed, 15 warnings in 56.82s
173 passed, 7 warnings in 1.95s
RC=0
$ ./scripts/secret_scan.sh | tail -2
[secret] 阻断项=0 提示项=2
[secret] ✓ 干净
```

## 边界

- 未改 `--via ssh` 默认通道；未访问远端、未推送；未加 `--force`（S-571 与 S-566 B 仍待用户明确批准/豁免）。
- 未升版本、未发布、未重写历史、未换密码、未动数据/服务/NAS。
