# 2.0.83（2026-12-29）：对话同步入库遗漏修复（豆包未入库 + 小蜜来源前缀错位）

## 现象
盘点同步来源时发现：
- 飞牛知识根 `原件库/对话/豆包导入` 有 45 个豆包导出 md，`对话记录/` 里 416 天共 13560 条 `doubao:` 消息，但 LanceDB `wiki_engine.all_sources()` 中「对话」来源 3069 个全部是 `对话/dsh/...`，豆包来源为 0。
- `xiaomi:`/`bus` 会话虽然入库，但 source 前缀是 `对话/dsh/...`，而写作模块取素材的 `convfetch.SOURCE_ALIASES` 按「小蜜/巴比/WorkBuddy」找的是 `对话/xiaomi`，按来源点名永远取不到。

## 根因
`dsh_conv_sync.py::chunk_and_ingest` 的会话过滤写死为 `sid.startswith('dsh:') or sid == 'bus' or sid.startswith('xiaomi')`，漏了 `doubao:`；且所有来源统一拼成 `对话/dsh/{day}#{tag}-{k}`，与写作取素材的来源别名不一致。

## 修法
- 过滤条件加入 `sid.startswith('doubao')`。
- 来源前缀按会话类型区分：DSH → `对话/dsh`，豆包 → `对话/豆包`（tag=`db`+sha1(sid)[:6]），小蜜/WorkBuddy/bus → `对话/xiaomi`。
- 迁移：`chunk_and_ingest` 发现 state 里旧的 `对话/dsh/...#xm*`、`...#bus-*` 键时，先 `wiki_engine.delete_source` 删除旧块并从 state 移除，再按新前缀重灌（幂等）。

## 验证
- `venv/bin/python tests/test_conv_ingest_sources.py`：6 项检查全部 ok（dsh/豆包/小蜜前缀正确、旧前缀清理、重复运行不新增、state 记录）。
- `py_compile dsh_conv_sync.py` 通过。
