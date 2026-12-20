# 第 14 步独立复核记录

复核者：`step14-verifier`（只读，未改仓库文件、未写生产 `rag-stack`）。验证均在
`/tmp` 临时旧数据副本与临时产品根执行。

## 第 1 轮：95610b6 → needs_revision

结论：**needs_revision**，blocker 0 / high 1 / medium 3 / low 3。

| 编号 | 严重度 | 发现 | 关闭提交 |
|---|---|---|---|
| H1 | high | `upload_attachment` 未把显式 `session_id` 传给 `ensure`；无会话时先建 UUID 会话，旧前端首条消息再建会话，资料留在孤儿会话。 | 9a3ce45 |
| M1 | medium | 旧前端需要 `channel` 与 epoch 秒 `created_at/updated_at`；新序列化为 ISO、缺 channel。 | 9a3ce45 |
| M2 | medium | 迁移去重只看 active；sessions 重跑反复新建附件 artifact（6→10→14）。 | 9a3ce45 |
| M3 | medium | 上传上限 30MB、Agent Artifact 上限 10MB；>10MB 图片/旧 Office 返回成功但对模型不可见；product-only 不提示文件名。 | 9a3ce45 |
| L1 | low | store 层 `touch`/`append_message` 未判只读。 | 9a3ce45 |
| L2 | low | V8 未逐条核对摘要/meta、content_json 全文、attachments 表；material sid 全量集合比较会误报；失败项未列出。 | 9a3ce45 |
| L3 | low | 旧附件 >30MB 异常会中止 sessions 整批迁移。 | 9a3ce45 |

另在复核前已由施工方发现并修复：上传产品 artifact 与 Agent artifact 两个 id
导致历史附件下载 404（3b006d6）。

## 第 2 轮：9a3ce45 → pass

结论：**pass**，blocker 0 / high 0 / medium 0 / low 4。原有 7 项核心修复均实测通过：
smoke **42/42**、定向 **72 passed**、`check.sh` **660 passed + 53 passed**；
sessions 重跑 3 次 product_files 记录 6→6→6、第 2 次起 `imported.attachments=0`；
materials 重跑 13→13；V8 `ok=true, failures=0, duplicate_slots=0`。

剩余 4 项 low：

- **low-1**：草稿附件文件记录不随会话迁移、空草稿目录残留 → 79a42fe 用
  `rebind_conversation` 重绑并清理草稿目录。
- **low-2**：旧 product-only 记录重传不补建 Agent artifact → 79a42fe 补建并回填
  `agent_artifact_id`。
- **low-3**：客户端传入 `draft_material_sid` 只校验格式，未验签发 → 79a42fe 加
  regex 校验；d79991e 进一步写入 `_drafts/<draft>.json` 签发标记，adopt 只认
  已登记草稿（同格式伪造 id 被忽略）。
- **low-4**：附件 `size` 非数字在 try 外转换会中止整批 → 79a42fe 改
  `_safe_int` 并覆盖单测。

## 第 3 轮：79a42fe 低风险残差复核 → pass

结论：**pass**，blocker 0 / high 0 / medium 0 / low 1（仅 low-3 的“格式校验但未
签发登记”残差）。4 项 low 主体修复均实测生效（定向 74 passed；草稿转正后目录
清理且 file.conversation_id 改绑；product-only 重传补建 Agent artifact；
s_other/archive 被拒绝；非数字 size 不抛错）。该 residual low 已在 d79991e 关闭：
草稿签发标记只由上传接口写，adopt 需要标记存在并在转正后删除。

复核机当时遇到 DeepSeek 端点临时失败（3 次 smoke 均 38/42，4 项真实 LLM 检查
失败，SSE 为 runner.llm_error），与代码改动无关；端点恢复后施工方复跑
smoke **42/42**，最终冻结证据在 `smoke.json`。

## 最终验证（施工方复跑，d79991e）

- `tools/smoke_step14.py`：**42/42**（`smoke.json`）。
- 定向：**74 passed**（`step14-tests.txt`）。
- `./scripts/check.sh`：EXIT=0 = **662 passed + 54 passed**（`check.txt`）。
- V8：247/1577、摘要 32 逐条一致、content_json 0 差异、附件表 12 解析/1 声明缺失、
  消息附件 11/11 可读、资料 7/7、重复迁移记录 0。
- 复核期间发现并修复既有 check 偶发失败：`doc_write` 的 8 位日期剥离会误删全数字
  随机后缀（9f11ae7）；新增 `tests/kb_core/test_doc_write_filename.py`。

最终 verdict：**pass**（无 blocker/high/medium/low 阻塞）。
