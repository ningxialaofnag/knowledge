# W-03 开工卡（S-543）

1. **当前步骤/门禁**：A 批第 3 条 W-03 / S-543：安装 URL 的 query（可能含 token）原样入库/审计/响应。按单条施工规则先红后绿；尚未过关，不开下一条 W-04。
2. **依据条款**：
   - 铁律（2026-12-20）：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；范围外问题只登记 `docs/ISSUES.md`，不顺手修；没有用户明确命令不改文件/配置/服务/端口，不加独立进程/服务/端口，不换壳；涉及生产/线上先报范围等确认。
   - 2026-12-25 21:05 用户指令：本机 `/Users/kevin/知识中枢` 的 `sync-055` 是唯一开发主线；NAS 及 NAS 上 DSH 不再开发、不再改代码或配置，只作为生产部署环境；后续本机主线开发、验证、按流程发布。
   - 2026-12-25 用户要求：按 `docs/audit/2026-12-25-writing-system-audit.md` 的审计项形成任务清单，一条一条修复；`docs/修复任务清单-审计S511-S560.md` 的 W-03 / S-543 完成判据：带 token query 的输入不出现在 `kbx_skill_install` / `kbx_skill_version` / `kbx_audit_log` / 响应中，仅保留 scheme+host+path；前置：无。
   - `kb-next/AGENTS.md` 开工硬闸门与范围条款（开工卡六项、范围外只登记、改一处不扩散）。
3. **本步批准范围（只修 W-03）**：
   - `kb-next/src/langbot/pkg/product/skill_install.py`：统一 URL 脱敏 helper；`_install_analysis`、`_save_transform`、`sync_installed_skill_metadata`、`_install_transform_impl` 等落库/审计/响应边界统一脱敏；下载 `_download` 保持原 URL/query 可用性。
   - `kb-next/src/langbot/pkg/product/skill_meta.py`：在写入边界（`_install_desired` / `_audit`）复用同一脱敏 helper，确保 `kbx_skill_install.source_url`、`kbx_skill_version.source_url`、`kbx_audit_log.detail.source_url` 不落敏感 query/fragment。
   - `kb-next/tests/product/test_skill_install.py`、`kb-next/tests/product/test_skill_auto_install.py`：新增/更新回归断言，覆盖成功安装、重定向、拒绝、自动分支、改造预览/安装、上传无 URL；不删测试掩盖缺陷。
   - 本任务证据 `docs/evidence/audit-fix-S511-S560/W-03/`（`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`ruff.txt`、`full-check.txt`、`README.md`）。
4. **本步明确不做**：
   - 不改 W-01（DNS rebinding）与 W-02（zip 上传共享校验）已提交行为；不开始 W-04。
   - 不改数据库 schema；不迁移/清理历史运行数据；不改服务、端口、进程、NAS 生产、配置文件、版本号、打包或发布；不 `git commit/push`。
   - 不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`（待主代理复核后统一更新）。
   - 不修 S-543 之外的审计项；发现计划外缺陷只报告/登记建议，不顺手改。
   - 不把真实下载 URL 的 query 去掉（下载与重定向请求仍需带正确 query，仅落库/审计/响应脱敏）。
5. **验收方法/命令**：
   - 先写失败回归并运行：带 token/query/fragment 的安装 URL 成功安装后，响应所有 URL 字段及 `kbx_skill_install` / `kbx_skill_version` / `kbx_audit_log` 仅保留 scheme+host+path；下载请求仍带正确 query；重定向最终 URL 脱敏；拒绝/预览/改造路径不泄漏；上传无 URL 不回归；空路径沿用 `_audit_url` 口径。
   - 定向：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_skill_install.py tests/product/test_skill_auto_install.py tests/product/test_skill_route_install_chain.py tests/product/test_skill_naming.py tests/product/test_skill_management.py -q`
   - Lint：`cd kb-next && .venv/bin/ruff check src/langbot/pkg/product/skill_install.py src/langbot/pkg/product/skill_meta.py tests/product/test_skill_install.py tests/product/test_skill_auto_install.py`
   - 全量：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
   - 关键通过/失败数保存到 W-03 目录对应日志与 `README.md`。
6. **计划外/待确认事项**：无。若发现 S-543 之外的缺陷，仅报主代理，不在本步修复。开工前已核对：当前分支 `sync-055`，HEAD `75cf0b13`，工作区干净（W-01/W-02 已提交）。
