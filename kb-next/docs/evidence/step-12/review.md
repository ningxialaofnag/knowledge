# 第 12 步（含 12B）独立复核记录

- 复核专员：`step12-verifier`（独立子代理，只读，未改文件、未提交、未打 tag、未重启服务；所有 boot 用 `/tmp` 临时根）
- 基线：`4c843a8`（第 12A 步已提交）+ 第 12B 未提交工作区
- 复核快照：最后源码 2026-12-19 22:24:07；**最终 verdict = pass**（无 blocker/high/medium；2 个 low 见下，不阻断 G4）

## 独立实测（复核专员重跑，不采信 README）

| 项 | 结果 |
|---|---|
| 静态域名扫描 | `space.langbot.app|api.langbot.cloud|langbot.app|cloud.langbot.app|langbot.cloud` 在 `src gateway` **0 行** |
| 旧符号扫描 | 排除 `workspace_service` 子串后，`space_service|TelemetryManager|SurveyManager|MCPMount|RAGRuntimeService` 在 `src/langbot/**/*.py` **0 行** |
| 删除模块 | `pkg/cloud`、`pkg/survey`、`pkg/telemetry`、`api/http/controller/groups`、`group.py`、`service/space.py`、`space_share.py`、`assistant_skill_catalog`、`marketplace_upgrade.py`、`box/admission.py`、`llms_txt.py`、`social_preview.py`、`spacechatcmpl.yaml` 均不存在且无残留 import |
| 真实 boot | `smoke_step12.py` **38/38 true**；12 条旧路径全 404；11 条路由（chat×5、settings×3、writing×2、healthz、static）；telemetry/survey/space/cloud 对象全 None；无云 provider、无市场/云操作；26 Host 工具与真实 `kb_search` 通过 |
| 数据根 | `smoke_step12_data_root.py` **10/10**（cwd=base、数据根=base/data/product）：config/db/labels/metadata/logs 都在数据根；旧 base/data 无 DB/实例 id/敏感词/日志 |
| 全量 | `./scripts/check.sh` exit 0：**634 passed + 53 passed**；ruff 全过；`check_no_cloud` 1155 文件 OK；`check_routes` 13 路由 OK；第 12 专项 **15 passed** |
| 12B | 仅 `ProductSettingsStore.write()` 写 `product_settings`；迁移 `0075` 为 head；`config.yaml` 手改被覆盖、`recovery_key`/`jwt.secret` 保留；旧 worker 投影双模型 starred UUID 正确、未知 UUID 回退首个、空模型拒绝、密钥不打印、文件 0600、哈希落 `product_schema_meta` |
| 10 分钟出站 | `outbound.json` pass=true，600s/120 采样，deployment=local，telemetry/survey/space=None，runtime_ops=false，`non_loopback_peers=[]`，`log_domain_hits=[]`；`outbound.log` 0 域名、0 错误、0 密钥 |

## 复核发现与关闭

| # | 级别 | 发现 | 处理 | 状态 |
|---|---|---|---|---|
| F-1 | medium/high | `legacy_projection` 把 `starred_llm_model` 的 UUID 当模型名称比较，双模型时默认模型总退到第一个。 | 按 UUID 查 `llm_models.name` 再回退首个；测试改双模型 UUID 断言默认 `deepseek-reasoner`；`system.ai.model`/元数据一致。 | 已修；复核专员确认双模型 default=deepseek-reasoner，未知 UUID 回退首个。 |
| F-2 | low | FIELD-OWNERSHIP/ISSUES 声称保留 `system.edition`，实现未保留。 | 统一不继承旧 edition，按模板/环境生成 community；文档与 S-268 更正。 | 已修；文档与 `_identity` 一致。 |
| F-3 | medium | cwd 与 `LANGBOT_DATA_ROOT` 不同时，labels/metadata/logs/storage/media/maintenance/SQLite 默认路径仍走相对 `data/`，生产 cwd=rag-stack 会碰旧数据。 | 运行期全部改 `paths.get_data_path(...)`；生成器在数据根建目录；旧 `data/storage` 仅作迁移输入；新增 `smoke_step12_data_root.py` + `test_step12_data_root.py`。 | 已修；数据根 10/10，专项 15 passed，复核专员确认。 |
| F-4 | low | schema 写“六个角色”、ISSUES 写 smoke 24 项、alembic 兜底 `data/langbot.db`、观察脚本残留临时根。 | 改“五个写作角色”、24→38、兜底走数据根、观察脚本强制 chmod 后清理并移除 JSON 中的 root 字段。 | 已修；文档/脚本与实测一致。 |
| F-5（复核最终 low） | low | 10 分钟观察临时根有只读文件删除不彻底；BRAND 写 `disable_telemetry` 4 行实际 5 行，扫描证据早于最后源码。 | 观察脚本改为递归 chmod 后删除；清理 8 个旧 `/tmp/kb-next-step12-observe-*`；BRAND 改 5 行；重新生成 brand-scan/check-no-cloud/check-routes/runtime/check/settings 证据。 | 已修；`/tmp` 旧根已清，最终证据为冻结快照。 |

**复核专员最终结论：pass**。F-1/F-2/F-3 在复核过程中关闭；F-4/F-5 为复核后 low 清理，不阻断 G4。

复核后清理（不改变 verdict）：清理未挂载旧代码中的 `LangBot Models`/`space-chat-completions` 源码字符串（provider/assistant/web_operations/litellmchat；旧迁移 0055 历史注释保留）；观察脚本改为强制清理临时根并移除 JSON root 字段；BRAND 计数与扫描证据刷新。复核后重跑：check.sh 634+53、smoke_step12 38/38、data-root 10/10、静态 0、1155 文件、13 路由；未改路由、网络服务或字段归属。

## 可接受的边界（复核确认）

- 用户壳 `main.py` 仍是第 4 步最小开发核心；settings API/配置生成在 LangBot core boot 验证。WBS 第 16/17 步负责接线，**第 16 步必须把产品壳接上并经飞牛入口验证**，不能把“core boot 已验证”当成产品壳已可用。
- 启动实际为“生成/加载 config → DB/Alembic”；config 不依赖 product_settings/DB，无第二真值；FIELD-OWNERSHIP §6 记录。
- 当前只有 `run_timeout_seconds`/`max_audit_rounds` 有运行期消费方；product_name/allowlists/feature_flags 已存/校验/返回，消费方按 WBS 15/16/17 接。
- 旧 i18n、旧助手后端、旧市场下载、cloud-only runtime_ops、旧表、许可、localagent/sdk 均未挂载/无出站；出站观察与路由表证明。另有未挂载旧代码中的“LangBot Models”/`space-chat-completions` 死字符串，非用户可见，已登记下次补清理。
- 旧 `rag-stack` 0.0.109 未读写；未打 fpk、未推镜像。
