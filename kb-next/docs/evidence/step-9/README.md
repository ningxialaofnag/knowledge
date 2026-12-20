# 第 9 步证据：Skill、模板、规则、profile 和提示词迁移（G3）

日期：2026-12-19。运行时数据根均为 `/tmp` 临时目录，未写旧 `rag-stack` 生产数据。

## 复跑命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next

# 1) 种子发布（不启动完整核心，验证 skills.root 命名空间仓库）
root=$(mktemp -d /tmp/kb-next-step9-seed-XXXXXX)
mkdir -p "$root/labels"
printf '{"instance_id":"instance_12345678-1234-5678-1234-567812345678"}\n' \
  > "$root/labels/instance_id.json"
uv run python tools/seed_builtin.py --data-root "$root" --skills-root "$root/skills"

# 2) 完整 boot + 产品 SkillRepository + skill_* / doc_rules / doc_template / activate
uv run python tools/smoke_skills.py --json --out docs/evidence/step-9/runtime.json

# 3) 第 7 步 Web 路由/SSE 回归（写入后提取 JSON 段落）
uv run python tools/smoke_webchat.py --json

# 4) 第 8 步真实模型写作链路在 Skill 注入后的回归
uv run python tools/smoke_writing.py --profile notice --expect pass --json \
  --transcript docs/evidence/step-9/v5-pass.json
uv run python tools/smoke_writing.py --profile notice --expect fail --json \
  --transcript docs/evidence/step-9/v5-fail.json

# 5) 全量静态检查 + 单元回归
./scripts/check.sh

# 6) 抽取脚本可重现性（重抽后 skills.py 与工作树一致）
python scripts/extract_kb_core.py --target /tmp/kb9-extract3
diff -u /tmp/kb9-extract3/skills.py src/kb_core/skills.py
```

## 结果

| 证据 | 结果 |
|---|---|
| [seed.json](seed.json) | 12 个 Skill 发布成功：11 内置 + `capital-21c`；失败 0 |
| [seed-second.json](seed-second.json) / [seed-force.json](seed-force.json) | 第二次发布 12 个全部 `skipped`；`--force` 重发 12 个成功，验证幂等与显式更新 |
| [runtime.json](runtime.json) | 完整 boot 后 `SkillRepository` 与 `ProductSkillService` 读到 12 个；**23 项检查全 true**；含 activate 目录/默认对话配置、8 套模板逐个生成、SkillManager 缓存 |
| [webchat.json](webchat.json) | 第 7 步 29/29 回归通过，chat/writing 路由与 SSE 未回归 |
| [v5-pass.json](v5-pass.json) | 真实模型 5 次调用，1 轮通过，5 个交付物；`case.skills=[gongwen]`、`skill_injection.brief_has_skill=true` |
| [v5-fail.json](v5-fail.json) | 真实模型 10 次调用，2 轮后未通过，`all_pass=false`，交付 3 个未通过文件；`case.skills=[gongwen]`、`brief_has_skill=true` |
| [check.txt](check.txt) | `./scripts/check.sh` exit 0：**627 passed + 53 passed**，ruff 通过 |
| [extract-check.txt](extract-check.txt) | 抽取脚本重跑后与 `src/kb_core/skills.py` diff 为空（exit 0） |

## 验收项对照

- 12 个 Skill：`runtime.json` 的 `catalog_12`、`skill_manager_12` 为 true。
- 11 内置 + 1 用户：`capital-21c` / 显示名「21世纪资本论」，带 10 个章节；`chapters_present` 为 true。
- 旧 id 别名：`aliases.json` 与 Skill 元数据 `legacy_id` 双写；`skill_load("21世纪资本论")` 与 `skill_read_file("21世纪资本论", "chapters/ch01.md")` 通过。
- 8 套模板、10 个 profile、7 份规则：`templates_8`、`templates_generate_all`、`profiles_10`、`rules_gbt9704` 为 true；`tests/product/test_skills.py` 用 minutes/notice 各跑通一次 draft_gate。
- 确定性注入（不依赖模型自觉）：Web 对话由 `ProductSkillPreloader` 注入；写作 `prepare` 把命中 Skill 写进 case 与 brief；渠道/route 的 Agent 调用由 `workflow.agents.run_agent` 在运行时做同样的确定性注入并携带冻结 catalog；`ProductWritingService.run` 给角色 Agent 的 runtime 绑定同一 catalog。
- 26 工具回归：`tests/product/test_host_tools.py` 与 `tests/kb_core` 在全量检查中通过；`skill_*` 在 snapshot 下读取仓库，回退测试仍读 `builtin`（非产品路径）。
- 种子到仓库：`seed.json` 显示 12 个全部 `seeded`；连续第二次运行全部 `skipped`；带 `--force` 重发 12 个成功。
- 编辑新版本：`tests/product/test_skills.py` 中 `update_skill` 产生新 revision；旧运行捕获的 catalog 快照 revision/正文保持不变，下一次预加载使用新版本。
- activate：`runtime.json` 的 `chat_activate_allowed`、`role_activate_allowed`、`activate_tool_present`、`chat_config_activate` 均为 true。
- 角色 Agent 快照：`tests/product/test_skills.py` 的 `test_run_agent_injects_skill_prompt_and_catalog` 覆盖注入与 catalog 透传；`test_writing_run_attaches_skill_catalog_and_skips_agent_reinjection` 覆盖写作 runtime 绑定与不重复拼接。

## 独立复核发现与修复

首轮独立复验发现 6 项（S9-V1–V6），均已在工作树修复；详见 `docs/ISSUES.md` 的 S-243–S-251 与复验记录。

## 边界

- “设置→智能体→插件与 Skill”页面属于第 17B 步；本步交付服务层 `SkillService` / `SkillRepository` 的列表、读取、编辑版本能力，页面级验收留到第 17B。
- 产品运行配置需要 `skills.persistence: filesystem` 与 `skills.root`（见手册第 3 章示例）；第 9 步冒烟显式设置这两个环境变量。字段归属/配置生成归第 12B 步；`seed_builtin.py` 只发布文件系统仓库，遇到非 filesystem 配置会明确报错。
- 旧 `data/agent/profile.json` 在本机不存在，未产生迁移数据；`profile_get/profile_set` 工具与提示词注入使用 `KB_AGENT_HOME/profile.json`，已接入对话/写作上下文。
- `extract_kb_core.py` 已补齐第 9 步后处理，重抽不会抹掉 `using_catalog`、用户 Skill 目录、YAML 解析、display_name/legacy_id 与运行时章节读取。
- 旧 `rag-stack/skills` 原件与 `data/agent/skills/21世纪资本论` 未改；本步只新增 `builtin` 副本与产品仓库种子。
- 未打 fpk、未推镜像、未动旧 0.0.109 生产服务。
