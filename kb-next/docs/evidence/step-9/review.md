# 第 9 步独立复验记录

复验者：`step9-verifier`（只读；未改文件、未提交、未打标签、未写旧 `rag-stack` 数据）
复验日期：2026-12-19
最终结论：**pass**（冻结工作树，20:50:51 之后无源码/测试/证据变动）

## 最终 verdict

首轮复验发现 6 项（S9-V1–V6，均已在 `docs/ISSUES.md` 记为 S-246–S-251），修复后第二轮复验确认：

- **V1 写作 Workflow 角色 Skill 快照**：`ProductWritingService.run` 把预加载 catalog 绑定到 `WorkflowRuntime`；`run_agent` 透传 `_product_skill_catalog`；`orchestrator` 写入执行 query；Host 工具无 snapshot 时回退 `ProductSkillService.cached_catalog`。
- **V2 activate**：chat 默认工具和 `ROLE_ALLOWED_TOOLS` / `ROLE_TOOL_NAMES` 纳入 `activate`；`skill_tool_loader.get_tools()` 实际包含 activate，默认对话 Agent 配置也包含。
- **V3 渠道 route 对话注入**：`run_agent` 入口已做产品 Skill 预加载（命中追加 system prompt，始终带 catalog）；写作 runtime 用 `skill_prompt_injected` 防止重复拼接。
- **V4 证据**：`runtime.json` 已持久化且 23/23 true；`v5-pass/v5-fail` 的 `case.skills=[gongwen]`、`skill_injection.brief_has_skill=true`。
- **V5 extractor 重现**：`scripts/extract_kb_core.py` 已补 `postprocess_step9_skills`；重抽到 `/tmp` 后 `skills.py` 与工作树 diff 为空（`extract-check.txt`）。
- **V6 测试假绿**：补写作 runtime 绑定、`run_agent` 注入/透传、activate 白名单、证据字段检查；`tests/product/test_skills.py` 共 11 项。

## 冻结后实测

- `./scripts/check.sh`：exit 0，**627 passed + 53 passed**，ruff 通过。
- `tools/smoke_skills.py --json --out docs/evidence/step-9/runtime.json`：**23/23** checks true，文件持久化成功。
- `v5-pass.json`：真实模型 5 次调用、1 轮通过、5 个交付物；`case.skills=[gongwen]`、`brief_has_skill=true`。
- `v5-fail.json`：真实模型 10 次调用、2 轮后 `all_pass=false`；`case.skills=[gongwen]`、`brief_has_skill=true`。
- `webchat.json`：第 7 步 29/29 回归。
- seed：12 seeded → 12 skipped → `--force` 12 seeded。
- 资产逐字节比对无丢失；旧 `rag-stack` 原件未改。

## 非阻塞记录

1. 既有产品会话/Agent 升级路径不会刷新已存在的默认对话 Agent 配置（`ensure_default_chat_agent` 直接复用旧 Agent）；当前尚无既有产品数据，不阻塞第 9 步。第 17 步/升级流程需要处理旧 Agent 的 `allowed_tools` 与单位档案提示。
2. 写作角色默认 `allowed_tools=[]`，activate 默认不可用；这与“按角色 tools 控制”一致，且命中的 Skill 正文已固定在 brief，不阻塞。
3. 20:48 出现 1 项 `test_host_tools` 既有随机 flake：8 位全数字 UUID 后缀被文件日期剥离正则误判；与第 9 步逻辑无关，重跑通过。已记录为既有测试风险。
