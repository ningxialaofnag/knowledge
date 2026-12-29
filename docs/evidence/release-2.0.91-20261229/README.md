# 2.0.91 工程记录（2026-12-29）：补上对话旧年份副本迁入与假软件名清理

## 现象（2.0.90 飞牛实盘验证发现）
- 2.0.90 部署后强制同步（`补对话来源软件 18053 条` 等已在 2.0.89 做过；2.0.90 重新整理）后，`整理库/对话记录/2025/` 仍有 1 份、`2026/` 仍有 25 份豆包/WorkBuddy 副本；`豆包/`、`WorkBuddy/` 目录没出现。
- 空的假软件目录 `dsh/`、`kevin/`、`node/`、`test/`、`test2/` 仍在（2.0.90 新逻辑把 5 个 DSH 会话归到 `DSH/` 后有 6 份，但这 5 个空目录未清理）。
- 猜测/根因：`organizer.py` 在写入前判断 `old_same` 与 `sha` 相同就 `skipped += 1; continue`，但豆包/WorkBuddy 的来源行本来就写着“豆包”/“WorkBuddy”，正文与已整理副本完全一致，所以被跳过，没有走到迁目录的代码；旧年份目录自然保留。
- `dsh_conv_sync.backfill_app_labels()` 只对非空 `app` 写 `app_label`，2.0.89 已写入按天 JSON 的 `app_label=bucket/test/kevin` 等无法清除，organizer 继续按假软件名分目录（好在新路径解析为空后这些会话归 DSH，但 app_label 残留）。

## 修法
- `organizer.py`：sha 相同的跳过条件加 `os.path.realpath(old_same) == os.path.realpath(dst)`；旧路径与新目标不同时继续走正常写入新文件、清理旧副本、更新台账流程。
- `dsh_conv_sync.py`：`backfill_app_labels` 记录所有会话 key 的解析结果（含空串）；`app == ''` 且旧消息有 `app_label` 时 `pop` 并计数写回按天 JSON。
- 测试：
  - `test_organizer.py` 新增“旧年份目录副本重新整理时迁入软件目录”：把已整理的 WorkBuddy 副本移回 `整理库/对话记录/2026/` 并改台账 organized_path，再整理，断言新路径存在、旧文件消失。32 passed, 0 failed。
  - `test_conv_labels.py` 新增“回填来源软件时清掉旧版写错的假软件名”：把 DSH 消息 app_label 设为 `bucket`，回填后全部清空。51 passed, 0 failed。
- 其他套件：test_organizer_manage 35/0、test_conv_sources ALL PASS。

## 2.0.91 部署验证
（部署完成后追加）
