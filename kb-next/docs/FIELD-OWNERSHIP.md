# 知识中枢 · 字段归属与配置适配器（12B 交付）

更新时间：**2026-12-24**；字段归属版本：**1.1.0**（T3-4 增加插件写作授权键，与对话挂接分开）（机器合同：
`src/langbot/pkg/product/settings/schema.py`；API：`GET /api/product/settings/schema`）。

本文是手册 4.3/4.9 与 12B 的落地说明。**字段级单一主**：同一个值只有一个所有者、
一个写入口；`product_settings` 之外的全局配置不偷偷复制。模型、Agent、Workflow、
渠道、插件/Skill 是 LangBot 实体，仍由 LangBot 表拥有；`config.yaml` 与旧 worker
的 `models.json`/`ai.model` 是生成物。

## 1. 六条设置节的数据契约

`/api/product/settings/schema` 的 `sections` 固定为下列六节。第 12B 步交付**合同 +
policy 写入口**；模型/对话助手/渠道/流程与角色/插件与 Skill 的写服务按 WBS 在第
13、17 步接入，接口路径见手册 4.8。设置页不得自造第二套字段。

| 顺序 | 节 id | 标题 | 所有者 | 本步状态 |
|---:|---|---|---|---|
| 1 | `models` | 模型 | LangBot `model_providers` / `llm_models` / workspace 默认 | 第 13 步后端写服务已交付；页面第 17A 步 |
| 2 | `chat` | 对话助手 | LangBot `agents`（chat） | 第 17 步已交付读写/测试；工具列表含可用插件 Tool |
| 3 | `channels` | 渠道 | LangBot bot/渠道表 | 第 15/17 步已交付 |
| 4 | `workflow` | 流程与角色 | LangBot `agents`（写作角色）/ Workflow 种子 / `product_settings` 高级项 | 第 17 步已交付固定五角色与高级项 |
| 5 | `extensions` | 插件与 Skill | LangBot 插件/Skill 表 + `product_settings` 写作授权 | 第 18 步已交付扩展中心（静态目录/Release/仓库/本地 .lbpkg、启停、卸载、挂接对话助手）；T3-4 增加写作授权（A3–A7） |
| 6 | `policy` | 权限与出站 | `product_settings` | **本步已交付** |

## 2. 字段归属矩阵（17 行）

| # | 字段/对象 | 唯一所有者 | 唯一写入口 | 运行期读方 | 生效 | 可写 |
|---:|---|---|---|---|---|---|
| 1 | LLM provider、base URL、密钥（密文存库） | LangBot `model_providers` | `/api/product/settings/models/providers` | Agent/Workflow/模型桥 | 立即或按服务提示重启 | 是 |
| 2 | LLM 模型、可用/星标/备用 | LangBot `llm_models` + workspace 默认 | `/api/product/settings/models/llm`、`/default` | 模型桥、Agent、对话/写作 | 立即 | 是 |
| 3 | 对话助手提示词/模型/工具/上下文/轮数/超时 | LangBot `agents`（chat） | `/api/product/settings/chat-agent` | 对话 Agent runner | 立即或下次 run | 是 |
| 4 | 写作角色提示词/模型/工具权限 | LangBot `agents`（角色） | `/api/product/settings/workflow` | 写作 Workflow | 下次 run | 是 |
| 5 | 固定写作骨架/步骤连接 | LangBot `workflows`/版本 | 仅安装/升级种子；设置页只读 | Workflow 引擎 | 重启/版本切换 | 否 |
| 6 | 渠道凭证、启停、状态 | LangBot 渠道/bot 表 | `/api/product/settings/channels` | 渠道适配器 | 按平台提示重启/立即 | 是 |
| 7 | 插件/Skill 安装、启用、版本 | LangBot 插件/Skill 表 | `/api/product/settings/extensions` | Plugin Runtime/Skill/Box | 立即或下次 run | 是 |
| 8 | 入站/出站白名单、产品开关 | `product_settings` | `/api/product/settings/policy` | 产品路由、渠道/出站 | 立即 | 是 |
| 9 | 产品名、运行超时、审改轮数 | `product_settings` | `/api/product/settings/policy`（仅白名单键） | 页面/Workflow/质量链 | 重启/下次 run | 是 |
| 10 | 知识维护/编译/同步调度 | `data/config/system.json`（旧 worker） | 既有知识设置页/`/api/config` | 旧 worker、kb_core 读取 | 按旧逻辑 | 沿用旧入口 |
| 11 | 旧 worker 的 LLM 配置 | 由 LangBot 模型设置生成 | `scripts/render_legacy_worker_cfg.py`（单向） | 旧 worker | 下一轮 worker | 否（生成） |
| 12 | LangBot `config.yaml` | 生成器 | 无用户入口；启动/设置变更时生成 | LangBot 启动 | 重启 | 否（生成） |
| 13 | 监听地址/端口/数据路径 | 环境变量/启动清单 | 部署层，不在设置页 | 进程/网关 | 重启 | 否 |
| 14 | 隐藏本地主体/工作区 | LangBot `users`/`workspaces` | 启动/恢复时自动维护 | 内部服务 | 启动 | 否 |
| 15 | 模型/Agent/Workflow 运行记录 | LangBot run/transcript 表 | 运行时写 | 审计/设置页只读 | 立即 | 否 |
| 16 | 会话/任务模型覆盖 | `product_conversations.model_uuid` / 本次 run metadata | 对话页（普通会话覆盖、写作本次统一模型） | Agent/Workflow | 当前会话/任务 | 是（实体） |
| 17 | 插件写作授权（A3–A7，与对话挂接分开） | `product_settings` | `/api/product/settings/extensions/plugins/<id>/attach`（`role=writing`） | 写作运行时/扩展中心 | 下次 run | 是（表） |

## 3. `product_settings` 白名单

表：`product_settings`（`key/value_json/updated_at/updated_by/description`）。
只有下列白名单键可写；其他键由 `ProductSettingsStore` 拒绝（HTTP 400
`unknown_setting`）。`value_json` 为 JSON；`null` 表示删除该行、恢复默认。

| key | 类型 | 默认 | 范围/约束 | 消费方 | 生效 |
|---|---|---|---|---|---|
| `outbound_allowlist_json` | object | `{}` | `{platform: [peer_id, ...]}` | 产品出站/渠道回复 | 立即 |
| `inbound_allowlist_json` | object | `{}` | `{platform: [sender_id, ...]}` | 产品路由/渠道入站 | 立即 |
| `feature_flags_json` | object | `{}` | 值为布尔 | 产品路由 | 立即 |
| `writing_tool_grants_json` | object | `{}` | `{插件 id: [工具名, ...]}`；仅扩展中心写作授权写 | 写作运行时/扩展中心 | 下次 run |
| `product_name` | string | `知识中枢` | 1..64 字符、不换行 | 页面/关于 | 重启 |
| `run_timeout_seconds` | integer | `3600` | 1..7200 | Workflow/写作运行器 | 下次 run |
| `max_audit_rounds` | integer | `2` | 1..2（固定写作骨架只有两轮） | 写作质量链 | 下次 run |

**禁止**：provider/密钥/模型/Agent/Workflow/渠道/插件/Skill 不进入本表；
知识维护/编译/同步调度继续由旧 `data/config/system.json` 拥有；端口/监听地址/
数据路径来自环境。系统默认模型不是本表字段，它是 LangBot 工作区默认模型。

写入口实现：`src/langbot/pkg/product/settings/store.py` 的
`ProductSettingsStore.write()`。静态测试断言：除该文件外，没有任何产品代码
读写 `ProductSetting` 实体表；API 与启动接线只通过存储服务。

## 4. 生成物与覆盖规则

### 4.1 `config.yaml`

- 路径：`$LANGBOT_DATA_ROOT/config.yaml`；产品库：`$LANGBOT_DATA_ROOT/langbot.db`。
- 生成器：`src/langbot/pkg/product/settings/generator.py`（由 `LoadConfigStage`
  在加载前调用；手动修改不会保留）。
- 输入：LangBot 模板 + 环境变量（`PRODUCT_HOST/PORT`、通用 `SECTION__KEY` 覆盖）+
  固定安全默认。
- 安全默认：`api.host=127.0.0.1`、`plugin.enable_marketplace=false`、
  `plugin.runtime_ops.enabled=false`、`space.url/models_gateway_api_url/oauth_authorize_url=''`、
  `space.disable_telemetry/disable_release_check/disable_models_service=true`、
  `space.execution_trace='off'`、`box.enabled=true/backend=local`、
  `skills.root=$LANGBOT_DATA_ROOT/skills`、`storage.use=local`、
  `database.sqlite.path=$LANGBOT_DATA_ROOT/langbot.db`。
- 保留：实例身份 `system.instance_id`、`system.recovery_key`、`system.jwt.secret`
  （生成器生成、不能每次重写丢失）；`system.edition` 不继承旧值，按模板/环境（community）生成，避免带入云端 edition。
- 不写入：`product_settings` 的白名单键（手册 4.3 禁止把产品开关/白名单/账号写进
  `config.yaml`）。产品域字段由调用方直接读 `ProductSettingsStore` / 同步读取。
- 哈希：`product_schema_meta.generated_config_sha256`（启动完成后记录最终文件
  哈希）；`field_ownership_version` 同步记录。
- 数据根隔离：`$LANGBOT_DATA_ROOT` 下同时创建并使用 `labels/`、`metadata/`、`logs/`、
  `storage/`、`temp/`、`skills/`；`instance_id.json`、`sensitive-words.json`、日志、
  本地上传/媒体缓存、维护扫描与 SQLite/Alembic 默认路径全部走该根，不再按 cwd
  读写相对 `data/`。旧的 `data/storage` 只作为迁移输入（`storage/migration.py`），
  不写运行期数据。`tools/smoke_step12_data_root.py` 覆盖 cwd≠数据根父目录。
- 会话资料与文件（第 14 步）：产品设置把 `KB_MATERIALS_DIR` 固定指向
  `$LANGBOT_DATA_ROOT/materials`，旧 `KB_DATA_DIR/agent_materials` 只作为只读
  迁移输入/回退点；上传与生成文件字节按内容寻址落在 `$LANGBOT_DATA_ROOT/artifacts/`
  并由 `$LANGBOT_DATA_ROOT/product_files/index.json` 登记（`ProductFileService`）。
  会话/消息主表是 `$LANGBOT_DATA_ROOT/langbot.db` 的 `product_conversations` /
  `transcript`；旧 `data/agent/agent.db` 不被新产品写入。

### 4.2 旧 worker 模型投影

- 命令：`python scripts/render_legacy_worker_cfg.py`（`--product-data-root`、
  `--legacy-root`；默认读 `LANGBOT_DATA_ROOT` 与 `KB_ROOT`）。
- 读：产品库 `model_providers` / `llm_models` / `workspace_metadata`
  （`starred_llm_model` 为工作区默认；为空时取第一个 LLM 模型）。
  产品库 `api_keys` 是 `wsec:v1:` 加密值，先按实例 JWT secret + workspace UUID
  解密；旧明文行兼容读取。
- 写（只写旧 worker 根）：`data/config/models.json`、`data/config/system.json`
  的 `ai.model`。旧 `models.json` 保留旧格式 `version/providers[].name/type/baseUrl/
  models/apiKeyEnc`；`apiKeyEnc` 使用旧版 `enc:v1:` 方案（密钥文件
  `data/config/.models_secret`，0600），**不打印明文密钥**。
- 单向：手工改投影不会回写产品设置；下次运行覆盖。投影加密采用确定性 nonce，
  同一设置重复生成得到同一哈希。
- 元数据：`product_schema_meta` 记录 `legacy_worker_models_sha256`、
  `legacy_worker_ai_model_sha256`、`legacy_worker_projection_sha256`、
  `legacy_worker_default_model`。
- 产品库没有模型时拒绝覆盖，避免把旧 worker 清空。

## 5. API（本步已交付）

| 方法/路径 | 用途 |
|---|---|
| `GET /api/product/settings/schema` | 字段归属版本、允许键、16 行矩阵、六节契约、生成物清单；附带 `product_schema_meta` |
| `GET /api/product/settings/policy` | 当前有效值（缺省键用默认）+ 已写行（`updated_at/updated_by`）+ 允许键 |
| `PUT/POST /api/product/settings/policy` | 白名单写；返回有效值、生成物身份/哈希、各键生效方式；未知键/非法值 400；不回传绝对路径 |
| `GET/POST /api/product/settings/models/providers` | provider 列表（只给 `api_keys_set`/数量，不回显密钥）/创建 |
| `PUT/DELETE /api/product/settings/models/providers/<uuid>` | provider 保存/删除；api_keys 省略则不改 |
| `GET/POST /api/product/settings/models/llm` | LLM 列表/创建 |
| `PUT/DELETE /api/product/settings/models/llm/<uuid>` | LLM 保存/删除 |
| `POST /api/product/settings/models/llm/<uuid>/test` | 连通性测试 |
| `GET/PUT /api/product/settings/models/default` | 工作区默认模型（系统默认） |
| `GET/POST /api/chat/models` | 对话页可选模型（只读列表）/当前会话模型选择（只写会话） |

所有写入记为 `updated_by=local-service`，只写键名审计，不写敏感值。

## 6. 启动顺序与边界

1. 读取环境/数据根；
2. `LoadConfigStage` 生成 `$LANGBOT_DATA_ROOT/config.yaml` 并加载；`GenKeysStage`
   生成/保留实例密钥；
3. 打开 `$LANGBOT_DATA_ROOT/langbot.db`，跑 Alembic（含产品表 `0075`）；
4. 构造隐藏本地主体与工作区（第 6 步已实现）；
5. 产品服务/渠道/Workflow 启动；
6. 校验生成物哈希，写 `product_schema_meta`；
7. HTTP 只绑 `127.0.0.1`；网关后启。

**本步边界**：`product/settings` 的模型/对话/渠道/流程/扩展写服务按 WBS 后续步骤
接入；本步只冻结字段合同与全局 policy 写入口。`config.yaml` 是生成物，不是第二
配置源。旧 `data/config/models.json` 与 `.models_secret` 保留作迁移/回退输入，
投影只写旧位置，不作为产品 UI 的模型列表来源。

## 7. 验证

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next
./scripts/check.sh
.venv/bin/python -m pytest tests/product/test_step12_retirement.py tests/product/test_step12b_settings.py -q
.venv/bin/python tools/smoke_step12.py --json
.venv/bin/python tools/check_no_cloud.py
```

覆盖：六节契约、16 行矩阵、白名单/类型/范围拒绝、`product_settings` 单写入口、
`config.yaml` 手改覆盖与身份保留、旧 worker 投影往返/哈希/手改覆盖、空模型拒绝、
真实 boot 的 settings API 与生成物覆盖。

## 8. 已知偏差

- 模型写服务与迁移脚本已交付（第 13 步）；模型设置**页面**、系统设置六节接入在
  第 17A 步。本步在临时数据根真实 boot 验证 API 与模型调用。
- 生产 `rag-stack` 的模型迁移与旧 worker 投影真实切换尚未执行；按第 20 步切换
  窗口进行（需用户确认）。当前产品库为空时投影脚本仍拒绝覆盖，不会制造空模型。
- 对话/渠道/流程/扩展四节的写 API/页面仍在第 15、17、18 步；本步的
  `/api/product/settings/schema` 已给前端固定契约，后续步骤不得改字段归属语义。
- 产品入口（`main.py`）仍是第 4 步最小开发核心；LangBot boot 的 `/api/product/settings/*`
  已在真实 boot 验证。用户壳迁移在第 16 步统一接线。
