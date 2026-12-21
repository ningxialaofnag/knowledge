# 知识中枢 1.1.0 生产上线证据

- 日期：2026-12-21。
- 用户确认：15:49 左右在确认面板选择“同意，四组件都切到 1.1.0（推荐）”。批准范围即前一回复：备份数据库 → 生产 venv 装依赖 → 重启四组件 → 接口/页面/UI 巡检 → 打 `v1.1.0`；失败回退 1.0.0；不配置真实外部凭据、不加公网回调、不动文档管理。
- 代码：提交 `c17d9b7`（1.1 收口提交；功能主体在前序快照 `946b8ae`、`85aae5a`）。
- 版本源：旧站 `config.py`、kb-next `pyproject.toml`/`PRODUCT_VERSION`/`langbot.__init__`/`kb_core.__init__`/`uv.lock`/`knowledgehub.egg-info`、CHANGELOG 全部 **1.1.0**；`./scripts/kb_ver.sh --check` 通过。

## 生产改动

1. **备份**：`/vol2/@appdata/trim.knowledgehub/rag-stack/backups/kb-next-1.1-pre-20261221-1549/`
   - `langbot.db`（SQLite `backup()`，45,658,112 字节；`pragma integrity_check = ok`）
   - `config.yaml`（生产配置副本）
   - `state-before.txt`（git HEAD、四服务状态、重启前 `/api/about`）
2. **生产 venv 依赖**（`/vol2/@appdata/trim.knowledgehub/kb-next/.venv`）：
   - `lark-oapi==1.9.0`
   - `dingtalk-stream==0.24.3`
   - `pycryptodome==4.8.0`
   - `websockets==15.0.1`（`lark-oapi` 约束 `<16`，由 17.4 降级）
   - `Crypto`、`dingtalk_stream`、`lark_oapi` 导入均为真；`qqofficial`/`wecom`/`wecombot`/`dingtalk`/`lark` 五个适配器模块均 `OK`（`deps.txt`）。
3. **重启**：
   - `kb-next`：15:50:56 启动，15:51:10 健康检查通过、App Center 恢复 `running`。
   - `kb-next-gw`：15:51:42 active。
   - `kb-api`：15:51:42 active，`/health` 200。
   - `kb-app-legacy`：15:51:58 根 `restart_app.sh` 通过 pycheck（201 文件）后重启，15:52:00 active。
   - 四服务均为 `active/running`（`services.txt`）。

## 版本与接口验收

| 检查 | 结果 |
|---|---|
| 核心 `127.0.0.1:8765/api/about` | `version=1.1.0`，`commit=c17d9b7`，`edition=kb-next`（`about-core.json`） |
| 旧站 `127.0.0.1:8770/api/about` | `version=1.1.0`，`commit=c17d9b7...`，`copyright_line` 显示 v1.1.0（`about-legacy.json`） |
| LAN 网关 `192.168.1.18:8765/api/about` | `version=1.1.0`，`commit=c17d9b7...`（`about-lan.json`） |
| `/api/skills` | 13 个技能；`grilling` 显示“写作需求访谈”，`source_label`/`kind_label` 为中文；`id` 仍为英文（`skills.json`） |
| `/api/product/settings/workflow` | `role_labels` 为起草/结构审/事实审/修订润色/终审；`prep_role_labels` 为需求访谈官/方案架构师/证据资料官；`tool_labels` 27 个；`roles[].label` 原配置仍为“初审/详审/修订”，前端按 `role_labels` 显示中文（`workflow.json`） |
| `/api/product/settings/extensions` | 技能 `name` 与 `source_label/kind_label` 中文；目录名称为“原生智能体运行器/内置技能集（11+1）/谷歌搜索工具/示例插件”等（`extensions.json`） |
| `/api/product/settings/chat-agent` | `tool_labels` 27 个，`available_tools` 26 个，`name=知识中枢对话助手`（`chat-agent.json`） |
| `/api/product/settings/channels` | 6 个平台：微信、QQ、企业微信（自建应用）、企业微信（智能机器人）、钉钉、飞书；均 `available=true`、`dependency_error` 为空；原微信渠道 `openclaw-weixin` 状态 `running`、`polling=true`；其他平台 `configured=false`（`channels.json`） |
| 定向浏览器检查 | 角色卡显示“起草/结构审/事实审/修订润色/终审”，工具复选框全部中文；渠道下拉 6 项、QQ 表单字段中文、密钥框为 password；对话助手工具全部中文；扩展目录与技能名中文；写作页技能列表无“Grill Me”；`console_errors=[]`（`ui-targeted-check.json`） |

## UI 巡检

- `ui-audit-quick.txt`：`audit.py --quick`，6 档 × 8 页（含智能写作 iframe、设置页），末行 **`== FAIL: 0 ==`**。
- `ui-matrix.txt` / `ui-matrix.json`：`matrix.py`，360/390/768/1024/1440 五个宽度 × 8 页 + 12 个设置页签（含本次新增的渠道/流程/技能页签）+ 嵌入页抽屉，末行 **`== 有问题的页面/视口: 0 ==`**。
- `ui-audit-full.txt` / `ui-audit-full.json`：`audit.py` 全量 **17 档 × 8 页**（含交互断言），末行 **`== FAIL: 0 ==`**。截图在 `shots/ui-audit/`、`shots/ui-matrix/`（不入 Git）。
- 巡检脚本修复（S-434/S-435）：重建 `shots/` 输出目录；页面清单对齐当前 8 项；iframe 识别 `/writing` 与 `/agent`；嵌入页桌面/手机分支改用 iframe `innerWidth`；`nebula` 等到实时数据到位再测；`matrix.py` 设置分节改按 `.set-tabs [data-set]` + `setSettingsTab`。详见根 `docs/ISSUES.md`。
- 发布完整性：`deploy/check_release_integrity.sh . source` 输出“版本一致：1.1.0 / OK”；`deploy/tests/test_release_integrity.sh` 18 passed, 0 failed。

## 真实可用性边界

- 微信渠道：1.0 扫码链路原样保留，生产仍为 `running`；本次未重新扫码。
- QQ/钉钉/飞书/企业微信：适配器可导入、配置表单与保存/启停入口已上线；**没有真实外部账号凭据，真实入站与回复未验证**，不写“已可用”。
- 企业微信自建应用 `wecom-omni` 只支持 Webhook，本机未挂载 `/bots/<uuid>` 公网回调入口，页面如实提示只能保存配置；企业微信智能机器人 `wecombot-omni` 默认长连接，作为无公网选项。

## 回滚

- 代码：提交 `c17d9b7` 之前为 `994a37f`（1.0.0 定版）。如需回退，先 `git` 回退 1.1 相关提交（`946b8ae`、`85aae5a`、`c17d9b7` 及巡检工具修复提交），再重启四组件；不得用 `git reset --hard` 丢工作区。
- 数据：恢复 `backups/kb-next-1.1-pre-20261221-1549/langbot.db`（先停四组件，恢复后启）；`config.yaml` 同目录备份。
- 依赖：生产 venv 可卸载 `lark-oapi`/`dingtalk-stream`/`pycryptodome` 并恢复 `websockets` 版本；本次未改生产 systemd 单元、未改端口、未改网关路由。
