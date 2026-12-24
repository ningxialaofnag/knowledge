# T6-1 验收卡

**PASS。** 整座个人知识中枢 2.0 在隔离 dev（18765，生产数据副本）完成全量回归：生产当前数据完整（docs 6548 / chunks 153207 / BM25 153207 / 图谱 31627 节点 163153 边 / 知识页 6952），检索、图谱、文档管理四分区、WPS、分类、设置、渠道、技能/插件全部正常；写作四类任务沿用 T4-1/T4-2 真实交付并在本轮核对写前状态与输出恢复；`check.sh` **1185+103 passed**、2.0 外壳巡检 **5×20=100 项 FAIL:0**、历史全档巡检 **17×8=136 项 FAIL:0**、越界矩阵 **119 项 0 问题**；四服务 active、端口未变、未新增服务，生产未部署、未重启、未改数据。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 知识库检索 | PASS：3 条真实查询均 `mode=hybrid`、各 5 命中、耗时 133/137/146ms；“冬季安全生产培训”命中《2026年冬季安全生产培训安排》；`/api/get` 可按来源取正文（500 字）。 | [acceptance.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/acceptance.json>) `detail.search` |
| 知识库统计/入库 | PASS：知识服务统计与接口一致（docs=counts 合计、chunks=overview vector、nodes/edges=graph.json、kpages=knowledge_pages 文件数、BM25 索引数与搜索 index_size 一致）；生产入库/编译管线在 T6-1 观测窗口持续工作（chunks 153186→153207，BM25 自动重建 153186→153203→153207，docs 6548 不变、pending 39、failed 0）。本轮只读、未向生产写入；dev 未另起入库 worker。 | [acceptance.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/acceptance.json>) `detail.data`、[生产观测](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/production-live-growth.txt>) |
| 知识图谱 | PASS：`/api/nebula/meta` 31627 节点 / 163153 边与统计一致，示例节点与首屏 1235 节点 / 4200 关系；`/api/nebula/search?q=安全生产` 返回 12 项。 | [acceptance.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/acceptance.json>) `detail.knowledge_views.nebula` |
| 知识页/主题/评估/分类 | PASS：知识页 6951（列表/详情可读，与文件数一致）；主题 20 类；评估指标可读；分类 `ready=true`、30 个星系、业务文档 6598、对话 4615，AI 分类版本仍为 2026-12-22 21:06:59。 | [acceptance.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/acceptance.json>) `detail.knowledge_views` |
| 文档管理四分区 | PASS：文章管理/目录管理/WPS文档/上传文章四 tab 在 1440×900、390×844 均可见，分页面板有数据（文章行、目录行、WPS 已授权、上传目标），无横向溢出、0 console error。 | [ui-docs-sections.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ui-docs-sections.json>)、[1440 文章](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/shots/1440x900-docs-files.png>)、[390 WPS](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/shots/390x844-docs-wps.png>) |
| WPS 同步 | PASS：生产与 dev 状态均为 `authorized / installed`，`files=4058`、`folders=154`、`failed=0`，持续同步配置启用（600 分钟、目标 WPSDCS）；本轮未触发同步写操作。 | [acceptance.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/acceptance.json>) `detail.knowledge_views.wps`、[生产快照](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/production-after/snapshot.json>) |
| 设置 | PASS：`/api/settings/status`、`/api/config` 正常；2.0 外壳巡检覆盖 12 个设置页（general/gen/graph/task/about/dirsync/agent_model/agent_chat/agent_channels/agent_flow/agent_ext/agent_policy），5 档全部 PASS；矩阵另覆盖 WPS/分类等设置页签，0 问题。 | [ui-audit-kbnext.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ui-audit-kbnext.txt>)、[ui-matrix.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ui-matrix.txt>) |
| 用户壳/嵌入页 | PASS：知识概览、智能写作（`/writing?embed=1` iframe，输入区/发送/模型选择/技能面板/正文与角色事件）、语义检索、文档管理、知识页、知识图谱、评估优化、系统设置全页多档 PASS；无旧入口回归。 | [ui-audit-kbnext.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ui-audit-kbnext.txt>)、[ui-audit-root.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ui-audit-root.txt>) |
| 渠道 | PASS：产品库 `bots` 仍为 1 个渠道机器人「知识中枢 · 微信」，adapter `openclaw-weixin`、enable=1；设置页渠道分区巡检 PASS；未扩企业渠道、未改凭据。 | [acceptance.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/acceptance.json>) `detail.data.bots`、[生产快照](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/production-after/snapshot.json>) |
| 技能/插件 | PASS：dev `/api/skills` 24 条（writing 13 / task 6 / domain 5），13 个 1.6.6 种子 legacy_id 均保留，全部 enabled；扩展中心 `plugin_runtime.connected=true`、catalog 7、插件运行时启用；生产仍 22 条未动。 | [acceptance.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/acceptance.json>) `detail.settings`、[skills 清理记录](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/dev/uninstall-skill-creator.json>) |
| 写作四类任务 | PASS：新建（T4-1 论文/技术规范/安全环保通知，A8 通过）、修改（T4-2 revise，delivered）、审校（T4-2 review，只出 review_md）、润色（T4-2 polish，数字/结构不变，delivered）均有真实交付证据；本轮在 dev 核对修改会话 `d3b89b75…`（6 消息/4 输出）与审校-润色会话 `20321c53…`（16 消息/4 输出）的 prep/pipeline/输出完整恢复，写作测试全量通过。**本轮未重新调用模型**，沿用 T4 真实样例，未改 A1–A8。 | [T4-1 验收卡](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-1/ACCEPTANCE.md>)、[T4-2 验收卡](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/ACCEPTANCE.md>)、[acceptance.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/acceptance.json>) `detail.prewrite` |
| 8 套模板/公文版式（旧功能回归） | PASS：baogao/biaoshu/biaozhun/fangan/gongwen/guifan/zhaobiao/zhidu 逐套生成 docx，章节缺失 0；`gongwen` 标题方正小标宋简体 22pt/正文仿宋_GB2312 16pt/固定行距 28pt/首行缩进 32pt/页边距 3.7·3.5·2.8·2.6cm。 | [acceptance.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/acceptance.json>) `detail.templates` |
| UI 多档巡检 | PASS：2.0 外壳 `kb-next/tools/ui/audit.py` 5 档 × 20 页 = 100 项 `FAIL: 0`；历史全档 `tools/ui/audit.py` 17 档 × 8 页 = 136 项 `FAIL: 0`；`tools/ui/matrix.py` 5 宽度 × 8 页 + 设置页签 + agent-side = 119 项、0 问题。 | [ui-audit-kbnext.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ui-audit-kbnext.txt>)、[ui-audit-root.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ui-audit-root.txt>)、[ui-matrix.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ui-matrix.txt>) |
| 全量测试 | PASS：`check.sh` **EXIT=0**；product/native **1185 passed**；kb_core/legacy **103 passed**；静态检查全过。 | [check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/check-full.txt>) |
| 四服务/端口 | PASS：kb-api、kb-app-legacy、kb-next、kb-next-gw 均 active；MainPID 1681/240016/863785/448924、启动时间未变；8765（本机+网关）、8770、8766 监听，`kb-next` 插件运行时 5401；dev 仅 18765 与 5402（既有 dev 入口/避让端口）；生产前后监听端口集合一致，无新增服务/端口。 | [services.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/production-before/services.txt>)、[production-after](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/production-after/snapshot.json>) |
| 数据前后对照 | PASS：生产 before→after：docs 6548→6548、chunks 153203→153207（后台入库/重编译持续）、BM25 153186→153207 且 04:49:11 重建后与 chunks 对齐、节点/边/知识页/kbx 计数/渠道/服务/端口均不变；dev before→after 所有探针计数完全一致。 | [production-before](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/production-before/snapshot.json>)、[production-after](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/production-after/snapshot.json>)、[dev-before](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/dev-before.json>)、[dev-after](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/dev-after.json>) |

## 当前数据完整性（生产只读为权威，dev 为数据副本）

| 项 | 生产 after | dev after | 说明 |
|---|---:|---:|---|
| 文档（docs） | 6548 | 6548 | completed 6509 / pending 39 / failed 0 |
| 知识块（chunks） | 153207 | 153158 | 生产为当前值；dev 为副本且未跑入库 |
| BM25 文档数 | 153207（04:49:11 重建） | 153027（23:27 构建） | 生产与 chunks 对齐；dev 副本 BM25 滞后 131，是副本快照时点差，搜索 `index_size` 与 BM25 文件一致、检索正常 |
| 图谱节点/边 | 31627 / 163153 | 31627 / 163153 | 与 graph.json、统计、星图一致 |
| 知识页 | 6952 | 6951 | 与 knowledge_pages 文件数一致 |
| 向量库 | documents.lance + 4 个 ext_*.lance | 同左 | 可读 |
| 技能 | 22（2.0 未部署） | 24（13 writing + 6 task + 5 domain） | dev 为 2.0 核心目录；生产未部署仍 22 |

## 缺陷与处理

- **S-507 已修（T6-1）**：`kb-next/tools/ui/audit.py` 的 docs 页标题期望改“文档管理”；技能选项先切“手动多选”再数 `#skList .sk-row[data-pick]`。真实 dev 定向 6 项、整轮 100 项均 `FAIL: 0`。页面、模板、样式未改；见 [ISSUES](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>)。
- **S-509（观测，已复核）**：首轮历史巡检在并发负载下 600x960/nebula 星图实时数据 21s 内未就绪；定向单跑与整轮复跑均 PASS（136/136），非产品/数据问题，未改代码；已登记 ISSUES。
- 本轮未发现 2.0 功能回归或数据丢失；未改产品代码（仅改上述巡检脚本与证据/文档）。

## 边界

- 测试环境：隔离 dev 18765（`kb-next-dev/kb-root` 数据副本，`LANGBOT_DATA_ROOT` 指到副本 `data/product`；`KB_KDOCS_HOME=/home/kevin` 仅读 WPS 授权；插件运行时用既有 5402 避让生产 5401）。收尾已 `kbp.sh down`，无 18765/5402 dev 监听。
- 生产未部署、未重启、未改数据：`kb-next` MainPID 863785、启动 2026-12-24 21:35:07、版本 1.6.6；四服务 active。`/api/version` 的 commit 随工作树 HEAD 变化，不代表生产已加载 2.0。
- T5 安装的外部测试包 `skill-creator`（主 dev 产品根）与 `find-skills`（T5-4 旁路 dev 根 `kb-next-dev/langbot-data`）已在本轮 dev 清理或保留为历史版本记录，不影响生产；证据文件未改。
- S-483（git 私有 ref 坏对象）仍在，按铁律未动 `.git`。
- 未改 A1–A8 主链路；未推送镜像、未打正式包、未改服务/端口/角色/表。

## 下一步

T6-1 验收闭环。下一步 **P6/T6-2 2.0 版本与文档收口**：按用户口径升 2.0.0、同步版本源、更新 CHANGELOG/HANDOFF/ISSUES/方案与手册状态；不推镜像、不打正式包。之后 T6-3 生产切换（按用户最新确认口径执行）与 T6-4 最终交付。
