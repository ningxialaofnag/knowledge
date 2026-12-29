# 2.0.89 工程记录（2026-12-29）：分类目录迁移接入自动触发与索引同步

## 现象
2.0.88 已经把外部采集分类目录改成文档库根的六个文件夹（学术文献/技术规范/行业标准/法律法规/政策/制度），并提供了 `migrate_legacy_layout()` 旧布局迁移，但：
- 该函数只有测试在调用，`extlib/collector.py` 的采集入口从未触发它——升级后的实盘里 `我的文档/外部采集/<类>/<来源>/<文件>` 不会自动迁走；
- 迁移用 `os.replace` 直接搬文件，向量库、知识页、编译/入库状态、图谱与下架名单里仍记着旧 `外部采集/<类>/<来源>/<文件>` 路径，2400 多份文件搬完后检索会命中大量指向不存在路径的旧来源。

## 修法
- `extlib/kbdirs.py`
  - `migrate_legacy_layout(sync_index=True)` 记录并返回 `moves`（旧相对路径→新相对路径）与 `deduped_old`（同内容重复被清理的旧路径）。
  - 新增 `_sync_index_after_migration(moves, deduped_old)`：对每个迁移文件调用 `fileops._retag(old, new)`（改向量库 source、知识页 source、编译/入库状态），`graph_tools.notify_moved(old, new)` 改图谱节点，`unlisted` 里若有旧路径则替换为新路径；重复副本的旧来源用 `wiki_engine.delete_source(old)` 删除；刷新 insights 与 fileops 缓存。单条失败只记 `errors` 与日志，不影响文件已迁移。
- `extlib/collector.py`：`run()` 开头检测 `我的文档/外部采集/` 是否存在，存在就调用 `migrate_legacy_layout(sync_index=True)`，再 `ensure_dirs()`；没有旧目录时立即返回。整段单独 try，不挡采集。
- `tests/test_extlib.py`：迁移用例改为 `sync_index=False`（不碰真实索引）并断言 `moves` 旧→新路径映射；251 项全过。

## 验证
- `venv/bin/python tests/test_extlib.py`：通过 251 项，ALL PASS。
- `venv/bin/python -m py_compile extlib/kbdirs.py extlib/collector.py`：通过。
- 旧对话副本迁移手工验证：先无来源软件整理出 `整理库/对话记录/2026/2026-12-29 旧副本 (58f684).md`，再补 `app_label=看谱软件` 并重新整理，只剩 `整理库/对话记录/看谱软件/2026/2026-12-29 旧副本 (58f684).md`，旧副本被删除。

## 发版/部署
（构建与飞牛部署结果见下方追加）
