# W-02 开工卡（S-527）

1. **当前步骤/门禁**：A 批第 2 条 W-02 / S-527：旧 zip 上传安装技能（`install_skill_zip` 的 `prepared=False` 路径）。尚未过关，不改下一条。
2. **依据条款**：2026-12-25 用户要求按审计清单逐条修复且不得改乱系统；`docs/audit/2026-12-25-writing-system-audit.md` 的 S-527；`docs/修复任务清单-审计S511-S560.md` 的 W-02；`kb-next/AGENTS.md` 的范围/验收要求；`docs/evidence/audit-fix-S511-S560/W-01/README.md` 的既定规范。
3. **本步允许范围**：`kb-next/src/langbot/pkg/product/extensions.py`（`install_skill_zip` 上传路径）、`kb-next/src/langbot/pkg/product/skill_install.py`（抽取供 URL/上传共用的元数据同步 helper，不改 URL 输出字段）、`kb-next/tests/product/test_skill_install.py`（新增失败回归）；本任务证据 `docs/evidence/audit-fix-S511-S560/W-02/`。清单/台账/HANDOFF 的 W-02/S-527 状态先报主代理复核后再改。
4. **本步明确不做**：不改 `prepared=True`（URL 安装内部发布）的分析/行为；不改许可、脚本处理语义；不改 W-01 DNS 修复；不改 UI/服务/配置/端口/NAS/发布；不 `git commit/push`；不顺手修无关问题；不新增依赖或进程；不把测试数据写到生产根。
5. **验收方法/命令**：先写并运行失败回归（上传合法 zip → 改名/启停可用、meta/install/alias/version/audit 落库、source=user；上传含脚本/疑似凭据/越界条目被统一规则拒绝），记录红；实现后定向：
   `cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_skill_install.py tests/product/test_skill_auto_install.py tests/product/test_skill_route_install_chain.py tests/product/test_skill_naming.py tests/product/test_skill_management.py -q`
   以及 `ruff check` 改动文件、`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` 全量；证据存 W-02 README/输出摘要。
6. **计划外/待确认事项**：无。若发现 S-527 之外的缺陷只报主代理/登记，不在本步顺手改。
