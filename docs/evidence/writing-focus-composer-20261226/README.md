# 智能写作输入框焦点修复（S-629）

用户 2026-12-26 反馈“方框带圆框，好丑”。

## 过程与根因

1. **2.0.35 生产先红**：`check_writing_composer.py --widths 1440` 测到内层 `#input` 的 outline 为 `solid/2px offset=2px`（外层已有圆角蓝色焦点环）；红录像在 `red.log` / `red/result.json` / `red/composer-1440.png`。
2. **2.0.36**：在 kb-next 的 `a11y.css` 中仅取消 `#box > #input` 的 outline/box-shadow，更新缓存号；但升级后浏览器仍红（所有宽度/独立/嵌入均报方框）。
3. **2.0.37 真正根因**：网关把 `/writing` 的 4 个样式（`cosmos-agent.css`、`agent-light.css`、`agent-embed.css`、`a11y.css`）交给旧站；8765 的 a11y.css 是旧 2087 字节，没有新规则，8768 的 kb-next 文件是 2750 字节且有规则。网关只修路由，新增测试解析 writing.html 全部样式表，漏一个即失败。

## 修复后

- 8765 的 `a11y.css` 为 2750 字节，包含 `#box > #input:focus/focus-visible` 清 outline 规则；`writing.html` 链接带 `?v=20261226a`。
- `check_writing_composer.py --url http://127.0.0.1:8765`：10/10 PASS（1440/1024/768/390/320 × 嵌入/独立），全部 `outline-style=none`、`outline-width=0px`、`boxFocusRing=true`。见 `green.log`、`green/result.json`、`green/composer-1440.png`。
- 用户可见效果：输入框内层方框消失，只保留圆角输入卡的蓝色焦点环；实际截图 `green/composer-1440.png`。
- 网关回归：先红 1 failed（`gateway-red.txt`）→ 修后 1 passed（`gateway-green.txt`）。

## 范围

只改 CSS/模板缓存号/网关静态路由与对应测试，不改输入、发送、技能、模型选择等写作逻辑；NAS/Hnas 未动。
