# 开工卡 · W-56 / S-568（kb_ver.sh 版本记录缺口）

- ① 当前步骤/门禁：发布前工具修复（审计批次后续），不是发布、不是历史重写。
- ② 依据条款：根 `AGENTS.md` §8「版本号只认真实状态；`./scripts/kb_ver.sh --check` 必须 ✓」；`docs/ISSUES.md` S-568；2026-12-26 04:22 隔离发布演练实测（`docs/evidence/audit-fix-S511-S560/PENDING-DECISIONS-20261226/release-dryrun-full-20261226.txt`）。
- ③ 本步允许范围：`scripts/kb_ver.sh` 的 `--check` 与升版覆盖 `kb-next/builtin/extensions.json` 5 个内置扩展版本、`kb-next/docs/UPSTREAM.md` 产品版本与回退文案；新增 `kb-next/tests/product/test_version_script.py` 回归；更新 `docs/ISSUES.md`、`docs/HANDOFF.md`、待决页与 W-56 证据。
- ④ 明确不做：不发布、不升主仓版本（仍 2.0.0）、不打包/推送、不重写历史、不改 README/下载页、不改 `kb_release.py --check-docs` 规则、不动数据/服务/NAS。
- ⑤ 验收：新测试先红（当前脚本红 ≥2）；修复后定向测试绿、`bash -n scripts/kb_ver.sh`、`./scripts/kb_ver.sh --check` ✓ 2.0.0、`kb-next/scripts/check.sh` 全量绿、`./scripts/secret_scan.sh` 阻断 0。
- ⑥ 计划外/待确认：发布、S-566 B 历史重写、W-54/S-561 其它部署清洗仍待用户；本步只关 S-568 的脚本缺口，不据此宣称已发布或版本已升。
