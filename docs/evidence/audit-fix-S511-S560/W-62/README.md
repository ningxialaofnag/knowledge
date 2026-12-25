# W-62 / S-571：kb_gh_push.sh 增加显式 `--force`（默认仍不强推；未使用）

- 时间：2026-12-26 05:45–05:46（Asia/Shanghai）
- 范围：`scripts/kb_gh_push.sh`（+13/−4）；新增 `kb-next/tests/product/test_gh_push_force.py`（3 条）；文档。**没有执行任何推送、没有访问远端、没有运行带 `--force` 的命令。**

## 为什么做

W-59 之前只读复核 S-566 B（重写公开历史）时发现：若用户批准 B，重写后的 `main` 非快进、同名 tag 被改指向，`scripts/kb_gh_push.sh` 只做普通 `git push` 与 `git push --tags`，GitHub 会拒收（ISSUES S-571，中）。用户现行规则（2026-12-13）是「禁止强制覆盖推送」，所以本步只补**显式开关**，默认行为与旧脚本逐字一致。

## 改了什么

- 参数：新增 `--force` → `FORCE="1"`（默认 `FORCE="0"`）；`--help` 与未知参数提示同步。
- 推送：新增 `push_remote()` —— `FORCE=1` 时 `gitc push --force "$@"`，否则 `gitc push "$@"`（原样）。`main` 与 `--tags` 两处都改走它。
- 显式强推时打印 `[gh] ⚠ --force：将强制覆盖远端 main 与同名 tag；仅在用户明确批准历史重写时使用`。
- 未改 `--tags-only` / `--dry-run` / `--via` 语义；未动 `scripts/gitee.sh`（Gitee 端强推前仍待用户豁免规则）。

## 证据（先红后绿）

```
红：把 HEAD 版的 kb_gh_push.sh 放回脚本位，跑新测试
  tests/product/test_gh_push_force.py → 1 failed, 2 passed
  failed 用例：test_explicit_force_applies_to_branch_and_tags
  stderr: 未知参数: --force（--tags-only / --dry-run / --via https|ssh），rc=2
  （red-force-absent.txt）

绿：patched script
  pytest tests/product/test_gh_push_force.py tests/product/test_gh_push_gitc.py -q → 4 passed
  （targeted-tests.txt：默认 push = `push kbghssh main:main` / `push kbghssh --tags`；
    --force → `push --force kbghssh main:main` / `push --force kbghssh --tags`；
    --force-push（未知）仍 rc=2 且无 push）
  bash -n scripts/kb_gh_push.sh → OK；ruff check 新测试 → All checks passed
  UV_NO_SYNC=1 bash kb-next/scripts/check.sh → 1451 passed + 173 passed，rc=0（W-61 时 1448+173，本次 +3）
  ./scripts/secret_scan.sh → 阻断项=0 提示项=2，rc=0
  git diff --check → OK
  （full-check.txt / scan-worktree.txt / help.txt）
```

## 边界 / 待决

- **未运行 `--force` 推送、未运行任何推送、未访问远端**；`--force` 只在用户明确批准 S-566 B 历史重写并**同时豁免 2026-12-13「禁止强制覆盖推送」规则**后才允许使用；Gitee 端的强推仍未做（待豁免后再评估）。
- 未升版本（仍 2.0.0）、未发布、未重写历史、未换密码（S-573 高仍待用户）、未动数据/服务/NAS。
- 仍待用户：是否批准 S-566 B + 豁免禁强推规则；S-573 换密码/清旧值；S-561 其它部署清洗口径；发布 2.0.1；是否升级生产。
