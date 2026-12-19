# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 20:50**（产品版本 0.1.0-dev.1；第 9 步通过，标签 `handoff-lead-20261219-2050`）

## 当前状态

- **第 9 步通过（Skill、模板、规则、profile 和提示词迁移 / G3）**：11 个内置 Skill 已包化为 `builtin/skills/<slug>/SKILL.md`；旧用户 Skill 迁为 `builtin/user_skills/capital-21c/`（10 个 chapters，旧 id `21世纪资本论` 保留别名）；8 套 `doc_templates`、7 份 `writing_rules` 已迁入；10 个写作 profile 与 5 个角色提示词沿用第 8 步落盘结果并纳入本次验收。
- 运行时权威源已切换为 LangBot `SkillRepository`：`ProductSkillService` 负责种子发布、仓库快照、旧 id 别名和编辑版本；`ProductSkillPreloader` 按旧触发词逻辑确定性注入；旧 `skill_list` / `skill_load` / `skill_read_file` Host 工具在 snapshot 下读取仓库，写作/对话共用。
- `tools/seed_builtin.py` 可把 12 个 Skill 发布到 `skills.root` 命名空间；默认只补缺失，`--force` 重发。`tools/smoke_skills.py` 一条命令复跑 boot、12 Skill、8 模板、7 规则、10 profile、旧 id 别名、chapters、activate 与写作注入。
- `./scripts/check.sh` exit 0：**627 passed + 53 passed**；ruff 通过。第 7 步 Web 冒烟 29/29 回归通过；第 8 步 V5 在注入 gongwen 后复跑：pass 5 次真实调用 / 1 轮直通 / 5 个交付物，fail 10 次调用 / 2 轮后未通过 / 3 个未通过文件。
- 证据在 `docs/evidence/step-9/`；第 9 步独立复核 S9-V1–V6 已全部修复并复验，结论见 `docs/evidence/step-9/review.md`。问题台账见 `docs/ISSUES.md`（S-243–S-251）。
- 旧 `rag-stack` 0.0.109 仍在生产运行；本步未改旧业务代码/数据/服务/入口，未打 fpk，未推镜像。

## 本步交付（第 9 步）

| 项 | 结果 |
|---|---|
| 内置 Skill | 11 个：`biaoshu`、`excel`、`fangan`、`gongwen`、`guifan`、`jiancha`、`jishu-wendang`、`lunwen`、`ppt`、`zhaobiao`、`zhidu`；frontmatter 保留 `display_name`、`description`（含触发词）、`kind`、`doctype`、`summary`、`triggers`、`source`、`legacy_id`；旧正文原样保留。 |
| 用户 Skill | `capital-21c`，显示名「21世纪资本论」，`source=user`，`legacy_id=21世纪资本论`，chapters 10 个原样保留；`builtin/skills/aliases.json` 提供旧 id 映射。 |
| 模板/规则/Profile | 8 套模板（含 `style` 字段与 styles 空目录）迁入 `builtin/doc_templates`；7 份规范迁入 `builtin/writing_rules`；10 个 profile 在 `builtin/writing_profiles`；`doc_template_list` / `doc_rules` 读取新路径，返回口径不变。 |
| 种子与仓库 | `ProductSkillService.ensure_seeded()` 启动时补缺失，发布成功后刷新 `SkillManager`；`tools/seed_builtin.py` 支持 `--data-root/--skills-root/--instance-id/--workspace-uuid/--force`；连续第二次全部 `skipped`。 |
| 旧 id 与 chapters | `skill_load("21世纪资本论")` 返回「21世纪资本论」全文；`skill_read_file("21世纪资本论","chapters/ch01.md")` 返回章节；11 个内置逐个 `skill_load` 均返回正文。 |
| 确定性注入 | `ProductSkillPreloader` 按 `kb_core.skills.select` 的触发词/意图词逻辑；Web 对话把注入块和冻结 catalog 传给 Runner；写作 `prepare` 把命中 Skill 和 profile 写入 case/brief，写作 runtime 绑定 catalog；渠道/route 的 Agent 由 `run_agent` 做同一注入并带快照；`activate` 已进入 chat/角色允许列。 |
| 版本 | 管理端服务层 `update_skill` / `write_skill_file` 产生新 revision；旧运行持有的 catalog 快照保持旧 revision/正文，下一次运行读到新版本。 |
| 测试/证据 | `tests/product/test_skills.py`（11 项）；`tools/smoke_skills.py`（23 项）；证据 `docs/evidence/step-9/`（seed / runtime / webchat / v5-pass / v5-fail / extract-check；8 套模板逐个生成）。 |

## 本步实测修掉的缺陷

- **S-243**：`kb_core.skills` 未纳入 `KB_USER_SKILLS_DIR`，且逐行 frontmatter 解析读不出 YAML 列表/`display_name`/`legacy_id`；直接文件源只看到 11 个、触发词为空。已改 YAML 优先、保留旧兜底、纳入用户 Skill 目录并支持运行时 snapshot。
- **S-244**：`SkillManager` 先加载 0 个，随后才由 `ProductSkillService` 种子发布，缓存仍旧。已在发布后调用 `reload_skills`，首次全新 boot 可看到 12 个。
- **S-245**：`ProductSkillService.update_skill` 把 `base_revision` 同时放进 payload，可能污染 Skill metadata；已只作为关键字参数传递。
- 逐条见 `docs/ISSUES.md`（S-243–S-251）；独立复验 6 项（写作角色 catalog、activate、渠道 route 注入、证据、extractor、测试假绿）已修复。

## 当前已知 / 偏差

- “设置→智能体→插件与 Skill”页面属于第 17B 步；本步交付服务层列表/读取/编辑/版本与种子，页面级验收留到 17B。
- 产品运行配置需要 `skills.persistence: filesystem` 与 `skills.root`（手册第 3 章示例）；本轮完整 boot 冒烟显式设置这两个环境变量，配置字段归属与 `config.yaml` 生成归第 12B 步。
- 本机旧 `data/agent/profile.json` 不存在，没有可迁移的真实单位档案；`profile_get` / `profile_set` 仍读写 `KB_AGENT_HOME/profile.json`，第 9 步已把单位档案注入对话提示词和写作 brief。
- Skill 编辑目前只有服务层，不含旧聊天页 `/api/skills*` 写入口；旧入口按手册在第 16 步只保留只读或迁入设置页。
- 真实模型 V5 的通过/失败证据来自临时根；未写生产数据根。真实 ArtifactService/下载 API 归第 14/16 步；微信实发归第 15 步。
- 旧后台解析/向量化 worker 未迁入；旧 0.0.109 生产未动；未打 fpk、未推镜像。

## 下一步

**第 10 步：清退 LangBot 自带 RAG/知识库/embedding/rerank** —— 按手册第 10 章核对 `kb_core` 同进程知识服务已完整替代；目标 `/api/v1/knowledge*` 404，26 个 Host 工具仍可用；删除/停用自带知识库入口与依赖，保留产品知识能力。验收以 `docs/施工计划-第二步智能体改版.md` 与手册 v1.2 第 10 章为准。
