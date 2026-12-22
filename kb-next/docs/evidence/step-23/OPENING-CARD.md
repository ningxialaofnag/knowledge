# 第 23 步开工卡：知识中枢 1.1（技能中文 + LangBot 原生多渠道）

- 时间：2026-12-21。
- 当前步骤/门禁：知识中枢 1.1 两项修复（用户 2026-12-21 直令）；两项完成、全量回归/UI/生产验证后交付用户验收，用户明确满意前不宣称 1.1 完成。
- 用户当前批准范围：① 技能/插件/“Skill”选择与展示全部中文，底层仍映射英文 ID；写作角色定义、各自加载的技能/工具选择全部中文；② 恢复 LangBot 原生多渠道通信接入（QQ、企业微信、钉钉、飞书等），不自行发明协议/新服务。两项完成后版本为 1.1。文档管理仍为下一阶段，不先动。
- 技术方案/手册/施工计划条款：`kb-next/AGENTS.md` 铁律与开工硬闸门（不重画、不换主链路、不新起进程/端口、不改旧站其他页面、不引入 `/admin/` 或 LangBot React、生产改动先报范围）；`docs/HANDOFF.md` 当前 1.0.0 状态；用户 2026-12-21 两条直接指令。上一轮《施工计划-智能写作第二轮完善》已结，不再扩写。
- 本步允许范围：`kb-next/src/langbot/pkg/product/` 下中文标签/设置 API、`templates_user/` 与 `static_user/ui-v2/` 的技能/角色/渠道展示；复用 LangBot `pkg/platform/adapters` manifest、`bot_service`、`PlatformManager` 的原生通道闭环（后端代理/表单，不新增协议或服务）；对应测试、证据、CHANGELOG/HANDOFF、1.1.0 版本与生产验证。
- 本步明确不做：文档管理；自写 QQ/企业微信/钉钉/飞书协议或 Webhook 隧道；打开 `/admin/` 或引入 LangBot React 页面；重做写作 8 角色/提示词语义/写作主链路；改旧站非智能写作页面；制作安装包/推镜像；改端口/新起服务。
- 验收方法/命令：`/api/skills`、`/api/product/settings/extensions`、`/api/product/settings/workflow`、`/api/product/settings/chat-agent` 返回中文标签且底层值不变；角色卡片/对话助手工具/技能列表/插件列表无英文工具或角色 code 直接展示；渠道页出现 LangBot 原生 QQ/企业微信/钉钉/飞书即可配置项，保存/启停/回显走 LangBot bot 表；`kb-next/scripts/check.sh`、`deploy/tests/test_release_integrity.sh`、`tools/pycheck.py`、UI 巡检；生产 `/api/about` 与页面/接口、App Center；证据存 `docs/evidence/step-23/`。
- 计划外/待确认：没有公网回调的 QQ/企业微信/钉钉/飞书通道只保证“入口/配置可用”并按原生能力如实标注连接方式；真实外部账号凭据由用户提供，不伪造成功；计划外发现只登记 `docs/ISSUES.md`。
- 铁律：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；没有用户明确命令不改生产/配置/端口；生产改动先报范围；一项门没过不写完成。交接与最终交付前重复本范围。
