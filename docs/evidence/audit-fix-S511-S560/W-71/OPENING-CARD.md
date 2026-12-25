# W-71 开工卡 / S-585：写作输入框右侧「模型设置」做成明显可点的按钮

- 时间：2026-12-26 07:32（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `2194f7cb`（W-70 后）；版本 2.0.4；工作区含 W-70 已提交改动。
- 依据：用户 2026-12-26 07:16 点名「写作那个文字录入框右边儿的那个模型设置的点不动，那个地方也有问题」。ISSUES **S-585**。W-70 已单独提交，本条只修写作输入框的模型入口。
- 只改：`kb-next/src/langbot/templates_user/writing.html`（入口按钮结构、样式、点击逻辑、加载失败不禁用）、`kb-next/src/langbot/static_user/ui-v2/agent-premium.css`（入口基础样式）、`kb-next/tests/product/test_step16_user_shell.py`（旧断言「管理模型」→「模型设置」）、新增 `kb-next/tests/product/test_writing_model_manage.py`。
- 不改：模型设置页（W-70 已改）、`/api/chat/models` 接口、模型选择/会话保存语义、旧站外壳、生产/版本。

## 现状（07:16 生产实拍）

- 写作页（`writing.html` 产物）在输入条右侧有：`模型` 标签（11px）、`<select id="modelSelect">`（实测 153×30、11.5px）、`<a class="model-manage" ...>管理模型</a>`（**仅 46×25px 的小文本链接**，10.5px，无边框无图标），再右是 `Enter 发送` 和发送按钮。
- `@media (max-width:560px)` 把 `.model-manage` 整个 `display:none`；窗口窄到 iframe ≤560 时入口直接消失，只剩 96px 宽的 select。
- 链接硬编码 `href="/?page=settings#agent_model"`，未走 `window.KB_ROOT`（NAS 子路径部署会指错）。
- `/api/chat/models` 失败时 `loadModels()` 把 select 设为 `disabled=true` 且只留空值，用户会觉得「点不动」。
- 实测 1440/1180/1024/900/800/700/640/600 宽下链接可被点中（elementFromPoint 是自身），560/390 下 `display:none`；所以问题是「入口小 + 窄屏消失 + 失败变灰」，不是点击事件被遮挡。

## 修法（本轮实施）

1. 把链接改成 **34px 高、带齿轮图标 + 文字「模型设置」、有边框的胶囊按钮**（与「素材」「技能」同风格）；字号 13px、`font-weight:600`，`aria-label="模型设置"`，`title` 说明用途。
2. 窄屏（≤560px）**不再隐藏**：只隐藏文字标签与「模型」标签，保留 34×34 的齿轮按钮；select 宽度 120px。
3. `modelSelect` 高度 34px、字号 13px、min-width 190px（宽屏）；读取失败时保持 select 可用（默认项仍在），标题提示失败原因，不再 `disabled`。
4. 点击入口：JS 计算 `window.parent.KB_ROOT || window.KB_ROOT || '/'` → `...?page=settings#agent_model`，写回 href；点击时如存在 parent 则导航 parent，否则自身（兼容旧壳 iframe / 新产品壳 / 子路径部署）。
5. 旧断言「管理模型」同步改「模型设置」。

## 验收

- 静态回归 `test_writing_model_manage.py` + `test_step16_user_shell.py` + W-70 相关测试通过；`node --check` 不适用于 HTML，内联 JS 通过浏览器实跑与审计验证；全量 `check.sh`；ruff；secret_scan。
- 隔离实例浏览器（1440 / 900 / 700 / 560 / 390 宽）：`#modelManage` 在每档均可见、可点、`elementFromPoint` 命中自身、rect 高约 34px；点击后旧壳 `CURRENT_PAGE=settings / SET_SEC=agent_model` 且 iframe src 指向新模型页；窄屏只隐藏文字不隐藏按钮；`#modelSelect` 读取失败被 mock 时不再 disabled（可用测试隔离验证）。
- 生产 2.0.4 不动；发布随后按 **2.0.5** 流程做。
