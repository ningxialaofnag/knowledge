# 第 12 步（含 12B）证据：清退云、遥测、市场、白牌与字段归属/配置适配器

日期：2026-12-19。真实 boot 均使用 `/tmp` 临时数据根；知识根只读复用 step-4 dev
根；未写旧 `rag-stack` 生产数据、未打 fpk、未推镜像。

## 复跑命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next

# 1) 真实 LangBot boot：云/遥测/市场清退、旧路由 404、12B 设置 API 与生成物覆盖
.venv/bin/python tools/smoke_step12.py --json --out docs/evidence/step-12/runtime.json

# 2) 产品面 V2 路由检查
.venv/bin/python tools/check_routes.py > docs/evidence/step-12/check-routes.txt

# 3) 整棵 src/gateway 云/市场域名扫描
.venv/bin/python tools/check_no_cloud.py > docs/evidence/step-12/check-no-cloud.txt

# 4) 品牌/旧符号人工扫描（结果见 brand-scan.txt）
grep -RInE 'space\.langbot\.app|api\.langbot\.cloud|langbot\.app|cloud\.langbot\.app|langbot\.cloud' src gateway
grep -RInP '(?<!work)space_service|TelemetryManager|SurveyManager|MCPMount|RAGRuntimeService' src/langbot --include='*.py'

# 5) 全量检查
./scripts/check.sh > docs/evidence/step-12/check.txt 2>&1

# 6) 第 12/12B 专项测试
.venv/bin/python -m pytest tests/product/test_step12_retirement.py tests/product/test_step12b_settings.py -q \
  > docs/evidence/step-12/settings-tests.txt

# 6b) cwd 与 LANGBOT_DATA_ROOT 不同的数据根隔离 boot
.venv/bin/python tools/smoke_step12_data_root.py --json --out docs/evidence/step-12/data-root.json

# 7) 10 分钟真实 boot 出站观察（每 5 秒采样进程 TCP 连接 + 日志域名扫描）
.venv/bin/python tools/observe_step12_outbound.py --seconds 600 \
  --out docs/evidence/step-12/outbound.json > docs/evidence/step-12/outbound.log 2>&1
```

## 结果

| 证据 | 结果 |
|---|---|
| [runtime.json](runtime.json) | 真实 boot，**38/38** 全 true：`deployment=local`；telemetry/survey/space/cloud 对象均未构造；`/api/v1/*`、`/llms.txt`、`/mcp`、`/admin`、`/home/knowledge` 全 404；无云 provider、无市场/云操作；`space.url/models_gateway_api_url/oauth_authorize_url` 为空，遥测/更新/模型服务开关为 true，市场/运行期云上报关闭；无 `space-chat-completions` provider；26 个 Host 工具保留，`kb_search` 返回 3 条真实来源；settings schema 6 节/16 行/6 个允许键；policy 写 `run_timeout_seconds=1234`、`max_audit_rounds=1` 后下一次写作读取生效；手改 `config.yaml` 的 `api.host`/`space.disable_telemetry`/`plugin.enable_marketplace` 被重新生成覆盖；`generated_config_sha256`/`field_ownership_version` 已写 `product_schema_meta`。 |
| [check.txt](check.txt) | `./scripts/check.sh` exit 0：**634 passed + 53 passed**；ruff、compileall、`check_no_flask`（69 个 kb_core 文件）、`check_no_cloud`（1155 个 src/gateway 文件）全过。 |
| [check-routes.txt](check-routes.txt) | 产品入口（最小 `product.app`）13 条路由；无 `/api/v1`、`/mcp`、`/admin`、知识库入口；禁用路径均 404。 |
| [check-no-cloud.txt](check-no-cloud.txt) | 整棵 `src/` + `gateway/` 1155 个文本文件无 LangBot 云/市场域名；首屏无上游品牌。 |
| [brand-scan.txt](brand-scan.txt) | 云/市场域名 **0 行**；`TelemetryManager`/`SurveyManager`/`MCPMount`/`RAGRuntimeService`/独立 `space_service` **0 行**；`disable_telemetry` 仅 4 行（生成器安全默认 + 本地执行轨迹兼容判断 + 说明文字）。 |
| [data-root.json](data-root.json) | cwd 与 `LANGBOT_DATA_ROOT` 不同（模拟生产 cwd=rag-stack、数据根=rag-stack/data/product）真实 boot：`config.yaml`、`langbot.db`、`labels/instance_id.json`、`metadata/sensitive-words.json`、`logs/` 全部在数据根；旧 `base/data` 无 DB/实例 id/敏感词/日志。**10 项全 true**。 |
| [settings-tests.txt](settings-tests.txt) | 第 12/12B 专项 **15 passed**：清退模块存在性、本地部署、模板安全默认、六节/16 行字段契约、白名单/类型/范围拒绝、`product_settings` 单写入口、生成物手改覆盖与身份保留、旧 worker 投影往返/确定性哈希/手改覆盖/空设置拒绝。 |
| [outbound.json](outbound.json) / [outbound.log](outbound.log) | 10 分钟真实 boot 观察（见下节）；运行期采样进程 TCP 连接，日志逐条扫描 LangBot 云域名。 |
| [FIELD-OWNERSHIP.md](../../FIELD-OWNERSHIP.md) | 12B 字段归属、六个设置节、`product_settings` 白名单、生成物覆盖规则、旧 worker 投影与启动顺序。 |

## 10 分钟出站观察

最终观察使用冻结后的代码（2026-12-19 22:40–22:50），临时数据根、无插件/Box/模型配置；每 5 秒采样一次进程 TCP 连接，并捕获运行期日志逐条扫描 LangBot 云域名。

| 项 | 实测 |
|---|---|
| `seconds` / `samples` | 600 秒 / 120 次采样 |
| `deployment` | `local` |
| telemetry / survey / space | 全部 `None`（未构造） |
| `runtime_ops_enabled` | `false` |
| `non_loopback_peers` | `[]`（10 分钟无任何非回环 TCP 对端） |
| `loopback_peers` | `[]`（首次采样前服务尚未被访问；HTTP 监听 127.0.0.1:18899） |
| `log_domain_hits` | `[]`；`outbound.log` 中 `langbot.app`/`langbot.cloud`/`space.langbot` 等 0 行 |
| `outbound.log` | 0 个 `ERROR`；EXIT=0 |
| 说明 | 观察期间 `LITELLM_LOCAL_MODEL_COST_MAP=True` 已生效，未再访问 GitHub 成本表；模型调用（DeepSeek）是产品允许的出站，测试根未配置模型所以未触发。 |

## 验收项对照（12A + 12B / V2 + V2B）

- **云/Space/账号/市场/遥测/更新**：`pkg/cloud`、`pkg/survey`、外发 `TelemetryManager`/heartbeat、旧 `/api/v1` HTTP 控制组、`assistant_skill_catalog`、`marketplace_upgrade`、云端 requester 已删除；`Application`/`BuildAppStage` 不再构造 Space/Cloud/Survey/遥测；市场操作不注册；默认云模型 provider 不再播种；`/api/v1`、`/llms.txt`、`/mcp`、`/admin` 不注册。
- **白牌**：产品首屏/关于页使用“知识中枢”；`LICENSES/`、`UPSTREAM.md`、`/api/about` 保留 LangBot 许可署名；渠道 help_links/docs、AI 卡、邀请邮件、嵌入组件、登录横幅、OpenRouter 署名、模板 `cloud:`/Space 地址均已清理。
- **本地部署**：`LocalDeployment(mode=local, single workspace)` 替代云 bootstrap；`space.disable_*` 与市场/运行期上报安全默认；`box.backend=local`。
- **字段归属（V2B）**：`product_settings` 与 `product_schema_meta` 由迁移 `0075` 创建；只有 `ProductSettingsStore.write()` 写白名单表；`/api/product/settings/schema` 冻结六节/16 行/6 键；policy 只写 6 个键；未知键/非法值 400；`run_timeout_seconds`/`max_audit_rounds` 下次 run 生效。
- **生成物覆盖**：`config.yaml` 由 `LoadConfigStage` 启动前按模板+环境+安全默认重写，路径固定在 `$LANGBOT_DATA_ROOT`；手改被覆盖；实例身份字段保留；最终哈希写 `product_schema_meta`。
- **旧 worker 投影**：`scripts/render_legacy_worker_cfg.py` 读产品模型表，写旧 `models.json` + `system.json:ai.model`；密钥旧格式 `enc:v1:` 落盘（0600），不打印；哈希/默认模型写 `product_schema_meta`；空模型拒绝覆盖；手改投影被覆盖。
- **保留与登记**：本地执行轨迹 `pkg/execution_trace/**`（无网络）、旧 LangBot 助手后端与旧市场下载代码（无路由/操作，产品不启用）、旧表/迁移、许可署名、SDK/上游参考副本，登记在 [BRAND-EXTERNAL-LIST.md](../../BRAND-EXTERNAL-LIST.md) 第 9 节。
- **边界**：旧 `rag-stack` 0.0.109 生产未动；产品模型写服务/迁移在第 13 步；模型/对话/渠道/流程/扩展五节写 API 在第 13/15/17/18 步；用户壳迁移在第 16 步；未打 fpk、未推镜像。

## 独立复核

待 `step12-verifier` 复核；结论与关闭项见 [review.md](review.md)。
