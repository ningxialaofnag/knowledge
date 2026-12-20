# 第 13 步独立复核记录

复核人：`step13-verifier`（只读；未改文件）
复核对象：第 13 步施工快照 `e762a2d`，修复快照 `c259d96`、`b30f818`。
结论：**verdict = pass**（无 blocker/high/medium；施工快照发现 7 项 low，全部关闭；
修复后复核确认 7 项关闭，并又提示 2 项非阻塞残余 low，已在 `b30f818` 关闭）。

## 独立复跑

| 命令 | 结果 |
|---|---|
| `tools/smoke_step13.py --json` | `pass=true`，施工快照 **29/29**；修复后 **37/37**；真实 DeepSeek 非空（约 1.0–1.2s） |
| `pytest tests/product/test_step13_models.py tests/product/test_step12b_settings.py -q` | 施工 **16 passed**；修复后 **21 passed**（13 + 8） |
| `./scripts/check.sh` | 施工 **642+53 passed**；修复后 **647+53 passed**；exit 0 |
| 临时旧配置副本迁移（不打印 Key） | stdout/stderr 无明文 Key；DB 中 `wsec:v1:`；迁移两次幂等；JSON 模式 stdout 纯 JSON |
| 全仓库（含 evidence）明文 Key/旧密文扫描 | 0 命中 |
| 生产 `rag-stack` 与旧配置 | 未被修改（mtime/工作区未变） |

## 施工快照发现并关闭的 7 项 low

| # | 发现 | 关闭方式 | 证据 |
|---:|---|---|---|
| 1 | 已有同名 provider 时迁移不校验密钥却固定报 `key_set:true`；未校验 requester/baseUrl | 已有 provider 读取真实密钥，缺失补写，支持 `--force-key`；校验/更新 requester/baseUrl；输出 `key_set`/`key_matches_legacy`/`updated` | `smoke_step13` 37 项之一；`migrate_legacy.py` |
| 2 | 旧配置模型取 `models[0]`，未优先合同模型 `deepseek-v4-flash` | 改优先 `deepseek-v4-flash`，不存在再按列表回退 | `test_migration_prefers_contract_model_over_old_order` |
| 3 | 写作本次覆盖重置 `fallbacks`/`reasoning` | 只替换 primary，保留并去重 fallback、保留 reasoning | `test_request_model_override_preserves_fallbacks_and_reasoning`、`test_writing_role_model_override_is_request_scoped` |
| 4 | `writing.run` 把请求 `model_uuid` 当写作覆盖；webchat 对写作请求也写会话模型 | run 只认 `writing_model_uuid`；webchat 仅 `route.kind=='chat'` 写会话模型 | `test_writing_run_ignores_chat_model_uuid`、`test_writing_request_does_not_apply_chat_session_model` |
| 5 | 通用 pipeline 路径空 Agent 模型无工作区默认兜底 | `preproc._effective_primary_uuid` 空/`__none__` 取工作区默认，显式模型不动 | `test_pipeline_empty_agent_falls_back_to_workspace_default` |
| 6 | `get_llm_model(include_secret=True)` 的 provider 密钥仍为 `wsec:v1:` 密文 | LLM 单条/列表及 embedding/rerank/asr/tts 单条 include_secret 分支统一解密 | `smoke_step13` `model_service_secret_read_decrypts`；代码对称检查 |
| 7 | `migrate_legacy.py --json` stdout 混 LangBot 日志 | JSON 模式启动期间把 stdout 定向 stderr，只向原 stdout 打 JSON | smoke 以严格 `json.loads(stdout)` 解析成功 |

## 修复后复核仍提示的 2 项非阻塞 low（亦已关闭）

- `src/langbot/pkg/api/http/service/model.py` 的 embedding/rerank/asr/tts 单条 `get_xxx_model(include_secret=True)` 未解密 provider 密钥：`b30f818` 已统一解密；当前无消费方读取这些字段的情况也一并消除。
- `scripts/migrate_legacy.py` 非 JSON 输出固定“key已设置”：`b30f818` 改为显示“与旧配置一致 / 已设置但与旧配置不同”，不同时 stderr 告警并提示 `--force-key`；JSON 模式字段保持。
- 另：`tools/smoke_step13.py --json` stdout 混启动日志，`b30f818` 也已改为日志走 stderr、stdout 纯 JSON。

## 未覆盖/边界

- 本步未执行生产 `rag-stack` 的真实模型迁移/旧 worker 投影切换（需第 20 步切换窗口与用户确认）；临时副本已覆盖同一命令与幂等。
- 模型设置**页面**与系统设置六节按 WBS 在第 17A 步；本步交付后端 API 并在真实 LangBot core boot 验证。
- 不使用云网关；`space.disable_models_service=true`、无 space/cloud provider。
