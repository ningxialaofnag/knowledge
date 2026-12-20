# 第 17A 步证据：设置页框架 + 模型 / 对话助手 / 渠道

日期：2026-12-20。实现只改 `kb-next`，生产 `rag-stack` 与 8765 未动。

## 交付

- 系统设置新增“智能体”分组与三节：`agent_model`（模型）、`agent_chat`（对话助手）、`agent_channels`（渠道）；沿用现有 `.set-tabs`/`.set-panel` 与移动端断点。
- `product/settings/chat_agent_api.py`：`GET/PUT /api/product/settings/chat-agent`、`POST /api/product/settings/chat-agent/test`；固定内置 chat Agent，只改提示词/模型/工具/轮数/超时/上下文，不创建任意 Agent。
- `product/settings/audit.py`：设置写操作轻量审计（`local-service`、时间、动作、字段名；不写值/密钥）；模型、渠道、对话助手、policy 写操作接入。
- `static_user/ui-v2/settings-agent.js`：模型 provider/模型/默认/测试/思考档位、旧 worker 投影状态；对话助手提示词/模型/工具/轮数/超时/上下文；渠道状态/启停、微信扫码登录/轮询/取消、入站白名单、入站日志、旧桥与轮询者。
- `tools/smoke_settings.py`：真实 boot 冒烟；临时根，不调用真实模型，不碰生产数据。

## 验证

- `tools/smoke_settings.py`：17A 阶段 **19/19**；17B 完成后扩到 **28/28**（最终副本见 `../step-17b/smoke.json`）。覆盖 schema 六节、policy、模型 provider（密钥不回显）、模型创建、默认模型、对话助手读写/未知工具拒绝/非法轮数拒绝、渠道列表与入站日志、流程角色、扩展列表、白名单写入、`/admin/` 与 `/api/v1` 404。
- 回归：`test_step13_models.py` + `test_step15_channels.py` + `test_step12b_settings.py` = **39 passed**。
- 浏览器交互（dev 根，临时创建后已清理 provider/model）：保存 Provider、保存模型、保存/恢复对话助手提示词均成功，console error 0；见 `ui-interactions.json`。
- UI 快速巡检（390/1024/1440）：`settings-agent_model`、`settings-agent_chat`、`settings-agent_channels` 均 PASS、0 console error、无越界。
- 17B 收尾后，六个智能体设置页一并纳入 `tools/ui/{matrix,audit}.py`；全量 20 页 × 5 档 = 100 项，matrix/audit 均 FAIL:0（证据见 `../step-17b/`）。

## 已知

- 17B 继续：流程与角色、插件与 Skill、权限与出站；安装/升级的真实扩展中心归第 18 步，本步先呈现已装列表与固定骨架。
- 模型测试按钮会发起真实 provider 请求；冒烟不调用真实模型，避免冒用密钥/联网。
