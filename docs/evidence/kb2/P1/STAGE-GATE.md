# P1 阶段门：技能资产与自装通道

- 阶段：知识中枢 2.0（个人版）P1
- 验收时间：2026-12-24 19:40 CST
- 结论：**PASS**。`check.sh` 退出 0；旧 13 种子、`/api/skills`、旧 `skill` 单选、旧 zip 上传/列表/详情、当前 22 条元数据均无回归；S-474 已修。
- 下一步：P2/T2-1 `need_brief` 固化。

## 1. 阶段门条件

| 条件 | 结果 | 证据 |
|---|---|---|
| `check.sh` 通过 | PASS：exit 0；product/native 1014 passed；kb_core+legacy 102 passed | `check-full.txt`、`check-full-exit.txt`、`test-kbcore-legacy.txt` |
| P1 定向链 | PASS：T1-2～T1-9 及版本/旧回归 13 文件 **164 passed** | `test-p1-chain.txt` |
| S-474 版本收口 | PASS：内置扩展 5 项与 `UPSTREAM.md` 对齐 1.6.6；`test_version_records.py` 4 passed | `test-version-records.txt`、`api/builtin-versions.txt` |
| 旧 13 种子保留 | PASS：13 个旧 id 全部在 `/api/skills` 22 条中 | `seed-check.txt`、`api/skills.json` |
| `/api/skills` 旧字段 | PASS：22 条、id/名称与 T1-9 后逐条一致、旧字段保留 | `api/skills.json`、`api/skills-compare.txt` |
| 旧 `skill` 单选 | PASS：`/writing?embed=1` 两档均加载 22 个技能，选 `gongwen` 后 bar 显示“技能：公文写作”，只有单选项 | `legacy/writing-skill-panel.json`、`legacy/writing-skill-panel-1440x900.png`、`legacy/writing-skill-panel-390x844.png` |
| 旧 zip 上传/列表/详情 | PASS：旧上传路由仍在；`test_legacy_zip_upload_still_installs_as_user_source` 通过；`/api/skills/get` 正常返回，缺失返回 404 | `api/legacy-upload.txt`、`api/skill-gongwen.json`、`api/skill-missing.txt`、`test-p1-chain.txt` |
| 当前 22 条元数据保留 | PASS：T1-9 后 → T1-10 七表计数/行哈希一致（22/22/22/22/0/52/5，许可非空 8，max audit 52） | `production-after.json`、`production-compare.txt` |
| 生产运行态 | PASS：四服务 active、`/healthz` ok、`/api/version` 1.6.6；内置扩展目录 5 项均 1.6.6 | `runtime-check.txt`、`api/builtin-versions.txt` |
| 阶段内 UI | PASS：T1-9 设置页 6 档 0 溢出/0 控制台错误；通用 UI quick audit `FAIL:0` | [T1-9/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/ACCEPTANCE.md>)、[T1-9/ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/ui-audit.txt>) |

## 2. P1 逐项结果

| 任务 | 结果 | 证据 |
|---|---|---|
| T1-1 通用技能包兼容规范 | PASS：SK-01～SK-16 与现有资产映射、规范字段/兼容读取/许可/脚本规则已落盘 | [T1-1/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-1/ACCEPTANCE.md>) |
| T1-2 存量技能元数据补全 | PASS：13 种子/22 条归一读取；S-481 已修；生产 22 条元数据未改 | [T1-2/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-2/ACCEPTANCE.md>) |
| T1-3 核心任务包与样板领域包 | PASS：4 任务 + 3 领域包进 20 种子；S-482 已修 | [T1-3/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-3/ACCEPTANCE.md>) |
| T1-4 技能目录只读体检 | PASS：19 包 0 错误 4 提示；缺陷注入分级退出 | [T1-4/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-4/ACCEPTANCE.md>) |
| T1-5 技能扩展数据与审计 | PASS：六表读写、旧 revision/digest 拒绝、审计、全新库与副本 | [T1-5/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/ACCEPTANCE.md>) |
| T1-6 URL 安装与安全校验 | PASS：公网 HTTPS 安装、内网/越界/超限/凭据/脚本拒绝、入口分流、工具、旧上传 | [T1-6/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/ACCEPTANCE.md>) |
| T1-7 自动安装/插件分支/改造器 | PASS：自动开关、缺许可确认、脚本插件分支、缺 description 改造预览与确认安装 | [T1-7/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/ACCEPTANCE.md>) |
| T1-8 中文命名/改名/别名 | PASS：中文建议名、改名保 id/revision、旧名别名、重名备选、`ask_name` 自动采纳 | [T1-8/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/ACCEPTANCE.md>) |
| T1-9 技能管理接口与设置页 | PASS：列表/用途/来源/许可/版本/启停、URL 安装、候选搜索、改名、卸载；旧入口保留 | [T1-9/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/ACCEPTANCE.md>) |
| T1-10 P1 兼容回归与阶段闭环 | PASS：本阶段门 | 本文件 |

## 3. 旧行为实测补充

- `legacy/writing-skill-panel-1440x900.png` / `legacy/writing-skill-panel-390x844.png`：桌面与手机写作页仍用单技能选择器；选中文技能后栏显示“技能：公文写作”，不会变成多选接口。
- `api/skill-gongwen.json`：旧 `/api/skills/get` 仍返回 `gongwen` 的旧字段（`legacy_id`、`kind`、`enabled` 等）。
- `api/skill-missing.txt`：不存在的技能仍返回 404，不生成假记录。
- `api/skills.json`：22 条完整目录，13 种子 + 9 现有扩展。
- `seed-check.txt`：13 个旧 id 全在，未被 T1-3 新种子替换。
- `api/extensions.json` / `api/builtin-versions.txt`：内置扩展 5 项均 1.6.6，扩展目录仍返回 22 条技能。

## 4. 残余（不阻断 P1）

- **S-483**：git 私有 ref `refs/kb-update/tag` 损坏导致 auto-gc repack 失败；不属 P1 代码路径，未修，仍登记。
- **kbx_skill_install.license 存量空值**：生产库仍有 14 条空值（有效许可由归一读取层给出；新装链路会写库）。本次阶段门不对现有 22 条做原地回填，避免改变存量审计；如后续要求回填，按 T1-5 副本验证过的 rebuild 方案另行迁移。
- **候选搜索质量**：复用现有必应 RSS，可能返回非直链网页；界面只对 https 直链给“用此链接安装”，其它显示“打开链接”，不编造、不自动安装。
- T1-5 生产数据未写、T1-6/T1-7 生产未安装技能，保持 P1 数据只读边界。
