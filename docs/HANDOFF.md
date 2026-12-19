# 知识中枢 · kb-next 交接单

更新时间：**2026-12-20 00:25**（产品版本 0.1.0-dev.1；第 14 步通过；独立复核 pass；标签 `handoff-lead-20261220-0023`）

## 当前状态

- **第 14 步（会话、资料、文件迁移）通过**：`scripts/migrate_legacy.py sessions/materials` 只读导入旧数据；旧 DB/旧资料未改。`data/product/legacy/agent.db.snapshot` 为一致性快照。
- **旧会话**：`product_conversations` 247 条（`legacy=1/read_only=1/material_sid=旧 sid`），`transcript` 1577 条；角色 **user 492 / assistant 693 / tool 392**；`content` 按 LangBot 4000 字截断，`content_json` 保留完整正文/tool_calls/tokens；旧 `summaries` 32 条只进 meta，不作活动摘要。旧会话列表/历史可读，stream/upload/store 写入口都拒绝写入；旧会话先判只读再 touch。
- **旧资料/附件**：旧 `data/agent_materials` 7 项（含档案 3 项）迁到 `data/product/materials` 新索引，artifact 字节落 `data/product/artifacts/` 并登记 `product_files/index.json`；旧目录 manifest 迁移前后一致。旧附件 13 条中 12 条按旧根文件名回退找回（去重 6 个 artifact），11 处消息附件引用全部可下载；1 个确实缺失的 `冒烟测试.txt` 标 `missing=true` 并入失败清单，未丢弃。
- **新文件链路**：`/api/chat/upload`（30MB 上限；文本/Office/PDF 解析后进 materials，图片/旧 Office 走 Agent Artifact）→ `ProductFileService.put_bytes` 内容寻址 → `kb_core.materials`；`/api/chat/file` 按 artifact_id 或已登记 active path 下载，Agent artifact 回退 `ArtifactService.read`；真实 `doc_write` 生成文件由 `HostToolLoader` 登记并持久化字节，重启后仍可下载。
- **旧前端兼容**：会话输出 `channel`（旧会话取 `meta.legacy_channel`，console/probe 可继续隐藏）与 epoch 秒 `created_at/updated_at/updated`（另给 `*_iso`）；消息 `created_at` 为 epoch 秒并带 `created_at_iso/tokens/tool_calls/tool_call_id`。无 session_id 上传返回 `session=null + draft_material_sid`，首条消息建会话后 `materials.move` 搬草稿，不产生孤儿会话。
- **数据根**：产品 `KB_MATERIALS_DIR=$LANGBOT_DATA_ROOT/materials`；旧 `data/agent_materials` 只读迁移输入/回退点；`storage.use=local` 未改，Agent 输入附件用 `ArtifactService.create` + 同事务清空 `expires_at` 持久化。字段归属见 `docs/FIELD-OWNERSHIP.md` 4.1 新增条目。
- **模型/写作前序**：第 13 步模型体系（`knowledgehub-deepseek` + `deepseek-v4-flash`、默认/备用、会话与写作覆盖、模型桥、密钥 `wsec:v1:` 密文、旧 worker 投影）保持通过，本步未回归。
- **验证**：`smoke_step14.py` **42/42**（临时旧数据副本 + 临时产品根；会话/资料各跑两次验幂等；真实 DeepSeek；上传/旧前端草稿采纳/生成/下载/重启；V8）；定向 **74 passed**；`./scripts/check.sh` EXIT=0 = **662 passed + 54 passed**（ruff/compileall、`check_no_flask` 69 文件、`check_no_cloud` 1159 文件）；未写生产 `rag-stack`、未打 fpk、未推镜像。
- **独立复核**：`step14-verifier` 首轮对 95610b6 给出 **needs_revision**（1 high/3 medium/3 low）；3b006d6、9a3ce45 修复后第 2 轮 **pass**；4 项 low 在 79a42fe 关闭，d79991e 再关闭草稿签发残差 low；最终证据见 `docs/evidence/step-14/review.md`。

## 本步交付（第 14 步）

| 项 | 结果 |
|---|---|
| 迁移 | `scripts/migrate_legacy.py sessions`（agent.db 快照、legacy/read_only、transcript、summaries→meta、附件 artifact/缺失清单）、`materials`（新索引/档案/字节、失败清单）；`models` 保留。 |
| V8 | `scripts/check_migration.py`：247/1577 逐会话对照、摘要全文、content_json 全文、附件表 12/1、资料 7/7 字节与 sha、旧目录 manifest、重复迁移记录 0。 |
| 文件存储 | `ProductFileService.put_bytes/read_bytes/find_any_by_slot` + `artifacts/`；`put_path(persist=True)`；生成文件登记持久化。 |
| 会话/兼容 | `conversations.py` 旧前端 channel/epoch 字段；store 层只读保护；`KB_MATERIALS_DIR`。 |
| 上传/下载 | `webchat.py` `/api/chat/upload`、`/api/chat/file`、draft 上传/首条消息采纳、资料上下文与附件提示、Agent Artifact 持久化、下载回退 ArtifactService。 |
| 测试/证据 | `tests/product/test_step14_legacy.py`（新增）、`tools/smoke_step14.py`、`docs/evidence/step-14/`（smoke.json/log、check.txt、step14-tests.txt、review.md）。 |

## 本步实测修掉的缺陷

- **S-289**：上传 docx 临时文件落在 `/tmp`，`doc_read` 可读根拒绝导致解析失败 → 临时文件改放 `KB_OUTPUT_ROOT` 并清理。
- **S-290**：`storage.use=local` 下 `create_legacy_upload` 不返回 artifact → 用 `ArtifactService.create` 并清空 expires_at。
- **S-291**：旧附件路径指向 `trim.openclaw` 根全缺 → 按当前旧根文件名回退，12/13 找回，1 个缺失入清单。
- **S-292**：旧会话 stream 先 touch 再判只读 → 只读判断前移，旧会话 updated_at/title 不变。
- **S-293**：上传的产品 artifact 与 Agent artifact 两个 id，历史附件下载 404 → 先建 Agent Artifact 并复用同一 id，下载加 ArtifactService 回退。
- **S-294–S-300（复核 H1/M1/M2/M3/L1/L2/L3）**：上传孤儿会话、旧前端 channel/epoch 契约、迁移重跑重复 artifact、>10MB 不可解析附件不可见、store 层只读、V8 覆盖与失败清单、单附件异常中止整批；均已修复并补测试/检查。

## 当前已知 / 偏差

- 用户壳 `main.py` 仍是第 4 步最小开发核心；页面（`/agent`、资料区、设置六节、`/writing`）与飞牛入口按 WBS 在第 16/17 步接线并经另机验收。
- 生产 `rag-stack` 的模型/会话/资料真实迁移尚未执行；本步在临时副本验证命令、幂等与旧数据不变。**第 20 步切换窗口**执行生产迁移，需用户确认；旧知识维护 worker 继续由旧 cron 运行。
- 旧会话默认只读、不可续写；续写需用户明确批准后另行迁移（手册 11.1）。
- >10MB 的图片/旧 Office 上传明确报错（不假装成功）；<=10MB 图片/旧 Office 只走 Agent 附件通道、不解析文本；可解析为文本的大文件走 materials 上下文。
- 第 14 步沿用 `src/kb_core/**` 同进程知识服务、26 个 Host 工具与 LangBot 许可署名；未打 fpk、未推镜像。
- 第 15 步需按手册 11.4 处理旧 Node 微信桥与 LangBot `openclaw_weixin` 单轮询者切换；本步未触碰旧通道登录态。

## 下一步

**第 15 步：微信渠道接入（单轮询者）** —— 按手册 11.4：旧 `data/agent/channel/wechat/auth/token.json` 映射到 LangBot bot 配置；补 `openclaw_weixin` 入站文件/图片下载与降级、出站 File、超限/token 过期测试；入站白名单；同一 iLink 账号只允许一个轮询者（无测试号时与用户约短切换窗口并保留回退）。第 13/14 步的模型、会话、资料与文件链路继续作为前提，不回归。
