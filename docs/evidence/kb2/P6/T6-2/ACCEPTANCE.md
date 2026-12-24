# T6-2 验收卡：2.0 版本与文档收口

- **任务**：P6/T6-2（T6-1 已验收）；升 **2.0.0**，同步全部版本源、CHANGELOG、HANDOFF、ISSUES、方案/手册/执行计划状态。
- **验收时间**：2026-12-25 05:05 CST
- **结论**：**PASS**。版本一致性通过；版本记录测试与全量检查通过；文档状态与实际一致；生产未部署/未重启/未改数据；未推镜像、未打正式包。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 版本号 | PASS：`./scripts/kb_ver.sh 2.0.0` 完成，全部版本源一致 | [kb_ver.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/kb_ver.txt>)、[version-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/version-check.txt>) |
| 版本源覆盖 | PASS：`config.py`、`kb-next/pyproject.toml`、`product/version.py`、`langbot/__init__.py`、`kb_core/__init__.py`、`uv.lock`、egg-info 与 CHANGELOG 顶部均为 **2.0.0** | [version-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/version-check.txt>) |
| 内置扩展/上游记录 | PASS：`builtin/extensions.json` 5 个内置扩展与 `kb-next/docs/UPSTREAM.md` 产品版本/回退说明同步 2.0.0；JSON 可解析 | [version-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/version-check.txt>)、[tests-version.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/tests-version.txt>) |
| venv 元数据 | PASS：`uv sync --frozen --offline` 将 `knowledgehub` 1.6.6 → 2.0.0 | [uv-sync.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/uv-sync.txt>) |
| 版本记录测试 | PASS：`test_version_records.py` + `test_upstream.py` **10 passed** | [tests-version.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/tests-version.txt>) |
| 全量检查 | PASS：`check.sh`（`UV_NO_SYNC=1`）**EXIT=0**；product/native **1185 passed**、kb_core/legacy **103 passed** | [check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/check-full.txt>) |
| CHANGELOG | PASS：`[2.0.0] - 2026-12-25` 记录 UX、技能/路由/多技能、外部包、四类写作任务、关键修复与部署说明；顶部版本 2.0.0 | [CHANGELOG.md](</vol2/@appdata/trim.knowledgehub/rag-stack/CHANGELOG.md>) |
| HANDOFF/ISSUES | PASS：T6-2 交接条目、S-474 复验记录与证据索引已更新；保留 S-483 未修 | [HANDOFF.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/HANDOFF.md>)、[ISSUES.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>) |
| 方案/手册/计划状态 | PASS：技术方案改为已实施并收口；开发手册、执行计划、任务级执行计划标明 T6-2 完成、下一步 T6-3；kb-next README/旧交接单标注 2.0.0 与生产仍 1.6.6 | [doc-status.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/doc-status.txt>)、[PLAN](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/PLAN-知识中枢2.0-个人版.md>)、[开发手册](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/开发手册-知识中枢2.0-个人版.md>)、[执行计划](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/执行计划-知识中枢2.0-个人版.md>)、[任务级执行计划](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/任务级执行计划-知识中枢2.0-个人版.md>) |
| 生产只读 | PASS：`/api/version` 仍 **1.6.6**；四服务 active；MainPID/启动时间与 T6-1 后一致；docs 6548/chunks 153207/nodes 31627/edges 163153/kpages 6952、kbx 七表、bots、WPS、skills 22 条与 T6-1 后一致；8765/8770/8766/5401 监听仍在；快照 `checks` 全 true | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/production-compare.txt>)、[production-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/production-after.json>)、[after-services.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/production-after-services.txt>) |
| 边界 | PASS：未部署生产、未重启、未改数据；未改业务代码/提示词/技能/表；未新增服务/端口；未推镜像、未打正式包 | 上表生产只读、边界说明 |
| 开工卡/命令/验收卡 | PASS：`OPENING-CARD.md`、`commands.txt`、本卡 | 本目录 |

## 版本源清单（2.0.0）

- `config.py`
- `kb-next/pyproject.toml`
- `kb-next/src/langbot/pkg/product/version.py`
- `kb-next/src/langbot/__init__.py`
- `kb-next/src/kb_core/__init__.py`
- `kb-next/uv.lock`
- `kb-next/src/knowledgehub.egg-info/PKG-INFO`（存在时同步）
- `kb-next/builtin/extensions.json`（5 个内置扩展）
- `kb-next/docs/UPSTREAM.md`（产品版本与回退说明）
- `CHANGELOG.md` 顶部 `[2.0.0]`

## 生产只读与观察

- 生产 `kb-next` **未重启、未部署**：`/api/version` 为 **1.6.6**，MainPID 仍 `863785`，启动时间仍 `2026-12-24 21:35:07`；其余三服务 PID/启动时间未变。
- `/api/version` 的 `commit` 字段会读取工作树 HEAD，所以显示为最新提交号；**不代表生产已加载 2.0 代码**。
- 内置扩展目录按设计每次读取 `extensions.json`，因此生产接口已显示 5 个内置扩展 **2.0.0**（服务未重启）；产品版本仍 1.6.6，T6-3 重启后对齐。此项是版本补齐后的读取现象，不是数据/主链路改动，不登记为产品缺陷。
- 生产数据与 T6-1 后快照一致：docs 6548、chunks 153207、nodes 31627、edges 163153、kpages 6952；`kbx_skill_meta/install/version/alias/settings/audit/writing_state` 22/22/22/22/0/52/5；WPS 4058 文件/154 目录/0 失败；渠道 1 个；skills 22 条（writing 13 / task 6 / domain 3）。
- 监听端口按目标端口核对：8765（本机+网关）、8770、8766、5401 全程存在；未新增服务或目标端口。瞬时高端口不在比对范围。

## 边界与下一步

- 本轮**不改**正式公文 A1–A8 节点/角色/门禁/两轮上限，不改页面/模板/样式/业务逻辑。
- **生产切到 2.0 留 T6-3**：按 P0 回退点备份、先提交、按需重启 `kb-next`/`kb-next-gw`，再验证 `/api/about` 提交、版本、四服务、入口与数据；失败按回退点恢复。若用户要求切换前再确认，在 T6-3 停下等待。
- S-483（git 私有更新 ref 坏对象）仍在，未擅动 `.git`。
- 未推 Gitee/GitHub 镜像；未制作 FPK/DMG/正式包。

## 下一步

**P6/T6-3 生产切到 2.0**；随后 **T6-4 用户交付与最终验收** 与 P6 阶段门。
