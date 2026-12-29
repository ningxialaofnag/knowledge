# 2.0.90 工程记录（2026-12-29）：对话归档彻底按来源软件分文件夹

## 现象（2.0.89 飞牛实盘验证发现）
- `整理库/对话记录/` 里仍残留 `2025/`（1 份）、`2026/`（25 份）、`未标日期/`（1 份）年份文件夹：`2026/` 全是豆包和 WorkBuddy 会话，没有按来源软件分。
- DSH 会话在临时目录/家目录根/隐藏目录的，被解析成 `test`、`test2`、`node`、`kevin`、`dsh` 等假软件目录。
- 会话副本来源行重复软件名：`> 来源：本机 Mac · DSH · 文砚 · 文砚`。

## 修法
- `organizer.py`：`app_label` 为空时按 `conv_sources.classify(sid)` 分组：`doubao→豆包`、`babi→WorkBuddy`、`dsh→DSH`、`other→其他`；来源行原本已含软件名（按 `·` 分段匹配）时不重复追加。
- `dsh_conv_sync.py`：`app_label_from_session_path()` 只认 `Users/kevin/<项目>` 且非隐藏目录；`/tmp`、`/private/tmp`、家目录根、隐藏目录返回空串（整理时归 DSH）。
- `conv_sources.py`：`classify()` 把 `workbuddy:` 前缀也归 `babi`。
- 测试：`test_organizer.py` 更新目录断言并新增 DSH 软件目录/归 DSH/来源行不重复三项；`test_conv_labels.py` 目录断言改为 `WorkBuddy/<年>`、`bucket` 目录不再当软件名；其余套件同步。

## 验证
- `tests/test_organizer.py`：31 passed, 0 failed。
- `tests/test_organizer_manage.py`：35 passed, 0 failed。
- `tests/test_conv_labels.py`：50 passed, 0 failed。
- `tests/test_conv_sources.py`：ALL PASS。
- 飞牛 2.0.89 部署与迁移实测（2026-12-29 17:00）：
  - 旧地址：2.0.87 → 覆盖 2.0.89 并重启，`/api/version` 返回 `version: 2.0.89`，状态 running；升级前程序目录备份 `/tmp/kb-backup-2088.tgz`（201,061,021 B）。
  - 旧分类目录迁移（以 kb-agent 身份运行 `migrate_legacy_layout(sync_index=True)`）：`moved=2400, deduped=1, failed=0, dirs=6, retagged=2400, deleted=1, errors=0`，耗时 186.3s；迁移前 `外部采集/` 共 2401 份，迁移后该目录不存在；六个分类目录合计 2400 份（行业标准 1146、学术文献 942、法律法规 14、技术规范 245、政策 26、制度 27，不含 6 份来源台账）。
  - 索引：迁移前向量库 `外部采集/` 来源块 5490 → 迁移后 0；新目录块数 行业标准 1624、学术文献 3117、法律法规 151、技术规范 268、政策 164、制度 160。
  - 对话来源软件回填：`补对话来源软件 18053 条`，强制同步 `done 8.7s 会话 51 个 已入库块 5543 新消息 0`。
  - 升级前备份：`/tmp/kb-legacy-dir-backup-2089.tgz`（旧分类目录 1,984,093 B）、`/tmp/unlisted-before-2089.json`。

## 2.0.90 部署验证
（部署完成后追加）
