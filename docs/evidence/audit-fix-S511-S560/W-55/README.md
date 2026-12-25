# W-55 / S-567：公开树 4 处真实内网地址换占位 + secret_scan 内网 IP 规则占位豁免收紧

- 时间：2026-12-26 03:31 CST；分支 `sync-055`；版本 2.0.0；基线 HEAD `9a1666cb`。
- 性质：S-567 修复（用户连续指示「继续按当前任务和既定计划往下做，不要停、不要等用户确认」；按已核清的推荐最小修法执行）。只改本条点名的 4 处地址、5 行测试占位标记、`secret_scan.sh` 的 IP 规则与新增回归；未改业务代码/配置/数据/服务/版本。

## 1. 现象

- 公开仓库当前树仍有 4 处真实 LAN 部署地址：`docs/audit/2026-12-23-bug-ledger.md` 第 33 行 1 处（B-24）、`kb-next/tests/product/test_webhook_prefix.py` 第 15/17/22 行 3 处。
- `./scripts/secret_scan.sh` 仍报阻断 0/提示 2：这 4 处被占位豁免放过。

## 2. 根因

`scripts/secret_scan.sh` 的 `run_git_grep` 把 `PLACEHOLDER_RE`（含 `test`）套在整行「路径:行号:内容」上：文档行含 `test_webhook_prefix`、测试路径含 `test`，真实地址被当成占位值；`--rev` 模式输出带 `REV:` 前缀同理。另 5 处既有通用测试占位（`test_skill_install_url_safety.py` 33/34/35/48、`test_skill_install.py` 168）也靠路径豁免放过，直接去路径豁免会误拦。

## 3. 修法

1. 4 处真实地址换 RFC 5737 文档保留地址 `192.0.2.18`：`docs/audit/2026-12-23-bug-ledger.md:33`（1 处）、`kb-next/tests/product/test_webhook_prefix.py:15,17,22`（3 处，等值往返断言语义不变）。
2. `scripts/secret_scan.sh`：`run_git_grep` 增 `scope` 参数（`line` 默认 | `content`）；三条内网 IP 规则改为 `content`：剥掉「路径:行号:」前缀（`--rev` 模式先剥 `REV:` 再剥「路径:行号:」）后**只按行内容**匹配 `PLACEHOLDER_RE`；其它规则（凭据/密码/手机号等）维持原有的整行匹配不变。
3. 5 处既有通用测试占位行在行内容加 `# test placeholder` 标记，使其在 content 模式下仍被明确豁免（这几行验证「私有网段地址被拒」，保留 RFC1918 值）。
4. 新增回归 `kb-next/tests/product/test_secret_scan_ip_exemption.py`：临时 git 仓库 + 复制真实扫描脚本，4 例——(a) 路径含 test 的真实私有地址必须拦（工作区）(b) 同 (a) 的 `--rev HEAD` 模式 (c) 行内容带占位标记仍放行 (d) 非 IP 规则仍保持整行（路径）豁免。

## 4. 验证

| 项 | 结果 | 证据 |
|---|---|---|
| 先红（修前） | 新回归 **2 failed / 2 passed**（两条「路径含 test 必须拦」失败） | [test-red.txt](test-red.txt) |
| 修后定向 | 新回归 + `test_webhook_prefix.py` + `test_skill_install_url_safety.py` + `test_skill_install.py` = **69 passed** | [test-green.txt](test-green.txt) |
| 全量 `kb-next/scripts/check.sh` | **1430 passed + 173 passed，EXIT=0**（基线 1426+173，多 4 条新回归；ruff/compileall 通过） | [full-check.txt](full-check.txt) |
| `secret_scan.sh` 工作区 / `--staged` | **阻断 0 / 提示 2**（`--staged` 阻断 0/提示 0） | 见下收尾记录 |
| 全树按 IP 规则 raw grep（不加豁免） | 9 → **5** 行，全部为已标注 `# test placeholder` 的通用测试占位；真实地址 0 | 03:31 只读执行 |
| `secret_scan.sh --rev HEAD` | 提交后复核 **阻断 0 / 提示 2** | [secret-scan-revHEAD.txt](secret-scan-revHEAD.txt) |

## 5. 边界

- 未改业务代码、配置、数据、版本、服务/端口；未推送、未打包、未动 NAS。
- 公开历史里仍保留旧地址（S-566 方案 B）未处理，仍待用户决定。
- 其它待决不变：是否发布、W-54/S-561 其它部署清洗（NAS 不可达）。
- 说明：`test_skill_install_url_safety.py` 那几行是验证「私有网段被拒」，不能换 RFC 5737 保留地址，因此是加内容占位标记而非换值。
