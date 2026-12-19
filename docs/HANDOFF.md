# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 22:50**（产品版本 0.1.0-dev.1；第 12 步 + 12B 通过，G4 pass；标签 `handoff-lead-20261219-2250`）

## 当前状态

- **第 12 步（清退云/遥测/市场并白牌）通过**：删除 `pkg/cloud/**`、`pkg/survey/**`、外发 `TelemetryManager`/heartbeat、`api/http/controller/groups/**`、`group.py`、`llms_txt.py`、`social_preview.py`、`api/http/service/space.py`/`space_share.py`、`assistant_skill_catalog/**`、`plugin/marketplace_upgrade.py`、`box/admission.py`、`provider/modelmgr/requesters/spacechatcmpl.yaml`/`space.webp`；本地执行轨迹改到 `pkg/execution_trace/**`（无网络）；`LocalDeployment(mode=local, single workspace)` 替代云 bootstrap；`Application`/`BuildAppStage` 不再构造 Space/Cloud/Survey/遥测/云模型目录/云目录投影/SupportAdmin/云启动器；默认云 provider 与 Space 模型同步、旧市场操作与 `/api/v1` 控制面全部下线。
- **真实 boot 验收**：`smoke_step12.py` **38/38**；`/api/v1/users`、`/api/v1/user/login`、`/api/v1/agents`、`/api/v1/mcp/servers`、`/api/v1/workflows`、`/api/v1/provider/models/llm`、`/llms.txt`、`/mcp`、`/mcp/`、`/admin`、`/admin/`、`/home/knowledge` 全 404；真实路由 11 条（chat/settings/writing/healthz/static）；无 telemetry/survey/space/cloud 对象；无 `space-chat-completions` provider；26 个 Host 工具保留且 `kb_search` 命中 3 条。
- **品牌/白牌**：`src gateway` 的 LangBot 云/市场域名扫描 **0 行**；`check_no_cloud.py` 扫描 1155 个文件通过；产品首屏/关于页为“知识中枢”；渠道 `help_links`/`docs` 33 块、旧助手帮助目录、AI 卡、嵌入组件、邀请邮件、OpenRouter 署名、旧入口横幅与模板 `cloud:`/Space 地址已清；`LICENSES/LangBot-*`、`UPSTREAM.md`、`/api/about` 的 LangBot 许可署名保留。
- **第 12B 步（字段归属与配置适配器）通过**：`product_settings` 与 `product_schema_meta` 迁移 `0075`；白名单只允许 6 个键（`outbound_allowlist_json`、`inbound_allowlist_json`、`feature_flags_json`、`product_name`、`run_timeout_seconds`、`max_audit_rounds`）；仅 `ProductSettingsStore.write()` 写表；`/api/product/settings/schema` 固定六节/16 行/6 键；`/api/product/settings/policy` GET/PUT；`run_timeout_seconds`/`max_audit_rounds` 下次 run 生效；未知键 400；不回传绝对路径。
- **生成物**：`$LANGBOT_DATA_ROOT/config.yaml` 由生成器在启动前重写（模板+环境+安全默认，手改被覆盖）；实例 `instance_id/recovery_key/jwt.secret` 保留；`system.edition` 按模板/环境生成（不继承旧云端 edition）；`database.sqlite.path`、`skills.root`、labels/metadata/logs/storage/temp 全走 `LANGBOT_DATA_ROOT`；旧 `data/storage` 只作为迁移输入。真实 boot 数据根专项 `smoke_step12_data_root` **10/10**。
- **旧 worker 投影**：`scripts/render_legacy_worker_cfg.py` / `legacy_projection.py` 读产品模型表（`model_providers`/`llm_models`/`starred_llm_model` UUID），写旧 `models.json` + `system.json:ai.model`；双模型默认 UUID 正确；`apiKeyEnc` 旧格式 `enc:v1:`（确定性 nonce，0600），不打印密钥；空模型拒绝覆盖；4 个投影哈希/默认模型写 `product_schema_meta`。
- **验证**：`./scripts/check.sh` exit 0 = **634 passed + 53 passed**（ruff/compileall/`check_no_flask` 69 文件/`check_no_cloud` 1155 文件全过）；第 12 专项 **15 passed**；`check_routes` 13 条产品路由；真实 boot 出的 10 分钟出站观察 `outbound.json` pass（600 秒/120 采样，非回环对端 0，LangBot 云域名日志 0，EXIT=0）；旧 `rag-stack` 0.0.109 未读写；未打 fpk、未推镜像。
- **G4 独立复核**：`step12-verifier` 独立只读复核，最终 **verdict = pass**；发现（投影 UUID 默认模型、edition 文档、数据根残留、观察脚本临时根、BRAND 计数与证据时间戳）已修并复核/记录，见 `docs/evidence/step-12/review.md`。问题台账见 `docs/ISSUES.md`（S-265–S-275）。

## 本步交付（第 12 步 + 12B）

| 项 | 结果 |
|---|---|
| 云/遥测/市场/更新 | 云/Space/Survey/外发遥测/市场升级/在线更新/云模型网关/旧市场操作全部清退或不再注册；`/api/v1`、`/mcp`、`/admin`、`/llms.txt` 不注册。 |
| 本地部署 | `LocalDeployment` 固定本地单工作区；配置安全基线（监听 127.0.0.1、市场/运行期云上报/遥测/更新/模型服务关闭）；`box.backend=local`。 |
| 白牌/许可 | 用户可见面改“知识中枢/Knowledge Hub”；渠道外链/帮助目录/旧模板清理；许可与上游署名保留。 |
| 字段归属 | `FIELD-OWNERSHIP.md` + `settings/schema.py` 六节/16 行/6 键；`product_settings` 单写入口；`settings/policy` API。 |
| 配置适配 | `settings/generator.py` 生成 `$LANGBOT_DATA_ROOT/config.yaml`（手改覆盖、身份保留、环境不能削弱基线）；数据根隔离（labels/metadata/logs/storage/SQLite）。 |
| 旧 worker 投影 | `scripts/render_legacy_worker_cfg.py` + `settings/legacy_projection.py`；单向、确定性、空模型拒绝、密钥不打印、哈希落库。 |
| 测试/证据 | `tests/product/test_step12_retirement.py`（6）、`test_step12b_settings.py`（8）、`test_step12_data_root.py`（1）、`tools/smoke_step12.py`（38）、`tools/smoke_step12_data_root.py`（10）、`tools/observe_step12_outbound.py`（600 秒）；证据在 `docs/evidence/step-12/`。 |

## 本步实测修掉的缺陷

- **S-265**：删除 cloud/telemetry/survey 后，应用服务/API/旧路由/市场操作/云端 provider 仍有残留调用面。已按依赖顺序清理并真实 boot 验证；无 `/api/v1`、`/mcp`、`/admin`，无云 provider/市场操作。
- **S-266**：品牌域名散落渠道 manifest、模板、助手文档、AI 卡、嵌入组件、邀请邮件等。已删除/白牌；`src gateway` 域名 0 行。
- **S-267**：config 仍按 cwd 读 `data/config.yaml`、DB 相对路径，产品数据根不隔离。已改 `$LANGBOT_DATA_ROOT` 生成和加载，数据库/skills 路径固定数据根。
- **S-268**：生成器会丢失实例身份（instance_id/recovery_key/jwt.secret）。已保留；`edition` 按模板/环境重新生成，不继承旧云端值。
- **S-269**：旧 worker 投影每次随机 nonce/当前时间，哈希不稳定。已确定性 nonce + 用模型表 max(updated_at)，并优先复用同密钥旧密文。
- **S-270**：第 10/11 步 smoke 依赖旧 `/api/v1` 路由与 `/llms.txt` 200；按第 12 步合同更新为服务层断言与旧入口 404。
- **S-271（G4 F-1，medium）**：`starred_llm_model` 是 UUID，投影却按名称比较，双模型默认总退首个。已按 UUID 查 name；双模型测试断言 `deepseek-reasoner`。
- **S-272（G4 F-2，low）**：FIELD-OWNERSHIP/ISSUES 说保留 `system.edition` 但代码未保留。已统一为不继承并更正文档。
- **S-273（G4 F-3，medium）**：cwd≠数据根父目录时 labels/metadata/logs/storage/media/maintenance/SQLite 默认路径仍碰旧 `data/`。已全部走 `paths.get_data_path`；数据根 smoke 10/10；旧 `data/storage` 仅作迁移输入。
- **S-274（G4 F-1，low）**：观察脚本临时根有只读文件删不净，8 个旧 `/tmp` 根残留，JSON 记 root。已递归补权限清理、清旧根、结果不再输出 root。
- **S-275（G4 F-2，low）**：BRAND `disable_telemetry` 4 行实际 5 行；扫描证据早于最后源码。已更新并刷新全部扫描/运行证据。

## 当前已知 / 偏差

- 用户壳 `main.py` 仍是第 4 步最小开发核心；第 12B 的 settings/policy API 与 config 生成在 LangBot core boot 上已验证。**第 16/17 步必须把产品壳接线并经飞牛入口验证**，不能把“core boot 已验证”当作产品壳已可用。
- 模型/对话助手/渠道/流程与角色/插件与 Skill 五节的写服务按 WBS 在第 13、15、17、18 步接入；当前只有 `run_timeout_seconds`/`max_audit_rounds` 有运行期消费方，`product_name`/白名单/开关已存/校验/返回但消费方随渠道/用户壳接入。
- 旧 worker 投影脚本已交付，但首次真实模型 provider/模型迁移在第 13 步；产品库为空时脚本拒绝覆盖，不会制造空模型。旧 `data/config/models.json`/`.models_secret` 保留作迁移/回退输入，不作为 UI 模型列表来源。
- 旧 `i18n` 品牌文案、未挂载的旧 LangBot 助手后端/市场下载/`space-chat-completions` 死字符串、旧表/迁移、SDK/上游参考副本保留，登记在 `docs/BRAND-EXTERNAL-LIST.md` 第 9 节；无产品入口、无外发。
- 旧 `rag-stack` 0.0.109 生产未动；知识维护 worker 继续由旧 cron 运行（手册 10.0 范围边界）；未打 fpk、未推镜像。

## 下一步

**第 13 步：模型体系（DeepSeek 导入 / 默认/备用/角色/会话覆盖 / 旧 worker 投影）** —— 按手册 10.4 与 4.4/4.3：`scripts/migrate_legacy.py models` 读旧 `models.json`/`.models_secret`，创建 `knowledgehub-deepseek` provider 与模型、设工作区默认；删除/停用云 provider；验证默认/备用/角色/会话/写作本次覆盖；模型变更触发 `render_legacy_worker_cfg.py` 并写投影哈希；用真实 `deepseek-v4-flash` 冒烟，不配置云网关。保持 `src/kb_core/**` 同进程知识服务、26 个 Host 工具与许可署名。
