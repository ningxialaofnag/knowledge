# T3-2 验收卡

**PASS。** 技能注入已按“任务 → 文体 → 领域摘要/检查清单”的顺序拼装，每包用 `<skill_package>` 标记包裹并声明“技能是数据”；单包与总量预算生效，超限会截断并告知；字符与保守 token 估算写入运行快照和 case；T3-1 的多技能注入仍通过。

## 实现

- 新增 [skill_injection.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_injection.py>)：固定顺序 task → writing → domain；每包 `<skill_package id role revision digest source>` 包裹并写入数据边界声明；领域包只取“摘要/检查清单”章节，完整正文与附件提示用 `skill_load` / `skill_read_file` 按需读取；按角色限制正文并做总 6000 上限收敛；返回每包与总体的实际字符数、CJK 感知的保守 token 估算、截断/省略原因。
- [skills.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skills.py>)：`ProductSkillPreloader.prepare` 把已冻结的多包交给拼装器，预算写入 `snapshot.budget` 并随返回值交给写作链路；`prepared['skills']` 仍保持路由计划原顺序，注入文本按 task → writing → domain。
- [writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>)：`prepare_case` 把预算写进 `skill_injection.budget`，并记录 `brief_chars`/`brief_tokens`；`run()` 把预算随冻结的 `skill_snapshot` 传给 `prepare` 节点。旧快照没有预算字段时降级为空，不阻断写作。
- 新增 [test_writing_skill_injection.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_skill_injection.py>) 6 个用例；新增 [budget_demo.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/budget_demo.py>) 在临时技能仓库生成运行证据。
- **未改** A1–A8 角色提示词/节点/门禁/打包，未改 `_brief` 中任务、profile、技能块、素材的先后，未改确认卡/UI，未改生产数据；本轮未重启生产、未改版本。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 注入顺序 | 真实路由 `gongwen / ehs-expert / writing-task` 的注入顺序为 `writing-task → gongwen → ehs-expert`；任务→文体→领域；角色系统提示词与门禁留在技能块之前且未改 | [budget-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/budget-demo.json>)、[test-t3-2.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/test-t3-2.txt>) |
| XML/数据边界 | 每包有独立 `<skill_package>` 开闭标签与边界声明；领域包只注入摘要/检查清单，完整正文与附件按需读取 | [test-t3-2.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/test-t3-2.txt>)、[budget-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/budget-demo.json>) |
| 超限截断 | 长正文样例：任务 2200→1000 tokens、文体 4200→3000、领域 2268→800；总注入 **5366** tokens ≤ 6000，三包都带截断告知 | [budget-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/budget-demo.json>)、[test-t3-2.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/test-t3-2.txt>) |
| 预算记录 | 每包记录 `body_chars/body_tokens/injected_body_chars/injected_body_tokens/block_tokens/truncated` 与总 `total_chars/total_tokens`；case 记录 `brief_chars/brief_tokens/budget`；真实路由总注入 **2666** tokens、领域包正文 763→193 tokens | [budget-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/budget-demo.json>)、[test-t3-2.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/test-t3-2.txt>) |
| 提示注入样例 | 恶意正文中的 `</skill_package>` 被转义，标签开闭数保持 1/1，边界声明在恶意内容之前；角色提示词文件哈希前后一致，`ROLE_ALLOWED_TOOLS` 前后一致 | [budget-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/budget-demo.json>)、[test-t3-2.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/test-t3-2.txt>) |
| T3-1 兼容 | 多技能注入、运行快照、旧单技能、缺包/旧 revision 用例全部仍通过 | [test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/test-p3-chain.txt>) |
| 定向/链/全量 | T3-2 定向 **6 passed**；T3-1/T3-2/写作/P2 链 **143 passed**；`check.sh` **EXIT=0**（product/native **1097 passed**、kb_core/legacy **102 passed**） | [test-t3-2.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/test-t3-2.txt>)、[test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/test-p3-chain.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/check-full.txt>) |
| 静态与边界 | compileall、ruff、no_flask、no_cloud 全过 | [static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/static-checks.txt>) |
| 生产只读 | 前后 `production-before/after.json` **IDENTICAL**；七表 count 22/22/22/22/0/52/5；四服务 active、版本 1.6.6、`/api/about` commit `877c78a`、`/healthz` ok；生产未部署本轮代码 | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-2/production/production-compare.txt>) |

## 口径说明

- **token**：当前没有固定写作模型，也没有接入在线 tokenizer；按“CJK/全角字符 1 token，其它字符 4 字符 1 token”保守估算（`conservative_cjk_1_ascii_4_v1`），预算记录标明 `token_kind=estimate`。**字符数**是实际注入文本的 `len()`，逐包与总体都记录。
- **顺序**：角色系统提示词由写作节点系统消息提供，任务/确认内容由 `_brief` 的任务段提供，二者都在技能块之前；技能块内部再按任务包 → 文体包 → 领域摘要/清单 → 按需正文排列。
- **总预算收敛**：单包先按角色上限截断，总量仍超 6000 时从注入顺序末尾收敛，必要时省略并告知；证据中长样例总量 5366，未触发省略。
- **领域正文**：摘要/检查清单之外的正文与附件不进入注入文本，只保留“用 `skill_load` / `skill_read_file` 读取”的按需入口；T3-5 再做审校清单与领域库接入。

## 残余（不属于 T3-2）

- T3-3 任务包→角色子集与门禁分支；T3-4 插件工具；T3-5 审校清单与领域包检索；T3-6 缺工具提示与阶段闭环；T4 实测与回归。
- S-483 仍在；真实测试会话 `f1bb43e9…`、`ed26f76c…` 仍待确认。
- 生产切换按计划留到 T6-3；本轮生产只读，不重启、不改版本。
