# W-58 / S-574：正文式凭据规则 + value 级占位豁免（补丁应用主仓）

- 时间：2026-12-26 05:26–05:32（Asia/Shanghai）
- 范围：把已演练补丁 `s574-prose-credential-fix.patch` 应用到主仓；不改版本号、不发布、不推送、不改历史/凭据/服务/NAS。

## 现象 / 根因

- `scripts/secret_scan.sh` 的 12 条 BLOCK 规则都不匹配正文式凭据（一行里同时有「密码/口令」与反引号 `账号/值` 短串），S-573 的 115 个泄漏快照因此被放过（原脚本 0 阻断）。
- 占位豁免按整行（含路径）匹配，同一行别处出现 `your_wechat` 会豁免真实微信号。

## 修法

- `run_git_grep` 新增 `scope=value`：占位词只看规则**实际命中的片段本身**（不看路径、不看整行别处）。
- 新增 BLOCK 规则「正文凭据（账号/值）」：`(密码|口令).*` + 反引号 `账号/值`（值 6–24 位字母数字）或反向顺序；`value` 级。
- 「个人微信号」规则改用 `value` 级；同步把 `docs/交付-同事机-20261212-0.0.46.md` 第 94 行两处微信号改成 `your_wechat`（配合 value 级后的唯一文档改动）。
- 新增 `kb-next/tests/product/test_secret_scan_prose_credential.py` 8 条回归（工作区 / `--rev` / `--staged` 阻断、占位豁免、命中片段内占位词豁免、无关键字不命中、微信号同行不再豁免、README 仍允许公开微信号）。
- 已应用补丁证据文件 `s574-prose-credential-fix.patch` 第 9 行（删除行）里的公开微信号已按新 value 级规则改回 `your_wechat`（仅此 1 行 2 处）；该文件此后仅作证据，不再保证可直接 `git apply`。

## 证据（先红后绿见演练）

```
$ cd kb-next && ./.venv/bin/python -m pytest tests/product/test_secret_scan_prose_credential.py tests/product/test_secret_scan_ip_exemption.py -q
12 passed in 4.37s
$ ./.venv/bin/python -m ruff check tests/product/test_secret_scan_prose_credential.py
All checks passed!
$ ./scripts/check.sh
1443 passed, 15 warnings in 56.21s
173 passed, 7 warnings in 2.00s
RC=0
$ cd .. && ./scripts/secret_scan.sh | tail -2
[secret] 阻断项=0 提示项=2
[secret] ✓ 干净
$ ./scripts/secret_scan.sh --rev HEAD | tail -2
[secret] 阻断项=0 提示项=2
[secret] ✓ 干净
```

新规则 ERE 对 `sync-055` 全部 **1,396 个提交**做 `git grep`（排除 min.js/map）→ **115 行 / 115 提交 / 1 路径（`docs/ISSUES.md`）**，正好等于 05:08 普查的 115 个泄漏快照，0 额外误报。

（修复前：原脚本 4 failed / 8 passed；原脚本扫临时仓真实泄漏快照 0 阻断；补丁后阻断 `docs/ISSUES.md:3105`。见 `PENDING-DECISIONS-20261226/s574-prose-credential-rehearsal-20261226.txt`。）

## 边界 / 残留

- 未升版本（仍 2.0.0）、未发布、未推送、未重写历史、未换密码、未动 NAS。
- 其余规则的整行占位豁免仍在；全局收窄实测新增 36 个阻断（全为测试夹具），需另行清理。
- 新规则只覆盖「一行里同时有 密码/口令 与反引号 账号/值」这一类正文写法；「按本机真实凭据值比对」未加入扫描脚本。
- **S-573（高）仍未关闭**：115 个历史快照里的真实密码依旧在公开历史里，且本机 `~/bin/.fnos_pass`、`~/bin/.nas4_pass`、`~/bin/nas4` 仍保留该值；是否轮换/清理仍待用户决定。补丁只防止同类写法再次漏检，不能清除已有历史。
