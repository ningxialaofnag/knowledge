# 2.0.93 工程记录（2026-12-29）：修正对话去重——复用现存规范副本 + 按会话头清磁盘副本

## 现象（2.0.92 飞到飞牛后）
- 2.0.92 在 `organizer._organize_conversations_locked` 加的去重没删掉任何重复副本；`DSH/2026/` 里 6 个会话反而每次整理各多一个 `(N)`（2.0.92 同步后从 (2)(3)(4) 变成 (3)(5)）。
- 台账里这些行的 `previous_paths` 都记着 `整理库/对话记录/dsh/2026/…md`（2.0.89 已迁走的目录），每次追加的行 `doc_id` 相同、`organized_path` 却是新的 `(N)`。

## 根因
1. `organizer` 取“上次整理路径”用同一 `(origin_id, session)` 台账的最后一行；该行指向已不存在的 `dsh/` 旧目录，`old_exists=False` → 走“新文件”分支，`target` 已存在 → `_conv_unique_path` 生成新 `(N)`。写入 `previous_paths` 的又是那条已废路径，形成循环。
2. `_index()` 按 `doc_id` 索引（同一内容 sha 只有最后一条台账行可见），所以按 `idx.values()` 做去重扫不到磁盘上的其他副本文件。

## 修法
- `organizer.py` `_organize_conversations_locked`：
  - 旧路径选择：① 台账行指向 `base_folder/fname`（规范文件名）→ 用它；② 否则若规范文件名文件已存在 → 直接复用它（`prev=None, old_rel=canonical_rel`）；③ 否则在台账行里选指向仍存在文件的（同目录优先，取最后一条）；④ 都没有才沿用最后一行（只作历史记录）。不再因为指向已迁走路径的台账行而新增 `(N)`。
  - 清理：除按台账行清外，遍历 `整理库/对话记录` 下所有 `.md`，读头部 1500 字找 `会话：\`<sid>\``；属于本次 `groups` 的激活会话、但路径不在 `active_paths` 的受管副本删除；没有会话头的文件（PDF 转写）与来源不明的旧副本不动。
  - 保留 2.0.92 的空目录自底向上清理。
- 测试：`tests/test_organizer.py` 新增“旧台账指向不存在的目录时复用规范副本不新增 (2)”，35 项。

## 验证
- `tests/test_organizer.py`：35 passed, 0 failed。
- 2.0.93 飞牛部署实测见下。
