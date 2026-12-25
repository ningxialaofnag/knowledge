# W-54 / S-561：历史技能来源 URL 的显式前进清洗（备份 + 审计 + 回滚）

- 结论：**已实现并验证**（默认干跑、`--apply` 才写；本机已安装 2.0.0 数据只读干跑**候选 0、数据未改**；未访问/未对 NAS 或其它部署执行）。
- 日期：2026-12-26；分支 `sync-055`；版本 2.0.0；开工 HEAD `3a68c24c`；工作区干净。
- 文件：
  - `kb-next/src/langbot/pkg/product/skill_url_cleanup.py`（新）
  - `kb-next/scripts/cleanup_skill_source_urls.py`（新）
  - `kb-next/tests/product/test_skill_url_cleanup.py`（新，8 用例）
  - 台账/HANDOFF/汇总文档与本目录证据

## 现象与根因

W-03 只阻止新写入与新响应泄漏；修复前已落库的 `source_url`（`kbx_skill_install` / `kbx_skill_version` / `kbx_audit_log.detail` 顶层 `source_url`）以及旧 `skill_transforms/<id>/manifest.json` 原文仍可能带 query/fragment/userinfo。此前没有可重跑的前进清洗入口，且审计证据不能静默改写。

## 修法

- **清洗范围**：`kbx_skill_install.source_url`、`kbx_skill_version.source_url`、`kbx_audit_log.detail` JSON 顶层 `source_url`、`skill_transforms/<id>/manifest.json` 顶层 `source_url`；规则与 `sanitize_source_url` 同一口径。只改这些值，不动其它字段/表/服务/版本；不随启动自动执行。
- **干跑默认**：默认只读连接（`mode=ro`）统计候选，不写任何数据；CLI 缺省 `dry_run=True`，仅加 `--apply` 才写。
- **备份 + 审计**：`--apply` 在同一 `BEGIN IMMEDIATE` 事务内先把原始值写入同库表 `kbx_skill_url_cleanup_backup`（`run_id` / `target_kind` / `target_name` / `row_key` / `field` / `original_value` / `cleaned_value`），再改写；transform manifest 用临时文件 + `os.replace` 原子改写；随后在 `kbx_audit_log` 追加一条系统级审计（`workspace_uuid`/`instance_uuid` 为空，`action=skill.source_url.cleanup`，detail 含 `run_id`、`rule`、`counts`、`total_rows`、`backup_table`、`backup_db`、`executed_at`）。manifest 写失败或提交失败会回滚事务并恢复已写 manifest。
- **幂等**：只有 sanitize 后与原值不同的行/文件才进候选；无候选时事务回滚、不建备份表、不写审计；重跑命中 0 行。
- **旧库兼容**：缺表/缺列写入 `report.skipped` 跳过（旧库无 `source_url` 列仍可清洗其它表）；空库 0 候选不报错；候选 > 0 但没有可用 `kbx_audit_log` 时 `blocked` 拒绝改写（不静默改审计）。
- **回滚**：`rollback_skill_url_cleanup` / CLI `--rollback RUN_ID --apply` 按备份恢复原值或原 manifest 文本；只在当前值仍等于清洗后值时才恢复，否则记冲突跳过（不覆盖清洗后的新改动）；已是原值记 `already_original`；幂等；成功回滚追加 `skill.source_url.cleanup.rollback` 审计。
- **CLI**：`kb-next/scripts/cleanup_skill_source_urls.py`，`--db` / `--transforms-root` 可指定（缺省按已安装数据的 `data/product` 口径），`--json` 输出机器可读报告。

用法（在部署环境由维护者显式执行；本次未对其它部署执行）：

```bash
# 1) 只读干跑（缺省）
python kb-next/scripts/cleanup_skill_source_urls.py --db <.../data/product/langbot.db>
# 2) 显式执行：备份原值 → 规范化 → 追加清洗审计
python kb-next/scripts/cleanup_skill_source_urls.py --db <.../data/product/langbot.db> --apply
# 3) 按 run_id 回滚
python kb-next/scripts/cleanup_skill_source_urls.py --db <.../data/product/langbot.db> --rollback <RUN_ID> --apply
```

## 先红 → 后绿（证据在本目录）

| 步骤 | 命令 | 结果 | 文件 |
|---|---|---|---|
| 先红 | `pytest tests/product/test_skill_url_cleanup.py -q`（新模块未建时） | `ModuleNotFoundError: ... skill_url_cleanup`，1 error | [test-red.txt](test-red.txt) |
| 定向绿 | 同上（模块/CLI 已建） | **8 passed** | [targeted-green.txt](targeted-green.txt) |
| 相关工作流回归 | `test_skill_url_cleanup + test_skill_meta + test_skill_install + test_skill_auto_install + test_skill_management + test_skill_naming` | **92 passed** | [related-green.txt](related-green.txt) |
| Lint | `ruff check` 新模块 + CLI + 新测试 | **All checks passed!** | [ruff.txt](ruff.txt) |
| 全量门禁 | `UV_NO_SYNC=1 bash kb-next/scripts/check.sh` | **1426 passed + 173 passed，CHECK_RC=0**（此前基线 1418+173，本次 +8） | [full-check.txt](full-check.txt) |
| 本机已装数据只读干跑 | CLI（不带 `--apply`），DB=`~/Library/Application Support/知识中枢/data/product/langbot.db` | **候选数 0**；install=0/version=0/audit=0/skill_transforms=missing_dir；DB sha256 前后一致 `fbd1cd8c…fe6b1ae` | [installed-dry-run.txt](installed-dry-run.txt) |

## 回归覆盖（8 用例）

1. 干跑只统计不改：DB 字节、manifest 文本不变，无备份表、无新增审计；候选 install/version/audit/transforms 各 1。
2. 显式清洗 4 处目标：只改 `source_url`，其它列/字段不变；备份 4 行保存原文；追加 1 条系统级清洗审计；本就干净的行与非法 JSON 审计行不动。
3. 幂等：二次运行 0 候选、无新增备份/审计、manifest 不变。
4. 回滚：4 处原值/原 manifest 文本恢复，追加回滚审计；二次回滚 `already_original=4`、无新增审计；回滚后可再次清洗。
5. 冲突保护：清洗后被改动的一行不被回滚覆盖（`restored=3, conflicts=1, reason=changed_since_cleanup`）。
6. 老库缺表/缺列跳过；候选 > 0 但缺审计表时阻断（`kbx_audit_log_missing`，不改任何数据）；空库 0 候选不报错。
7. 旧库缺 `source_url` 列时仍可清洗其它表并写审计。
8. CLI 默认干跑不改数据；`--json --apply` 才清洗（4 处）。

## 边界与待决

- **未访问/未修改 NAS 或其它部署，也未在其上执行迁移**；是否对其它部署/旧备份执行清洗、审计原值备份的保留期限，仍待用户决定（工具已可用，执行时默认干跑）。
- 未做 S-566 B（公开历史重写）；未推送、未打包、未重启/升级生产、未改版本（2.0.0）。
- 备份表会保存原始 URL 原文（可能含敏感 query）以便回滚；确认不再回滚后，是否清理备份表由数据保留政策另行决定（本次未自动删）。
