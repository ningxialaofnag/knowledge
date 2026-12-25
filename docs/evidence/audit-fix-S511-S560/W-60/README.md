# W-60 / S-575：secret_scan 其余 BLOCK 规则占位豁免收窄到行内容（并清理测试夹具）

- 时间：2026-12-26 05:34–05:40（Asia/Shanghai）
- 范围：`scripts/secret_scan.sh`（`block()` 默认 scope `line`→`content`）；12 个既有测试/证据夹具文件 29 行追加 `# test placeholder`；`test_secret_scan_ip_exemption.py` 改写 1 条旧用例 + 4 条新用例；登记 S-575 / S-576；文档。不改版本号、不发布、不推送、不重写历史、不改凭据/服务/NAS。

## 现象 / 根因

- W-58 / S-574 之后：正文凭据、个人微信号规则已有 value 级占位豁免；但其余 BLOCK 规则仍按「整行（含路径）」判断占位，路径里只要含 `test` 字样，该行里的真实凭据也会被整行放过。
- 复现（隔离临时仓）：路径 `kb-next/tests/product/test_password_fixture.py`、内容 `password = '<非占位值>'` —— 旧脚本 `阻断项=0` rc=0 放行；S-567 只改了内网 IP 三条规则。

## 修法

- `scripts/secret_scan.sh`：`block()` 的默认 scope 由 `line` 改为 `content`（`run_git_grep` 的 `warn()` 仍走整行，不受影响）。
- 12 个既有测试/证据夹具文件 29 行：行尾追加 `# test placeholder` 行内容标记（只加注释，不改原值）。分布：`W-02/test-red.txt` 1、`W-03/test-red.txt` 5、`test_skill_catalog_check.py` 1、`test_skill_install.py` 6、`test_skill_auto_install.py` 2、`test_step15_channels.py` 3、`sdk/tests/box/test_e2b_backend.py` 3、`sdk/tests/box/test_admission.py` 1、`sdk/tests/api/proxies/test_agent_run_api_proxy.py` 2、`sdk/tests/api/test_agent_tools_mcp_bridge.py` 4、`sdk/tests/e2e/test_box_file_transfer_live.py` 1。
- `kb-next/tests/product/test_secret_scan_ip_exemption.py`：docstring 更新；旧 `test_other_rules_keep_line_level_exemption`（断言路径含 test 时放行假密码）替换为 5 条：密码赋值不再因路径豁免（阻断）、行内容标记豁免、值内 `your_` 占位词豁免、OpenAI Key 不再因路径豁免、OpenAI Key 行内容标记豁免。新用例里的字面量用字符串拼接，避免测试自身被扫。

## 证据（先红后绿）

```
旧脚本（HEAD 6da2d72c）在隔离仓扫 test 路径下的 password 赋值：rc=0（阻断项=0，放行）
新脚本同一隔离仓：rc=1，阻断「密码赋值（明文）」kb-next/tests/product/test_password_fixture.py:1
（red-old-script.txt / red-new-script.txt）

$ cd kb-next && ./.venv/bin/python -m pytest tests/product/test_secret_scan_ip_exemption.py tests/product/test_secret_scan_prose_credential.py -q
16 passed …
（targeted-tests.txt；W-58 时该两文件共 12 passed，本次 +4）

$ ./scripts/check.sh
1448 passed, 15 warnings …       （W-59 时为 1444；本次测试净 +4）
173 passed, 7 warnings …
RC=0
（full-check.txt）

$ ./scripts/secret_scan.sh | tail -2
[secret] 阻断项=0 提示项=2
[secret] ✓ 干净
（scan-worktree.txt；--rev HEAD 提交后复跑见 scan-rev-HEAD.txt）
```

收紧后、修夹具前，工作区共有 3 组 BLOCK 规则命中、去重后 **30 行**（全部为既有测试夹具或旧测试输出，0 处真实凭据）：OpenAI 风格 Key 5 行、密码赋值 9 行、令牌赋值按规则实际命中 ≥20 行（默认输出截断到 20 行，另用不截断副本核实到第 21 行 `test_step15_channels.py:851`）。29 行追加标记、1 行随旧用例改写。修复后全树 0 阻断。

## 边界 / 残留

- **S-576（新登记，低）**：用 `kb-next/.venv` 在 `kb-next/sdk` 跑改过的 5 个 SDK 测试文件，311 passed / 4 skipped / 1 failed（`tests/box/test_e2b_backend.py::test_upload_publishes_bytes_with_private_staging`，`NotADirectoryError: Not a directory: 'tmp'`）；在**干净 HEAD worktree** 复跑同一测试同样失败 → 既有环境性失败，非本次注释改动引入；只登记、未修。见 `sdk-edited-tests.txt`、`sdk-base-HEAD-failure.txt`。
- 未改 S-571（强推参数）、未推送、未访问远端；未升版本（仍 2.0.0）、未发布、未重写历史、未换密码、未动数据/服务/NAS。
- 未把「按本机真实凭据值比对」加入扫描器（S-573 的教训仍靠人工复核 + 新正文凭据规则兜底）。
- 新规则要求测试夹具在行内容里显式写占位词（`test placeholder` / `fake` / `your_` 等）才豁免——这是有意的，避免真实凭据藏在测试文件里被路径里的 `test` 放行。
