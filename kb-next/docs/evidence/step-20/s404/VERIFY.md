# S-404 验证与收口

日期：2026-12-20 20:10

## 结果

- 旧站系统设置新增“智能写作”六节：模型、对话助手、渠道、流程与角色、插件与 Skill、权限与出站。
- 六节以 iframe 懒加载 `/agent-settings?embed=1&only=agent#<节>`；新壳导航、顶栏、设置标签在嵌入态隐藏。
- 旧站原“模型服务 / 技能库 / 手机与配对”可见入口已移除；旧知识设置（生成、图谱、自动任务、目录同步、文件上传、网络采集、对话记录、关于）保留。
- 旧站“保存全部”不再回写 `ai.model`；旧 worker 的模型由新智能体模型设置的单向投影负责。
- 复用现有 `kb-next-gw` 路由，新增 `/agent-settings` 与 `settings-agent.js` 两个路由条目；没有新增进程、服务或端口，没有改 systemd/环境。
- 旧知识库与对话记录未改写。

## 验证

- `kb-next/scripts/check.sh`：**747 passed + 57 passed**，EXIT=0。
- 旧站 `tools/ui/settings_check.py`（经网关）：5 档（1440/1024/768/390/320）全部 `ok`，末行 `== SETTINGS: OK ==`，EXIT=0；15 个分节与 6 组分组一致，控制台无报错。见 `settings-check.log`。
- 浏览器逐节验证六个内嵌页：6/6 加载成功，iframe 内为对应 `set-panel.on`，新壳导航/顶栏/设置标签均为 `display:none`，页面与 iframe 控制台 0 error。见 `frames-check.log`。
- 移动端 390×844：模型/渠道内嵌页无横向溢出，旧保存栏隐藏。见 `mobile-check.log`。
- 旧站 `tools/ui/audit.py --pages settings --quick`（当前 8765 是新智能体，使用临时副本把巡检基址指向网关；未改仓库工具）：6 档 settings 全 ok，末行 `== FAIL: 0 ==`。见 `legacy-audit-settings.log`。
- 深链与入口：`/?page=settings#agent_model` 直接加载旧站“模型”分节和内嵌页；写作页“管理模型”链接为 `/app/trim.knowledgehub/?page=settings#agent_model`，点击后落到同一分节，console 0 error。见 `link-check.log`。
- 网关验证：`/agent-settings?embed=1&only=agent`、`/static/ui-v2/settings-agent.js`、`/api/product/settings/schema`、`/writing`、`/api/chat/models`、`/api/conversations?source=dsh` 全部 200。
- 服务：`kb-next`、`kb-next-gw`、`kb-app-legacy`、`kb-api` 全 active；App Center `running`；新智能体微信渠道 `running`。
- 旧对话记录：DSH 来源 6274 条，2026-12-20 191 条；与恢复前后同源，未删改。
- 版本：旧站已发布 **0.0.110**，`kb_ver.sh --check` 显示 config.py/CHANGELOG 一致；重启后 `/api/about` 返回 `0.0.110`。未打 fpk、未推镜像。
- 截图：`desktop-agent-model.png`、`mobile-agent-model.png`。渠道截图含真实微信账号/发送者 ID，未放入仓库。

## 边界

- 当前仍按 S-403 混合入口（旧站 8770 + 新智能体 8765）；本步不改进程/端口拓扑。
- 不涉及 S-400 界面观感、S-377 写作内容细抠；未打 fpk、未推镜像。
