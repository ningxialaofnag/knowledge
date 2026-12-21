# 第 23 步 1.1：技能中文与 LangBot 原生多渠道

- 日期：2026-12-21。
- 范围：用户直令的两项——① 技能/插件/“Skill”选择与展示全部中文，底层仍映射英文 ID；② 恢复 LangBot 原生 QQ、企业微信、钉钉、飞书接入，不自行发明协议或新服务。文档管理仍为下一阶段。
- 开工卡：`docs/evidence/step-23/OPENING-CARD.md`。

## 实现

### 技能、插件与角色中文

- 新增 `src/langbot/pkg/product/labels.py`：工具、角色、运行状态、写作 case 状态、失败阶段、交付物、技能来源/类型、插件组件的中文显示名。
- API 只增不改：`/api/skills` 增 `source_label`/`kind_label`；`/api/product/settings/workflow` 增 `tool_labels`、`role_group_labels`、`role_labels`、`prep_role_labels`、`run_status_labels`、`case_status_labels`、`failure_stage_labels`、`deliverable_labels`；`/api/product/settings/extensions` 增 `tool_labels`、`skill_source_labels`、`skill_kind_labels`、插件 `name_label`；`/api/product/settings/chat-agent` 增 `tool_labels`。
- 设置页角色卡、对话助手工具、扩展中心插件/技能/组件、运行记录改为中文显示；保存仍提交英文工具 ID、角色 code、技能 ID。角色 code 不再直接露出；以 `writing_pipeline` 的“结构审/事实审/修订润色”为展示口径。
- 写作页：工具调用/结果、角色进度、技能事件、输出类型改为中文；保存与请求仍用英文 ID。
- 内置技能 `grilling` 的显示名从“写作需求访谈（Grill Me）”改为“写作需求访谈”；为不覆盖仓库中已存在的内置 Skill，`catalog()` 只对内置项用内置包显示名覆盖展示名，不改正文、不覆盖用户技能。
- 内置扩展目录与插件显示名改中文（原生智能体运行器、内置技能集、谷歌搜索工具、示例插件），内部 `id`/`plugin_name`/`author` 不变。

### 原生多渠道

- `channels.py` 目录改用 LangBot 原生适配器 ID：`openclaw-weixin`、`qqofficial-omni`、`wecom-omni`、`wecombot-omni`、`dingtalk-omni`、`lark-omni`；连接方式取自清单：微信长轮询、QQ WebSocket、钉钉 Stream、飞书 WebSocket、企业微信自建应用 Webhook、企业微信智能机器人 WebSocket。
- 新增通用 `create_or_update_channel()`：按适配器 manifest 生成字段表，校验必填/类型/选项/`show_if`，走 `bot_service.create_bot`/`update_bot`，绑定产品路由 Workflow；密钥字段不回显、留空保留原值；启用失败回滚为停用；更新运行配置失败回滚旧配置。
- `channels_api.py` 不再拒绝非微信平台；微信仍走原扫码/专用参数。`BotApplyError` 转成可读错误。
- 设置页渠道面板改为“平台选择 + 已配置渠道列表 + 动态表单 + 按平台入站白名单”，微信扫码保留。
- 依赖：`lark-oapi`、`dingtalk-stream`、`pycryptodome`；开发 venv 五个适配器导入通过。

## 验证

- `bash kb-next/scripts/check.sh`：**789 passed + 62 passed，EXIT=0**（2026-12-21，本机）。
- ruff、`compileall`、`check_no_flask`、`check_no_cloud`：通过。
- `node --check src/langbot/static_user/ui-v2/settings-agent.js`：通过。
- 新增测试：`tests/product/test_product_labels.py`（工具/角色/状态/技能中文覆盖）、`tests/product/test_step15_channels.py`（原生目录、schema 过滤、密钥不回显、必填校验、启用失败回滚、路由绑定）。
- 依赖导入验证（开发 venv）：`Crypto`、`dingtalk_stream`、`lark_oapi` 均为真；`qqofficial`/`wecom`/`wecombot`/`dingtalk`/`lark` 五个适配器模块均 `OK`。

## 真实可用性边界（未验证不宣称可用）

| 渠道 | 默认连接 | 当前验证到的程度 |
|---|---|---|
| 微信 | iLink 长轮询 | 1.0 已有扫码链路原样保留 |
| QQ | WebSocket | 适配器可导入、配置可保存/启停；待真实凭据与入站验收 |
| 钉钉 | Stream | 适配器可导入、配置可保存/启停；待真实凭据与入站验收 |
| 飞书 | WebSocket | 适配器可导入、配置可保存/启停；待真实凭据与入站验收 |
| 企业微信（自建应用） | Webhook | 本机未挂载 `/bots/<uuid>` 且无公网入口，只能保存配置；页面如实提示 |
| 企业微信（智能机器人） | WebSocket | 适配器可导入、配置可保存/启停；待真实凭据与入站验收 |

真实 QQ/钉钉/飞书/企业微信账号凭据由用户提供后再做入站与回复验收；不伪造成功。公网回调入口属于后续需要单独确认的部署改动。

## 本步未做/待用户确认

- 生产 venv 安装上述依赖、生产重启与 UI 巡检：按项目铁律，生产改动先报范围；未确认前生产仍为 1.0.0。
- 文档管理：下一阶段。
- 不打开 `/admin`、不引入 LangBot React 页面、不新增协议/服务/端口。
