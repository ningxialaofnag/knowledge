# 智能写作：模型移入输入条、素材后技能选择（S-407）

日期：2026-12-20 21:06–21:40。用户要求：把输入框下方的模型选择等控件移到输入条“回车确认”之前；素材按钮后加一个“技能”按钮，点击列出技能并可选。

## 做了什么

- `#modelBar`（模型标签、下拉、作用范围、管理模型）整体移入 `.bar`，排在发送按钮和“Enter 发送”之前；桌面在输入条同一行。
- 素材按钮后新增 `#skillBtn`；点击打开 `#skillPanel` 技能浮层：自动匹配 + `/api/skills` 返回的全部启用技能（名称、简介、触发词）。选择后按钮上方出现“技能：名称 ✕”提示，可一键改回自动。
- 发送请求新增 `skill` 字段。`/api/chat/stream` 将显式技能传给对话与写作路径；`ProductSkillPreloader.prepare(..., explicit=skill)` 按用户指定注入，角色照常走固定五角色门禁。
- 默认写作 Workflow 的 prepare 参数新增 `skill`；旧库中的 Workflow 由 `_ensure_prepare_skill_param` 自动补参数后继续通过固定骨架校验。
- 网关把 `/api/skills`、`/api/skills/*` 转发到新核心，避免写到旧站的技能接口。
- 适配：≤560px 隐藏模型文字标签、作用范围和管理链接，≤380px 素材/技能按钮收为图标；所有视口无横向溢出。同步更新原先“不得出现技能选择”的巡检/冒烟/单测断言，以反映本次用户新要求。
- S-409 补充（用户 22:00 反馈）：文字输入框 `#box` 改为 1.5px 金色描边 + 柔和外环 + 更深阴影，聚焦时切深蓝，与上方对话区区分；收起按钮同时改为深蓝底白字（详见 `../writing-sidebar/README.md`）。

## 验证

- 全量 `./scripts/check.sh`：**753 passed + 57 passed**，EXIT=0（日志 `check.log`）。
- 新增/扩展单测：技能列表中显式技能被注入、聊天与写作请求携带 skill、旧 Workflow 迁移、网关 `/api/skills` 路由；定向 55 passed。
- `tools/ui/check_writing_composer.py --url http://192.168.1.18:8765 --out docs/evidence/step-20/writing-composer`：**10/10 PASS**（1440/1024/768/390/320，独立与嵌入页）。验证 DOM/视觉位置、技能列表 13 项、选中提示、发送请求携带所选技能；发送用测试桩拦截，不调用真实模型。结果 `result.json`，截图 `composer-1440.png`、`composer-1440-selected.png`、`composer-390.png`，日志 `../writing-composer.log`。
- `tools/ui/audit.py --quick`：`FAIL: 0`；`tools/smoke_step16.py`：`RESULT PASS`。
- 生产 `http://192.168.1.18:8765/api/skills` 经网关返回 12 个技能；生产页面内技能列表与选择可用，console/page error 0。
- 生产已重启，`kb-next`、`kb-next-gw`、`kb-app-legacy`、`kb-api` active，App Center running。

## 边界

- 未新增服务或端口；旧知识中枢页面与旧站技能接口未改。
- 本轮未做真实模型的长文冒烟；显式技能后端注入由单元测试覆盖，前端请求由浏览器拦截测试覆盖。
- 代码提交：`bcacfe1`（模型输入条 + 技能选择 + 后端/网关/测试）。
