# S-616 / S-617 / S-620 / S-621 / S-623 实施与离线验证（2026-12-26）

本文件记录代码实施与离线验证；**2.0.25 发布、真实本机迁移和整理回填已完成**，见 [release-2.0.25-20261226/README.md](../release-2.0.25-20261226/README.md)。

## 已完成

- **S-616 统一知识存储根目录**：`storage_root.py`；`KB_KNOWLEDGE_ROOT`/`KB_STORAGE_ROOT` 环境变量与应用级 `知识存储位置.txt` 指针；根标记；固定子目录；`/api/storage/status`；设置页根目录只读卡片。
- **启动顺序与回退**：安装器全新安装先选知识根并保存，之后才显示模型配置；AppShell 在启动前校验根存在/可写，`mac/kbctl`、`env.mac.sh` 不回落；根无效时不建挂载点/不写程序目录。
- **路径收口**：`mac/env.mac.sh` 统一派生旧站/新智能体/外部采集/对话/日志/导出/agent 等变量；`config.py`、`config_manager.py`、`extlib/config.py`、`kb-next/src/kb_core/config.py`、`stability.py`、`content_guard.py`、`kb_collect.py`、`conv_import_doubao.py`、`upload_handler.py`、`web_ext.py`、`requeue_ocr.py`、`tools/classify/*` 跟随根；`workdir.set_primary` 在根模式下拒绝把主文档目录改到根外。
- **S-616 复制迁移**：`storage_migrate.py --to <root> --dry-run/--apply`，支持 `--old-base`、`--pointer`；安装器旧版可点「复制迁移旧数据」。只复制不移动不删除，逐文件 SHA-256，目标冲突不覆盖，不迁 runtime/模型/更新缓存。
- **S-621 文件类型**：`knowledge_types.py` 固定可复制类型：`docx/doc/wps/pdf/pptx/xlsx/md/markdown/txt/csv/html/htm`；`dirsync.DOC_EXTS` 复用；迁移对原件/收件箱/导出只复制认识类型，跳过 zip/ini/png/.DS_Store 等；外部采集只保留认识类型原件与 `manifest.json`/`_index.json` 台账；整理器拒绝非知识类型。
- **S-617 入库即整理**：`organizer.py`；固定 9 大类 + 年份；标题/正文/来源关键词规则；低置信度或读不出正文进 `待确认/<原因>/`；同 SHA-256 复用整理副本，同名不同内容加 `(2)`，原件不动；台账 `<root>/系统数据/整理/manifest.jsonl`；`bulk_ingest`（文本层与 OCR 成功）、`extlib.collector`（采集入库后）、`dsh_conv_sync`（对话归档后）触发；对话 JSON 生成 `整理库/对话记录/<YYYY>/*.md`。
- **S-620 WorkBuddy 选择**：`wb_conv_export.py` 增加本机候选、`workbuddy_sources.json`、`--list-sources/--select`；只读选中目录；空选择不回退自动发现；设置页弹框与安装器卡片；不接云端 API。
- **S-623 跨设备来源**：`remote_sources.py`，挂载目录或 SSH 只读拉取；staging 在 `<root>/系统数据/远程同步/<id>/home`；只拉 WorkBuddy `projects/*.jsonl` 和 DSH `session.v4.jsonl.zstd`；失败保留上次副本；`wb_conv_export`/`dsh_conv_sync` 合并本地+远程 staging；设置页「跨设备来源」增删改/拉取/状态；豆包仍走登录后服务端同步。
- **S-622**：多个 WorkBuddy/多个 DSH 的会话改名/备注需求已登记 `docs/ISSUES.md`，本轮未实现（用户说不一定今晚做完）。

## 离线验证

| 回归 | 结果 |
|---|---|
| `tests/test_storage_root.py` | 39 passed, 0 failed |
| `tests/test_storage_migrate.py` | 26 passed, 0 failed |
| `tests/test_organizer.py` | 28 passed, 0 failed |
| `tests/test_workbuddy_sources.py` | 8 passed, 0 failed |
| `tests/test_remote_sources.py` | 15 passed, 0 failed |
| `tests/test_conv_sync_simplify.py` | 35 项通过 / 0 失败 |
| `tests/test_wb_live_sync.py` | 15 通过 / 0 失败 |
| `tests/test_workdir.py` | 43 通过 / 0 失败 |
| `tests/test_dirsync.py` | 29 通过 / 0 失败 |
| `tests/test_config_env_1212.py` | ALL PASS |
| `tests/test_paths_env_1212.py` | ALL PASS |
| `tests/test_upload_types.py` | UPLOAD: OK（25 通过 / 0 失败） |
| `UV_NO_SYNC=1 ./kb-next/scripts/check.sh` | 1479 passed + 180 passed，rc=0（75.53s + 2.81s） |
| `./venv/bin/python tools/pycheck.py` | OK：554 个文件 |
| `bash deploy/check_release_integrity.sh . source` | OK（2.0.24） |
| `./scripts/kb_ver.sh --check` | ✓ 2.0.24 一致 |
| Swift `swiftc -typecheck` | Installer RC=0 / AppShell RC=0 |
| 模板内联 JS `node --check` | 4 个 block 全部通过 |

> 说明：`tests/test_config_env_1212.py` 与 `tests/test_output_dir_portable.py` 依赖本机 `/vol2` 或 `/private/var` 真实临时路径；本次用 `TMPDIR=$(realpath $TMPDIR)` 跑配置回归以避开 macOS `/var` 符号链接差异。`test_output_dir_portable.py` 的“飞牛共享盘”用例在本机无 `/vol2` 时本来就失败，未把它算通过。

## 明确未做 / 待验证

1. ~~尚未发布 2.0.24，尚未执行真实本机旧数据迁移~~ → 已完成：2.0.25 已发布并升级，本机已迁移到 `/Users/kevin/知识中枢资料`；见 release 证据。
2. **真实 NAS 跨设备拉取未测**：NAS 现在坏且在海南、网络不可达；仅用本地假远端目录验证了挂载目录拉取、staging、离线保留与配置校验；SSH 未对真实 NAS 执行。
3. ~~**S-622 会话改名/备注未做**~~ → 后续已实现并随 2.0.26–2.0.30 发布（生产 27919 条 / 重复 0）；见 `docs/evidence/release-2.0.30-20261226/README.md`。
4. **S-617 手动手动重分类/回滚界面未做**；第一版做到固定分类、幂等、冲突/待确认、台账。
5. 旧位置仍保留旧数据（不删）；生产新写入已切到知识根，已在 release 证据中核验。
