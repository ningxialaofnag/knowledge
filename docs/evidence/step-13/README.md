# 第 13 步证据：模型体系（DeepSeek 导入、覆盖口径、模型桥与旧 worker 投影）

日期：2026-12-19。真实 boot 均使用 `/tmp` 临时数据根 + 临时旧配置副本；
旧 `models.json`/`.models_secret`/`system.json` 只在临时副本中复制，未写生产
`rag-stack`；未打 fpk、未推镜像。证据不包含明文密钥。

## 复跑命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next

# 1) 真实 boot：迁移（执行两次验幂等）、默认/备用/角色/会话/写作覆盖、真实 DeepSeek、投影与密钥加密
.venv/bin/python tools/smoke_step13.py --json --out docs/evidence/step-13/smoke.json \
  > docs/evidence/step-13/smoke.log 2>&1

# 2) 第 13 步专项 + 第 12B 回归
.venv/bin/python -m pytest tests/product/test_step13_models.py tests/product/test_step12b_settings.py -q \
  > docs/evidence/step-13/models-tests.txt 2>&1

# 3) 全量检查
./scripts/check.sh > docs/evidence/step-13/check.txt 2>&1
```

## 结果（最终冻结）

- `smoke_step13.py`：**37/37 全 true**（`smoke.json`）；真实 `deepseek-v4-flash`
  调用非空；临时库迁移 **2 次幂等**，provider/model UUID 与投影哈希一致，默认
  模型未被二次迁移改回；`--json` 的 stdout 已是纯 JSON（smoke 严格 `json.loads`）。
- 专项：`test_step13_models.py` **13 passed**；与 12B 回归合计 **21 passed**。
- 全量：`./scripts/check.sh` EXIT=0 = **647 passed + 53 passed**；`check_no_flask`
  69 文件、`check_no_cloud` 1159 文件通过。
- 模型状态：`knowledgehub-deepseek` + `deepseek-v4-flash`=工作区默认；
  provider 密钥在 `model_providers.api_keys` 中以 `wsec:v1:` Fernet 密文存储
  （smoke 直接读临时 SQLite 断言明文不在库中），读取/投影时透明解密；旧明文
  行兼容读取，下次写入转为密文。
- 对话：会话 `model_uuid` 只写 `product_conversations.model_uuid`；真实 chat
  SSE 对同一会话用第二个模型，实际 provider 调用命中第二个 UUID，默认模型、
  对话助手和写作角色均未改。
- 备用：坏主模型（本机拒绝连接的临时 provider）调用失败后，真实回退到导入模型并
  产出非空回答；调用顺序记录为坏模型 → 正常模型。
- 写作：`draft` / `initial` 角色可配不同模型 UUID；普通运行保留各自角色模型；
  显式 `writing_model_uuid` 只影响本次 run（`_graph_for_run` 返回覆盖图，存储图
  不变）；`role_progress` 带角色模型 UUID。
- 旧 worker 投影：`models.json` 默认 `deepseek-v4-flash`、`system.ai.model`
  一致、`apiKeyEnc` 可被旧方案解密且与产品 provider 明文相同；4 个投影哈希/
  默认模型已在 `product_schema_meta`。模型/provider 写入后由服务钩子自动重投影
  （smoke 用临时模型改默认后核对 `system.ai.model`，再删除并恢复）；手工改投影会
  被下一次写入覆盖；空模型/解密失败拒绝覆盖。
- 无云网关：`space.disable_models_service=true`、`space_service=None`、无
  space/cloud provider。

## 交付物

- `scripts/migrate_legacy.py models`
- `src/langbot/pkg/product/model_bridge.py`（kb_core 同步端口 → LangBot 事件循环）
- `src/langbot/pkg/product/models.py`（provider/模型服务、迁移绑定、投影钩子）
- `src/langbot/pkg/product/settings/models_api.py`（`/api/product/settings/models/*`）
- `src/langbot/pkg/product/webchat.py` 会话模型选择与 `/api/chat/models`
- `src/langbot/pkg/api/http/service/agent.py` 请求级模型覆盖与空模型默认兜底
- `src/langbot/pkg/product/writing.py` 角色模型绑定/本次覆盖/进度模型标识
- `src/langbot/pkg/utils/workspace_secret.py` provider 密钥加密
- `src/langbot/pkg/product/settings/legacy_projection.py` 解密产品密钥后重投影
- `tests/product/test_step13_models.py`、`tools/smoke_step13.py`

## 边界

- 产品壳 `main.py` 仍是第 4 步最小核心；模型设置 **页面** 与系统设置六节接线按
  WBS 在第 17A 步做，本步交付其后端 API 与真实 core boot 证据。
- 通用管道（非 Web debug）空 Agent 模型选择器也已补工作区默认兜底
  （`pipeline/preproc/preproc.py`），避免第 15 步渠道/流水线接入时断链。
- 生产 `rag-stack` 的旧 worker 投影尚未真实切换；本步在临时副本验证命令与幂等，
  实际生产迁移按第 20 步切换窗口执行（需用户确认）。
- 旧知识维护 worker 继续由旧 cron 运行（手册 10.0 范围边界）。

## 独立复核

`step13-verifier` 对施工快照 e762a2d 只读复核 **verdict=pass**（无 blocker/high/
medium，7 项 low）；7 项 low 已在 c259d96 收尾关闭；复核又提示 2 项非阻塞残余 low，
已在 b30f818 关闭；最终 pass，见 `docs/evidence/step-13/review.md`。
