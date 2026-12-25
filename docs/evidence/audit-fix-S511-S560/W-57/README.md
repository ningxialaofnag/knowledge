# W-57 / S-569 + S-570：发布脚本仓库根跟随脚本位置（应用主仓）

- 时间：2026-12-26 05:22–05:25（Asia/Shanghai）
- 范围：把已演练补丁 `s569-s570-fix.patch` 应用到主仓；不改版本号、不发布、不推送、不改历史/数据/服务/NAS。

## 现象 / 根因

- `scripts/kb_release.py` 与 `scripts/kb_download_page.py` 的 `REPO = os.path.expanduser("~/知识中枢")` 不随脚本位置解析；在隔离副本里校验/生成会读写主仓（`kb_release.py --check-docs` 曾误报“当前 2.0.0”）。

## 修法

- 两脚本 `REPO` 改为 `os.path.dirname(os.path.dirname(os.path.realpath(__file__)))`（scripts/ 的上一级）。
- 新增 `kb-next/tests/product/test_release_repo.py` 2 条回归：副本里 `REPO`/`PAGE`/`CFG` 指向副本，`--check-docs` 报副本 README 的旧版本号。

## 证据

```
$ cd kb-next && ./.venv/bin/python -m pytest tests/product/test_release_repo.py -q
2 passed in 0.05s
$ ./.venv/bin/python -m ruff check ../scripts/kb_release.py ../scripts/kb_download_page.py tests/product/test_release_repo.py
All checks passed!
$ ./scripts/check.sh
1435 passed, 15 warnings in 53.94s
173 passed, 7 warnings in 2.68s
RC=0
$ cd .. && ./scripts/secret_scan.sh | tail -2
[secret] 阻断项=0 提示项=2
[secret] ✓ 干净
```

（隔离演练先红后绿与补丁前全量 1433+173 见 `PENDING-DECISIONS-20261226/s569-s570-rehearsal-20261226.txt`；本次应用后全量 1435+173 = 原 1433 + 新 2 条回归。）

## 边界

- 主仓代码已改并提交；版本仍 2.0.0，未升版、未发布、未推送、未重写历史、未动生产/NAS。
- 待决 4（是否修 S-569/S-570）随本次应用关闭。
