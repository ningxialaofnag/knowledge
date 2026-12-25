# 开工卡 · W-60 / S-575（secret_scan 其余 BLOCK 规则占位豁免收窄）

- ① 当前步骤/门禁：审计批次后续小修（仓库内安全扫描工具；不涉及发布、不涉及历史重写）。
- ② 依据条款：`docs/ISSUES.md` S-574 残留（其余规则的整行占位豁免未收窄）；S-567 先例（内网 IP 规则改 content 模式）；根 `AGENTS.md` §2（一件事一次提交、证据指到命令输出）。
- ③ 本步允许范围：`scripts/secret_scan.sh` 的 `block()` 默认 scope 一行；12 个既有测试/证据夹具文件内 29 行追加 `# test placeholder` 行内容标记；`kb-next/tests/product/test_secret_scan_ip_exemption.py` 的 1 条旧用例替换为 5 条；更新 `docs/ISSUES.md`（S-575 本项、S-576 新登记的 SDK 既有失败）、`docs/HANDOFF.md`、待决页数字与 W-60 证据。
- ④ 明确不做：不改 S-571 强推参数、不推送、不访问远端、不发布、不升版本、不重写历史、不改历史泄漏内容、不换密码、不动服务/NAS；不把「按真实凭据值比对」加进扫描器；不修 S-576。
- ⑤ 验收：先红——旧脚本对 test 路径下的 password 赋值放行（rc=0），新脚本阻断（rc=1）；定向 16 passed；`kb-next/scripts/check.sh` 全量绿；`./scripts/secret_scan.sh` 与 `--rev HEAD` 阻断 0/提示 2；`git diff --check` 干净。
- ⑥ 计划外/待确认：S-576（SDK `test_e2b_backend.py::test_upload_publishes_bytes_with_private_staging` 在干净 HEAD worktree 同样失败，环境性，只登记不修）；S-571、S-566 B、S-573 换密码、发布 2.0.1、S-561 清洗口径仍待用户。
