# 第 14 步证据：会话、资料、文件迁移与上传/生成/下载闭环

日期：2026-12-19。真实 boot 均使用 `/tmp` 临时旧数据副本与临时产品数据根；
旧 `agent.db`/`data/agent_materials` 只作为只读输入，未写生产 `rag-stack`；
未打 fpk、未推镜像。证据不包含明文密钥。

## 复跑命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next

# 1) 真实 boot：迁移 sessions/materials（各跑两次验幂等）、V8 对照、旧会话只读、
#    上传 docx、生成文件、下载与重启持久化
.venv/bin/python tools/smoke_step14.py --json --out docs/evidence/step-14/smoke.json \
  > docs/evidence/step-14/smoke.log 2>&1

# 2) 第 14 步专项 + 文件/会话/Webchat/Host 工具/资料 artifact 回归
.venv/bin/python -m pytest tests/product/test_step14_legacy.py \
  tests/product/test_product_files.py tests/product/test_product_conversations.py \
  tests/product/test_webchat.py tests/product/test_host_tools.py \
  tests/kb_core/test_materials_artifacts.py -q > docs/evidence/step-14/step14-tests.txt 2>&1

# 3) 全量检查
./scripts/check.sh > docs/evidence/step-14/check.txt 2>&1

# 4) 手工在临时根复核 V8（smoke 也会自动执行并记录在 smoke.json 的 v8 块）
#    python scripts/migrate_legacy.py sessions/materials --legacy-root <临时旧根> \
#      --product-data-root <临时产品根> --json
#    python scripts/check_migration.py --legacy-root <临时旧根> \
#      --product-data-root <临时产品根> --json
```

## 结果（最终冻结）

- `smoke_step14.py`：**42/42 全 true**（`smoke.json`）；`migrate_legacy.py sessions`
  第一次 **247 会话/1577 消息**，第二次 `sessions_created=0/messages_created=0`；
  `imported.attachments=0` 且 `product_files` 记录数不变；`materials` 第一次
  **7 项/3 档案/7 artifact**，两次 `old_unchanged=true` 且索引记录数不变；
  `check_migration.py`（V8）PASS。
- 旧会话：`product_conversations` 247 条 `legacy=1, read_only=1, material_sid=旧 sid`，
  来源按旧 channel 映射（web/wechat/wecom/feishu，console/probe → legacy）；
  transcript 1577 条，角色 **user 492 / assistant 693 / tool 392** 与旧库一致；
  `content` 按 LangBot 4000 字规则截断，`content_json` 保留完整正文/tool_calls/
  tool_call_id/tokens；旧 `summaries` 32 条只进入会话 meta，不作为活动摘要。
- 附件：旧路径指向 `trim.openclaw` 根时按当前旧根 `data/agent/im_inbox/` 与
  `data/agent/attachments/` 的文件名回退找回 12 个文件（去重后 6 个 artifact）；
  1 个确实不存在的 `冒烟测试.txt` 在 transcript attachment_refs 中标 `missing=true`，
  并在迁移失败清单中报告，未丢弃；11 处消息附件引用全部可下载、sha256 对照通过。
- 资料：新索引在 `data/product/materials/<sid>/index.json`（含 `artifact_id`、
  `artifact://` 路径、chunks/enabled/名称/档案），旧 `data/agent_materials`
  19 文件/4084 字节 manifest 迁移前后一致；7 项资料文本 sha1 全部对照一致；3 份
  档案正文复制到新根并由 archive 索引指向；旧目录未被修改。
- 新文件链路：`/api/chat/upload` 接收 docx → `ProductFileService.put_bytes`
  内容寻址持久化 → `kb_core.materials` 索引 → Agent 资料上下文；`/api/chat/file`
  按 artifact_id 或兼容 path（必须是已登记 active 记录）下载。真实 Host 工具
  `doc_write` 生成文件后由 `HostToolLoader` 登记并 `persist` 字节，下载与重启后
  再下载均通过；对话助手收到 agent artifact 引用（transcript user attachments
  非空），真实 DeepSeek 回复 "收到"。
- 旧前端流程：不带 `session_id` 上传时返回 `session=null` + `draft_material_sid`
  （不建孤儿会话）；首条消息不带 `session_id` 时新建会话并把草稿资料
  `materials.move` 到该会话，真实 DeepSeek 完成；会话增量恰好 1 条。
- 兼容契约：会话输出 `channel`（旧会话用 meta 里的 `legacy_channel`，console/
  probe 仍可被旧前端隐藏）、epoch 秒 `created_at/updated_at/updated` 与 ISO 别名；
  消息 `created_at` 为 epoch 秒（另给 `created_at_iso`、`tokens`、`tool_calls`、
  `tool_call_id`）。
- 定向回归：**74 passed**（`step14-tests.txt`）；`tests/kb_core/test_doc_write_filename.py`
  同时覆盖本轮 check 偶发失败的既有 doc_write 日期剥离误判。
- `./scripts/check.sh` EXIT=0 = **662 passed + 54 passed**；`check_no_flask`
  与 `check_no_cloud` 通过。
- 重启：关闭并重新 boot 同一产品数据根后，会话历史、上传附件、生成文件下载与
  `product_files` 索引仍在。

## 交付物

- `scripts/migrate_legacy.py`：新增 `sessions` / `materials` 子命令（原有 `models` 保留）。
- `scripts/check_migration.py`：V8 只读对照检查。
- `src/langbot/pkg/product/files.py`：`put_bytes` / `read_bytes` / `find_by_slot` /
  内容寻址 `artifacts/` 持久化；`put_path(persist=True)` 保留字节。
- `src/langbot/pkg/product/webchat.py`：`/api/chat/upload`、`/api/chat/file`、
  旧会话只读保护、资料上下文注入、Agent 输入 Artifact 持久化。
- `src/langbot/pkg/product/conversations.py`：旧 API 兼容字段（`updated`、
  `created`、`tokens`、`tool_calls`、`tool_call_id`）。
- `src/kb_core/config.py`/`materials.py`：`KB_MATERIALS_DIR` 新资料根。
- `src/langbot/pkg/product/settings/__init__.py`：产品 `KB_MATERIALS_DIR` 默认指向
  `LANGBOT_DATA_ROOT/materials`。
- `src/langbot/pkg/provider/tools/loaders/host.py`、`writing.py`：生成文件登记时持久化字节。
- `tests/product/test_step14_legacy.py`、`tools/smoke_step14.py`。

## 边界与偏差

- 旧会话默认只读，不转成可续写；续写需用户另行批准并在后续单独迁移（手册 11.1）。
- 旧 `summaries` 不导入活动摘要，只存 `product_conversations.meta_json`。
- 图片/Office/PDF 上传：可解析文本的进入材料索引；图片与 `.doc/.ppt/.xls` 只登记
  artifact 并进入 Agent 附件通道，不加文本材料；**超过 10MB 的图片/旧 Office
  在上传时明确报错**，不返回“成功但对模型不可见”；可解析为文本的大文件仍可走
  materials 上下文。product-only 附件名会写入提示词，避免完全不可见。
- `KB_MATERIALS_DIR` 生产默认 `data/product/materials`，旧 `data/agent_materials`
  不迁移、不改写，作为回退点；`storage.use=local` 未改，Agent 输入附件通过
  `ArtifactService.create` + 同一事务清空 `expires_at` 持久化（不依赖
  `persistent_content` 分支）。
- 带旧绝对路径的附件只在迁移内部解析，不写入返回给前端的 `attachment_refs`；
  下载接口不接受任意绝对路径，只能按已登记 artifact_id 或 active 路径记录。
- 真实生产迁移仍未执行（按第 20 步切换窗口，需用户确认）；本步只在临时副本验证。
- 未打 fpk、未推镜像；旧知识维护 worker 仍由旧 cron 运行。

## 独立复核

`step14-verifier` 首轮只读复核给出 needs_revision（1 high / 3 medium / 3 low），
已按发现修复并提交：上传会话绑定与草稿采纳、旧前端 channel/epoch 时间戳、
迁移重跑复用旧 artifact、>10MB 不可解析附件明确报错、store 层只读、V8 摘要/
全文/附件表/重复记录覆盖、单附件失败不终止整批。复验结论见
`docs/evidence/step-14/review.md`。
