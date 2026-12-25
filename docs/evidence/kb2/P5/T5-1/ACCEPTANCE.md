# T5-1 验收卡

**PASS。** 按名字找候选已接入对话与设置：真实候选展示来源、许可、更新时间、简介和安装链接；用户确认后可通过对话工具或设置页安装；无结果/断网的 URL/zip 回退、入口分流与候选元数据均有测试。真实对话确认后已把 `skill-creator` 装入隔离 dev（23 条技能）；首次 `find-skills` 安装亦成功。额外做“卸载后复装”时发现既有生命周期缺陷 **S-505**（未修、不阻断本任务）；对话候选被 `event_reply` 吞掉的问题 **S-506 已修并真实复验**。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 对话按名称搜索 | PASS：真实 Web 对话调用 `skill_search_candidates`，按 `find-skills`/`skill-creator` 检索；候选直接进入最终回复正文，包含来源、许可、更新时间、简介和安装链接。 | [find-skills 历史](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/chat/find-skills-history.json>)、[skill-creator 历史](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/chat/skill-creator-history.json>)、[find-skills SSE](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/chat/find-skills-search.sse>) |
| 设置页按名称搜索 | PASS：390/1440 两档真实页面搜索 `find-skills`，候选卡显示来源/许可/更新时间/简介，提供“查看来源”和“用此链接安装”；无横向溢出、0 console error。 | [ui-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/ui-probe.json>)、[390 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/shots/390x844-skill-candidates.png>)、[1440 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/shots/1440x900-skill-candidates.png>) |
| 用户确认后安装 | PASS：真实对话中用户先要求“只列候选、不要安装”，模型只检索；用户明确“仅本地自用”后，模型调用 `skill_install_url`，`skill-creator` 安装成功并刷新目录。另一次真实 API 确认 `confirm_local_use=true` 后，`find-skills` 安装成功。 | [skill-creator 安装 SSE](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/chat/skill-creator-install.sse>)、[find-skills 安装响应](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/api/install-find-skills-confirmed.json>)、[安装后目录](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/api/skills-after-skill-creator.json>) |
| 候选信息可核对、不虚报 | PASS：来源标为 `GitHub 仓库 vercel-labs/skills` / `anthropics/claude-plugins-official`，页面链接保留；许可分“包内 frontmatter”与“仓库 LICENSE”；包内未声明写“未声明”，仓库许可未知写“未核实”；`Complete terms in LICENSE.txt` 被标为无效 SPDX（`license_valid=false`），不冒充合法许可；更新时间取 GitHub 文件提交 API，失败回退 Atom，再失败写“未核实”。 | [search-find-skills.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/api/search-find-skills.json>)、`test_skill_management.py` 的 `test_github_metadata_reports_package_license_and_invalid_spdx` |
| 无外网/无结果给 URL/zip | PASS：检索网络失败或 0 候选时返回可操作提示，明确要求提供公网 HTTPS 链接或本地 `.zip`；不生成假候选。 | `test_skill_search_tool.py` 的 no-result/network 用例、`test_skill_management.py` 的 no-result 用例 |
| 入口不误判写作 | PASS：“按名字找/搜技能”“找一下能写公文的技能包”均判定为 `chat`；“写一份关于安装技能的通知”仍为 `writing`。 | `test_skill_search_tool.py::test_skill_name_search_stays_chat_not_writing` |
| 不新造市场/后台 | PASS：只复用现有必应检索与 GitHub 公开 API/raw 内容；没有新增服务、端口、后台或数据库表。 | 代码改动、`production/state.txt`、T5-1 开工卡 |
| 真实安装无重启生效 | PASS：`skill-creator` 安装后 dev 目录 23 条且 `enabled=true`、source=`external`；生产仍 22 条且无该技能。 | [dev 目录](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/api/skills-after-skill-creator.json>)、[生产只读状态](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/production/state.txt>) |
| 回归与 UI 巡检 | PASS：T5-1 相关链 **170 passed**；全量 `check.sh` **EXIT=0**（product/native **1169 passed**、kb_core/legacy **103 passed**）；`audit.py` **FAIL: 0**；`matrix.py` 0 问题。 | [tests-focused.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/tests-focused.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/check-full.txt>)、[ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/ui-audit.txt>)、[ui-matrix.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/ui-matrix.txt>) |

## 实现要点

- [skill_search.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_search.py>)：两条必应检索（GitHub 站内 + 通用）合并去重；去掉“技能包/技能/skill”尾部通称；没有可安装直链时补一次 `{名称} skill` 查询；GitHub blob 转 raw；补充仓库 LICENSE、SKILL.md frontmatter 许可/简介、文件提交更新时间；无效 SPDX 标记；去重/排序后截断；网络/无结果给 URL/zip 指引。
- [skill_tools.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_tools.py>)：新增对话 Host 工具 `skill_search_candidates`（只检索、不安装），输出候选字段并明确“等用户确认后才调用 `skill_install_url`”；老助手升级时同时补搜索/安装工具。
- [webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>)、[chat_assistant.md](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/prompts/chat_assistant.md>)：默认对话助手工具表加搜索；Web 对话屏蔽 `send_message`（S-506），防止候选只进 `event_reply`；提示词要求候选直接写进最终正文、确认后再装、无直链给 HTTPS/zip。
- [settings-agent.js](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/static_user/ui-v2/settings-agent.js>)：候选卡显示来源、许可/许可来源与无效提示、更新时间、简介；保留“查看来源”“用此链接安装”。

## 失败与缺陷

- **S-506 已修**：真实 Web 对话中，模型把完整候选放进 `event_reply`（模拟发送），最终正文只剩“已列出候选”。修法：Web 对话的 debug payload 屏蔽 `send_message`，模型无此工具后直接输出候选。真实复验 `find-skills`/`skill-creator` 均直接列出候选，SSE 无 `event_reply`；工具调用核对见 [tool-calls.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/chat/tool-calls.txt>)。
- **S-505 未修（登记）**：额外的卸载后复装 `find-skills` 试验报 `revision_conflict`，因为 T1-9 卸载只删 SkillStore，不删 `kbx_skill_*` 元数据。属既有生命周期缺陷，不在 T5-1 发现/检索范围；见 [失败 SSE](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/chat/find-skills-reinstall-s505.sse>) 与 [ISSUES S-505](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>)。首次安装已成功，S-505 不阻断 T5-1。
- `docx` 候选项的包内许可 `Complete terms in LICENSE.txt` 不是有效 SPDX，候选检查将其标为 `license_valid=false` 并显示 SPDX 无效；不冒充合法许可、不自行补写。

## 边界

- 真实安装/对话只在隔离 dev（18765，数据副本）执行；dev 结束后已停止，`18765` 无监听。
- **生产未部署、未重启、未改数据**：`kb-next` MainPID `863785`、启动 `2026-12-24 21:35:07`、版本 `1.6.6`、`/healthz` ok，四服务 active，生产技能仍 **22** 条且无 `skill-creator`；详见 [production/state.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/production/state.txt>)。
- 未改正式公文 A1–A8 主链路，未新增服务/端口/角色/表；本轮未推镜像、未打安装包。

## 下一步

T5-2 外部包验收流程：在 T5-1 候选基础上按规范做目录体检、样例、许可、脚本、凭据、路径、大小与不可信包分支；继续验证安装/卸载/回装生命周期（S-505 另案或在对应任务处理）。P5 阶段门待 T5-2～T5-4 完成后写。
