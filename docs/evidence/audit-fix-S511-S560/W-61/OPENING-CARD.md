# 开工卡 · W-61 / S-576（e2b 上传发布测试在 macOS 的 /tmp 符号链接下误报）

- ① 当前步骤/门禁：审计批次 S-511～S-560 已闭环（W-01～W-50）；后续小修 W-56～W-60 已提交；本步处理 W-60 顺带发现并登记的 **S-576（低）**，只改一个测试文件的宿主路径映射，不改产品行为。
- ② 依据条款：`docs/ISSUES.md` S-576（待处理，低）；用户持续指示「继续按当前任务和既定计划往下做……自己能做且不越界的部分先做完，把待决点写清楚留待用户回复」；根 `AGENTS.md` §2（先红后绿、一件事一次提交、证据指到命令输出）。
- ③ 本步允许范围：`kb-next/sdk/tests/box/test_e2b_backend.py` 中 `test_upload_publishes_bytes_with_private_staging` 的测试桩（把仿真宿主的 `/tmp/langbot-file-transfer-…` 映射到 `tmp_path` 下的真实目录）；更新 `docs/ISSUES.md` S-576、`docs/HANDOFF.md`、待决页与 W-61 证据。
- ④ 明确不做：不改 `e2b_backend.py` / `file_io.py` 等产品代码（`/tmp` 在真实 E2B Linux 沙箱里是普通目录；`O_NOFOLLOW` 路径校验不能放松）；不改 S-571 强推参数；不推送、不访问远端、不发布、不升版本、不重写历史、不换密码、不动服务/NAS/数据；不修其它测试。
- ⑤ 验收：先红——现状 `test_upload_publishes_bytes_with_private_staging` **1 failed**（`NotADirectoryError: 'tmp'`），同文件其余 `132 passed`；修后该文件全绿、W-60 提到的 5 个 SDK 测试文件全绿；`kb-next/scripts/check.sh` 全量绿；`./scripts/secret_scan.sh` 与 `--rev HEAD` 阻断 0/提示 2；`git diff --check` 干净。
- ⑥ 计划外/待确认：S-571（强推参数，B 的前置）、S-566 B 历史重写（需豁免禁强推）、S-573 换密码/清旧值、S-561 其它部署清洗口径、发布 2.0.1、是否升级生产——均待用户回复，本轮不动。
