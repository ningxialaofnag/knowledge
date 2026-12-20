# 第 20 步 · G6 独立复核（第 2 轮，纠偏后）

- 复核者：g6-verifier（独立复核子会话，非实施者）
- 复核时间：2026-12-20 16:49–16:58 CST（只读；用户叫停期间暂停，16:36 继续后完成）
- 复核对象：`/vol2/@appdata/trim.knowledgehub/kb-next`，HEAD `9d6209c`（代码 `27bb599`、`a69eb60`、`4105190`；文档 `b3133fb`、`9d6209c`）
- 依据：方案 v1.2 §8.3；开发手册 v1.2 §0.5 M11/M15、§11.4、§11.5、§14.2；施工计划 v1.18 §0/§4/§6/§7
- 复核范围：G6 纠偏后的 R1/R2、F1–F7、全量测试、生产状态、部署模板一致性、UI，以及 S-386 附件主链
- 结论：**pass**（本轮独立复核）

## 1. 结论

**verdict：pass。** blocker 0 / high 0 / medium 0 / low 0。

逐项结论：

| 项 | 结论 | 说明 |
|---|---|---|
| R1 S-387 本地 Whisper | 已清理，R1 关闭 | 代码/依赖/`KB_ASR_*` 无残留；模型目录 464M 未接入、保留待用户授权 |
| R2 S-386 微信文件修复 | 分类纠偏成立，不构成越界 blocker | 手册 §11.4 明确入站 FILE 修复为第 15 步必需项；主链经 ArtifactService |
| F1 语音失败提示 | 随 R1 失效，不实现 | 无语音转写需求，不再作为缺陷 |
| F2 模板漂移 | 已关闭 | 线上/仓库 unit `diff=0`，仅保留 `KB_AGENT_IM_INBOX` |
| F3 Provider Key 字段 | 已关闭 | 生产 API `api_keys_set:true`、静态 JS 已对齐、契约测试在 check 内 |
| F4 文档过期 | 已关闭 | HANDOFF 当前状态与计划 v1.18 表头已改为切换后事实 |
| F5 cron 计数 | 已关闭 | 22 条动作行 = 18 条 rag-stack 脚本行 + 4 条 kb-next 行；21→22 与备份核对一致 |
| F6 损坏 Office | 已关闭 | text/native 均包装为 `ArtifactError('artifact_office_unreadable', 422)`，含参数化测试 |
| F7 回退 runbook | 已关闭 | A–G 可执行段与校验点齐全，引用备份/脚本存在；E/F 明示未演练 |

## 2. R2/S-386 复核（独立核对，不采信单方结论）

### 2.1 文档依据

- 开发手册 §11.4（约 1317 行）写明 `openclaw_weixin` 入站 `FILE` 目前转占位文本、是“**已知缺口（必须在第 15 步修）**”，要求下载 CDN media、产出 `File`/附件引用并覆盖文件入站/出站、超限、失败降级。
- 施工计划 v1.18 第 15 步同样写“**补齐入站文件**”与验收“V9：微信文本/图片/文件”。
- 因此把 S-386（微信入站文件/附件读取修复）整体记为“越界 blocker”与 v1.2 文档不符；`REVIEW-CORRECTION.md` 的纠偏成立，原 `review-g6.md` 保留不改的处理正确。

### 2.2 实现主链

1. `openclaw_weixin.py` 下载入站 FILE/图片媒体，并构造 `platform_message.File`；`fb219a8` 另外增加 `_save_inbox_file`，在配置 `KB_AGENT_IM_INBOX` 时把同一份字节写入旧 `doc_read` 可读的收件箱目录。文件名经 basename + 白名单清洗 + 时间戳/随机前缀，目录 0700、文件 0600。
2. `workflow.py` 的 `_externalize_message_chain` 外置内联媒体；Agent 通过 `langbot_read_input_attachment` 读取。
3. `src/langbot/pkg/agent/runner/host_services.py` 在渲染输入附件时调用 `ArtifactService.create_run_input`，附件字节进入 ArtifactService；`read_artifact_content` 支持 docx/pptx/xlsx 文本提取。
4. `im_inbox` 文件是旧 `doc_read` 按文件名查找的兼容副本，不是附件身份的第二真值；附件身份仍以 ArtifactService 的 `artifacts` 记录为准。

### 2.3 生产实证（只读）

```text
artifacts:
id            art_7ff4b666a7d2462f9d48d94f859f50cc
owner_type    run
owner_id      37397ff6-042a-4475-b191-c3d26bc3da1b
name          古典吉他智能谱务系统-整改手册.docx
size          34036
digest        aea2471c74d97d7ce8d400c1c46d88e3f2a3bd360d2cfae9f03a030bb2d155ec
created_at    2026-12-20 07:52:11
```

- `im_inbox` 中同名副本 34036 字节，sha256 与 artifact digest 一致。
- 独立用 `read_artifact_content` 读取该 docx：`mode='text'` 与 `mode='native'` 均为 **total_chars=5581**、`truncated=False`，与证据一致。
- 结论：S-386 属计划内必需项，实现主链正确；`im_inbox` 作为已记录的兼容副本可接受，不构成第二附件存储身份。

## 3. R1/S-387 清理复核

- `src/langbot/pkg/product/voice.py`、`tests/product/test_voice.py` 均不存在。
- 对 `src/ deploy/ pyproject.toml tests/ scripts/` 检索 `ProductVoiceService|KB_ASR|faster-whisper|faster_whisper|merge_voice_transcript|product_voice`：**无匹配**。（上游 `src/langbot/pkg/utils/audio.py` 自带的 `pilk` 可选引用来自第 2 步导入的上游代码 `e0b78a9`，不是 S-387 新增；`pilk` 已从本项目依赖移除。）
- `pyproject.toml`/`uv.lock` 无 `faster-whisper`、`pilk`、`ctranslate2`、`av`；`.venv` 中 `importlib.util.find_spec` 对 `faster_whisper`/`pilk`/`ctranslate2`/`av` 均为 False。
- 生产 unit 环境变量只剩 `KB_AGENT_IM_INBOX`，无 `KB_ASR_*`；线上与仓库模板 `diff -u` = 0。
- 模型目录实际位于 `/vol2/@appdata/trim.knowledgehub/models/asr/faster-whisper-small`（**464M**，不在 `kb-next` 仓库内）；无代码/配置引用、无打开句柄，符合“未接入、未删除、删除待用户授权”。
- 未测试 ASR（按要求）。

## 4. F2–F7 复核

| ID | 独立核对结果 |
|---|---|
| F2 | `diff -u deploy/systemd/kb-next.service /etc/systemd/system/kb-next.service` = 0；unit 只有 `KB_AGENT_IM_INBOX=/vol2/@appdata/trim.knowledgehub/rag-stack/data/product/im_inbox`，无 `KB_ASR_*` |
| F3 | `/api/product/settings/models/providers` 返回 `api_keys_set:true, api_key_count:1`；生产 `/static/ui-v2/settings-agent.js` 200 且含 `api_keys_set`；`test_step17_settings.py` 契约断言存在并通过；`ui-provider-key-check.json` 浏览器证据显示“Key 已设置” |
| F4 | `HANDOFF.md` 当前状态为“第 20 步生产切换完成、G6 纠偏中”；施工计划 v1.18 表头与第 20 步行已为切换后事实，不再写“待扫码/回退演练” |
| F5 | `/etc/cron.d/trim-kb` 22 条动作行；18 条执行 rag-stack 脚本 + 4 条 kb-next（health_guard、doctor、产品备份、restart_app）。与切换备份对比，旧 rag-stack 行未改。注：字面 `grep -c rag-stack` 为 19，多出的是 kb-next 产品备份行以 `rag-stack/data/product` 为源；“18 条旧 rag-stack 行”按执行脚本口径成立 |
| F6 | `artifact_reader.py` 的 `mode='native'` Office 分支已与 text 分支一致包装 `ArtifactError('artifact_office_unreadable', 422)`；`test_corrupt_office_uses_artifact_error` 对 `text/native` 参数化 |
| F7 | `ROLLBACK.md` A–G 含回退前检查、停新启旧、校验、恢复新产品、知识索引 staging、长期入口/cron、渠道边界；引用的 `units-and-cron-20261220` 备份、`trim-kb.cron`、`trim-app-ctl.old`、`app-cmd-main.old`、old-data 归档 sha256 均存在；E/F 明确标注未演练 |

F1：随 S-387 清理失效，不再实现；符合计划口径。

## 5. 独立验证命令与结果

| 检查 | 结果 |
|---|---|
| `./scripts/check.sh`（独立复跑，2026-12-20 16:49） | **746 passed + 54 passed，EXIT=0**（输出 `/tmp/g6-r2-check.log`） |
| UI 巡检（`tools/ui/audit.py --url http://127.0.0.1:8765/ --quick --out /tmp/g6-r2-ui-audit`） | 3 档视口 × 20 页 = **60 项，`FAIL: 0`**，`pass=true, failures=[]`（`/tmp/g6-r2-ui-audit/audit.json`、`/tmp/g6-r2-ui.log`） |
| 生产健康 | `/healthz` `code=0, status=ok, knowledge_ready=true`；`/api/about` version `1.0.0-rc.1`、commit `9d6209c` |
| systemd | `kb-next`、`kb-next-gw` active/enabled；旧 `kb-app`/`kb-api`/`kb-gw` inactive/disabled |
| 监听端口 | 仅 `127.0.0.1:8765`；8766/8767 无监听 |
| 进程与代码一致性 | 当前 core PID 397895 启动于 16:42:57，晚于代码提交 `27bb599`（16:40:05）、`a69eb60`/`4105190`（16:42:52）；其后的 `b3133fb`/`9d6209c` 仅文档/证据，无运行代码改动 |
| 飞牛网关 socket | `/app/trim.knowledgehub/api/about` 200、`/writing` 200（16:55 实测）；`appcenter-cli status` = `running` |
| 微信渠道 | `/api/product/settings/channels`：`openclaw-weixin` status `running`，polling=true，token_set=true；白名单 1 人；旧桥 `reachable:false` |
| 旧 worker | `/vol2/@appdata/trim.knowledgehub/rag-stack/logs/.conv_sync.heartbeat` 16:55 持续更新；旧 cron 未改 |
| 暂缓路由 | `/api/upload`、`/api/fs/*`、`/api/ingest/trigger`、`/api/inbox`、`/api/dirsync`、`/api/graph/node`、`/admin/`、`/api/v1/`、`/mcp` GET/POST 均 404 |

## 6. Findings

| ID | 严重度 | 问题 | 必须修复 |
|---|---|---|---|
| — | — | 未发现 blocker / high / medium / low 问题 | — |

非阻塞观察（不计为 finding）：

- 施工计划 §1 “环境准备（已就绪）”仍保留第 2–5 步当时的历史描述“现网运行版本 0.0.109…生产 profile 未启用”。结合该行后半句“kb-next 已处于第 5 步通过状态”可判断为历史条目；如要彻底避免误读，可加“当时”限定。
- F5 的“18 条 rag-stack 行”按“执行 rag-stack 脚本的旧任务”口径成立；若后续以字面 `grep -c rag-stack` 复核会得到 19（含 kb-next 产品备份的源路径），可在文档中补一句筛选口径。

## 7. 未验证 / 边界

- 用户真实微信重发 Word 的端到端复验未由复核者执行（需要用户发消息）。
- 另一台电脑经飞牛入口实测未由复核者执行；用户本轮反馈的“现在打开不了”按 lead 指示作为独立入口问题另查。本机只读核对：网关 unix socket `/api/about` 与 `/writing` 均 200、appcenter 为 running。
- 用户最终确认、正式 `1.0.0` 发布号与是否打 fpk 属于用户决策，不在复核范围。
- 以上不改变本轮对 G6 纠偏范围给出的 **pass** 结论；人工验收项按手册继续单独记录。

## 8. 复核操作说明

- 本轮只新增本文件；未改实现代码、测试数据、既有证据或服务配置。
- 独立测试输出与 UI 审计输出均在 `/tmp`（`/tmp/g6-r2-check.log`、`/tmp/g6-r2-ui-audit/`、`/tmp/g6-r2-ui.log`），未写入仓库。
