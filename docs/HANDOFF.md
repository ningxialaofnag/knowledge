# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 23:35**（产品版本 0.1.0-dev.1；第 13 步通过，独立复核 pass；标签 `handoff-lead-20261219-2332`）

## 当前状态

- **第 13 步（模型体系）通过**：新增 `scripts/migrate_legacy.py models`，读取旧 `models.json`/`.models_secret`，在临时副本真实迁移并创建 `knowledgehub-deepseek` + `deepseek-v4-flash`，设工作区默认；两次执行幂等。新增 `ProductModelService`、`/api/product/settings/models/*` 与 `/api/chat/models`。
- **模型绑定**：迁移只填空默认对话助手和写作 Workflow 的 5 个角色模型选择器；已有显式模型不被覆盖。角色可分别配置不同模型；`writing_model_uuid` 只在本次写作 run 生效，存储图不变；`role_progress` 带角色模型 UUID。
- **覆盖口径**：普通对话会话级 `product_conversations.model_uuid` 生效（真实 chat SSE 已用第二个模型，provider 调用命中第二个 UUID）；`debug_agent` 的请求级 `model_uuid` 覆盖 primary 但保留 fallback；默认模型、对话助手、写作角色均不被会话选择写回。
- **备用模型**：坏主模型（`http://127.0.0.1:9/v1` 临时 provider）在本机拒绝连接后，真实回退到导入模型并得到非空回答；调用顺序为先坏后好。
- **模型桥**：`LangBotModelBridge` 把 `kb_core` 线程池里的同步调用投递回 LangBot 事件循环；`model_ref` 支持空（工作区默认）、UUID、名称、provider 别名；`thinking`/`reasoning_config` 映射推理档位，单次调用有超时、失败可重试；已由 `BuildAppStage` 注入 `kb_core.model_port`。真实 `deepseek-v4-flash` 经 `kb_core.model_port.chat` 返回非空（约 0.97s）。
- **旧 worker 投影联动**：provider/模型/默认模型写入后自动触发 `scripts/render_legacy_worker_cfg.py`；`models.json` 默认、`system.ai.model`、`apiKeyEnc` 与产品设置一致，4 个投影哈希/默认模型写入 `product_schema_meta`；空设置/解密失败保留上一份有效投影。
- **密钥**：`model_providers.api_keys` 以 `wsec:v1:`（实例 JWT secret + workspace UUID 的 HKDF/Fernet）密文存储；provider 服务、模型加载、旧 worker 投影透明解密；旧明文行兼容读取并在下次写入时转密文。smoke 直接读临时 SQLite 断言明文不在库中。
- **验证**：`smoke_step13.py` **37/37**（临时数据根 + 临时旧配置副本；真实 DeepSeek；迁移两次幂等；钩子重投影、provider/model HTTP API、`/api/chat/models`、空 Agent 默认、include_secret 解密）；`tests/product/test_step13_models.py` **13 passed**；与 12B 回归合计 **21 passed**；`./scripts/check.sh` EXIT=0 = **647 passed + 53 passed**（ruff/compileall、`check_no_flask` 69 文件、`check_no_cloud` 1159 文件）；未写生产 `rag-stack`、未打 fpk、未推镜像。
- **独立复核**：`step13-verifier` 对施工快照 e762a2d 给出 **verdict=pass**（无 blocker/high/medium，7 项 low）；7 项 low 在 c259d96 关闭，复核后残余 2 项 low 又在 b30f818 关闭，最终 pass；见 `docs/evidence/step-13/review.md`。

## 本步交付（第 13 步）

| 项 | 结果 |
|---|---|
| 迁移 | `scripts/migrate_legacy.py models`：旧密钥进程内解密、provider/模型幂等创建、默认模型、空选择器绑定、投影；输出无密钥。 |
| 模型服务/API | `src/langbot/pkg/product/models.py`、`settings/models_api.py`；provider/LLM/默认模型接口；列表不回显密钥；页面留第 17A 步。 |
| 模型桥 | `src/langbot/pkg/product/model_bridge.py`；注入 `kb_core.model_port`；同步桥、别名、推理档位、超时/重试。 |
| 覆盖 | 会话 `model_uuid`、请求级 primary 覆盖、写作本次统一模型；角色/系统不被写回。 |
| 旧 worker | 模型写入自动重投影；投影含产品库解密后的密钥（旧 `enc:v1:`）；哈希落库。 |
| 密钥 | `src/langbot/pkg/utils/workspace_secret.py`；`wsec:v1:` 密文，兼容旧明文。 |
| 测试/证据 | `tests/product/test_step13_models.py`（13）、`tools/smoke_step13.py`（37）；证据在 `docs/evidence/step-13/`（`smoke.json`、`models-tests.txt`、`check.txt`、`review.md`）。 |

## 本步实测修掉的缺陷

- **S-276**：缺模型迁移入口与模型写入后的投影联动。已交付 `migrate_legacy.py models` + `ProductModelSync.after_change` 服务钩子；空设置不覆盖旧投影。
- **S-277**：对话页 `model_uuid` 被丢弃、无工作区默认兜底、写作角色进度无模型标识。已实现会话级/请求级覆盖、默认兜底、`role_progress.model_uuid`。
- **S-278**：迁移前已创建的对话助手与写作角色模型为空。已用只填空选择器的绑定，迁移后助手和 5 个角色均指向导入模型。
- **S-279**：LangBot provider api_keys 明文存库。已加 `wsec:v1:` 字段加密与透明解密，投影先解密再重加密；旧明文行兼容。
- **S-280**：`kb_core.model_port` 无产品桥，推理档位未映射。已实现同步桥、超时/重试、`thinking`→LangBot reasoning 映射并在 boot 注入。
- **S-281–S-286（复核 7 项 low）**：迁移密钥状态误报/模型偏好、写作覆盖丢 fallback/reasoning、run 误收 chat model_uuid、webchat 写作写会话模型、通用管道空模型兜底、include_secret 模型读取密文、`--json` 混日志；已全部关闭并补测试。

## 当前已知 / 偏差

- 用户壳 `main.py` 仍是第 4 步最小开发核心；模型设置**页面**与六节接入按 WBS 在第 17A 步，本步的模型 API 在真实 LangBot core boot 上验证。**第 16/17 步必须把产品壳接线并经飞牛入口验证**。
- 生产 `rag-stack` 的模型迁移/旧 worker 投影真实切换尚未执行；本步用临时旧配置副本验证。**第 20 步切换窗口**执行生产迁移，需用户确认。旧知识维护 worker 继续由旧 cron 运行（手册 10.0）。
- 对话助手、渠道、流程与角色、插件与 Skill 四节的设置页/API 按 WBS 在第 15、17、18 步；本步只接模型节后端。模型列表对外不返回密钥，旧 `models.json` 不作为 UI 来源。
- 第 13 步已把默认对话助手和写作角色绑定到导入模型；后续用户改默认模型不会自动改角色/助手（符合手册的独立所有者口径）。
- 第 13 步沿用 `src/kb_core/**` 同进程知识服务、26 个 Host 工具与 LangBot 许可署名；未打 fpk、未推镜像。

## 下一步

**第 14 步：会话、资料、文件迁移** —— 按手册 11：`migrate_legacy.py sessions/materials` 只读导入旧 agent 会话/资料/附件，保留旧库/旧资料原样；新会话表/transcript/资料索引/文件 artifact；旧会话只读可在 UI 打开；计数与旧基线对照（247 sessions / 1577 messages）；Web 上传/生成/下载闭环。第 13 步的模型绑定与桥接继续作为后续步骤前提，不回归。
