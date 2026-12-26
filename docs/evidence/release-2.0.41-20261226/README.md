# 知识中枢 2.0.41 发布与本机升级证据（S-633 续：网关实际路径）

日期：2026-12-26 22:10–22:19（Asia/Shanghai）

## 修了什么

2.0.40 真实编译成功后 `/api/stats` 立刻是 38 节点 / 87 边，但 `GET 8765 /api/nebula/meta`
连续 10 次仍 16/25，直到 180 秒 TTL 过期才刷新。排查（`agent.log` 有 400+ 条
`/api/nebula/meta` 请求、旧站 `app.log` 自升级后没有）：**8765 网关把 `/api/nebula/*`
路由给新智能体 8768，用的是 `kb-next/src/langbot/pkg/product/web_user/nebula_data.py`
副本**，2.0.40 只改了根目录旧站副本。且其 `legacy_graph.get_graph()` 另有 10 秒时间窗
缓存，后台重算撞进窗口会把旧图当新底稿（此时 nebula 已记下新文件键，会继续错到 180 秒）。

- `kb-next/.../web_user/nebula_data.py`：补同一 `_graph_key()`（`kb_core.knowledge.wiki_compiler.GRAPH_FILE`
  的 mtime_ns+size）与 `_stale(age)`；`_build_store()` 记下构建时文件键；`payload()/payload_js()`
  文件键变了按过期处理（旧底稿先发、后台重算）。
- `kb-next/.../web_user/legacy_graph.py`：`get_graph()` 缓存键增加 graph.json 文件键
  （`_graph_file_key()`），文件被编译子进程改写即重读；10 秒时间窗只在文件没变时生效。
- 新增 `kb-next/tests/product/test_nebula_cache_kbnext.py` 2 条。

## 测试与门禁

- `test_nebula_cache_kbnext.py`：旧代码 2 failed（无 `_graph_key`；legacy_graph 10 秒窗内不重读）
  → 修后 2 passed；ruff clean。
- 全量 `kb-next/scripts/check.sh`：**1491 passed + 180 passed**（71s，0.80GB，CPU 100%，rc=0）；
  integrity OK；secret_scan 阻断 0；`git diff --check` rc=0。

## 发布物

- 版本 `2.0.41`，发布提交 `961f6a6c076d97cb3deee3c78d558936368f6beb`，tag `v2.0.41`。
- 壳 SHA-256 `7d51880e7c4258b49a4b6722aa020c984149ffe674b27106b94775f5a8c49028`（410,192 B）。
- FPK：`87,345,315 B`，SHA-256 `3bfe865154aefdfce7ad7f4bdf8c8ed1dd3efe1c48149fcffa8f7288d209ac88`。
- DMG：`52,452,621 B`，SHA-256 `37cbb46b1d9b5aba0f4fe85afcf74241e1560565d0590df5b77f22ad467d825b`；
  strict rc=0、dangling=0、Info.plist 2.0.41、payload 两份 nebula_data 与 legacy_graph 均含修复。
- GitHub release 498486541 / Gitee 1520494；两站旧发行版 v2.0.40 已清。
- 发布 / 推送细节：`release-upload.log`、`push-and-tag-replace.log`。

## 本机升级与生产复核

- 官方自升级操作 **`20261226-221529-386d45`**：2.0.40 → 2.0.41 done；`/api/about` = 2.0.41 / 961f6a6c0。
- 三处壳 SHA 一致 `7d51880e…`（`launcher-hashes-after.txt`）。
- 22:16:37 首次 `GET 8765 /api/nebula/meta` → 38/87，ts=1798294598（建缓存）。
- 22:16:39 `compile_docs limit=1` → 22:16:51「成功1 失败0 节点43 边92」。
- 22:18:39（距缓存 **121 秒 < 180**）首次 GET 仍 38/87 → **1 秒后** 22:18:40 即 43/92，
  ts=1798294719；不再等 180 秒 TTL。`meta-before-compile.json` / `meta-after-compile.json`。
- 22:19:34 第二次 `POST compile_docs` → 409，`ps` 显示 17039 为 `<defunct>` 僵尸 →
  **S-634**，见 `docs/evidence/compile-real-20261226/s634-zombie-409.txt`，2.0.42 修。
