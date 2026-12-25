# W-01 开工卡（S-526）

1. **当前步骤/门禁**：A 批第 1 条 W-01 / S-526，技能 URL 安装 DNS rebinding SSRF。尚未过关，不改下一条。
2. **依据条款**：2026-12-25 用户要求按审计清单逐条修复且不得改乱系统；`docs/audit/2026-12-25-writing-system-audit.md` 的 S-526；`docs/修复任务清单-审计S511-S560.md` 的 W-01；`kb-next/AGENTS.md` 的范围/验收要求。
3. **本步允许范围**：`kb-next/src/langbot/pkg/product/skill_install.py` 的 URL 校验/下载连接实现；对应回归测试 `kb-next/tests/product/test_skill_install.py`；本任务证据 `docs/evidence/audit-fix-S511-S560/W-01/` 及清单/台账/HANDOFF 的 W-01 状态。只修 S-526。
4. **本步明确不做**：不改技能安装 UI、许可/脚本规则、安装元数据、下载大小/超时/重定向次数上限（分别归其他 S）；不改公网 HTTPS 准入原则；不加依赖/服务/端口；不动生产服务/NAS/发布。
5. **验收方法/命令**：先写并运行一个失败回归（域名首次解析公网、实际连接被引到回环/内网时拒绝；重定向同样固定）；实现后核对**连接使用已校验的同一 IP**、**Host/SNI 仍是原域名且证书验证不绕过**，正常公网路径仍过。定向：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_skill_install.py -q`；相关安装测试 `test_skill_auto_install.py`、`test_skill_route_install_chain.py`；批次/收尾跑 `UV_NO_SYNC=1 bash scripts/check.sh`。
6. **计划外/待确认事项**：无。若发现 S-526 之外的缺陷只登记 `docs/ISSUES.md`，不在本步顺手改。
