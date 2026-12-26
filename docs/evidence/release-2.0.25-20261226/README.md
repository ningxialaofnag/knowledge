# 2.0.25 发布与本机真实知识根迁移（2026-12-26）

## 版本/产物

- 版本：**2.0.25**，提交 `bbd50600de4ff0e317160b2ae9c2f8e98e533dca`，tag `v2.0.25`
- GitHub release **498179301**；Gitee release **1518426**；两站各两附件，旧 v2.0.24 已清理
- DMG **59,376,330 B**，SHA-256 `516bbf1f8ed4f6cad178f893e60d498eafcaf200e2b5f63fbdafa57966fb39b`
- FPK **88,139,256 B**，SHA-256 `ff496ad372eb5374c9d6558ab319f7cbdef0686b05f2cec371be06b6286aedd6`
- 哈希/大小见 [artifacts-sha256.txt](artifacts-sha256.txt)
- 本机官方自升级：`20261226-160433-20e31a`，2.0.24 → **2.0.25 done**；生产 `/api/about` = 2.0.25 / `bbd50600`（[prod-about.json](prod-about.json)）

## 本机真实迁移（S-616）

- 旧数据：`~/Library/Application Support/知识中枢`（旧程序数据目录）与旧工作目录 `/Users/kevin/知识库文档`
- 新知识根：**`/Users/kevin/知识中枢资料`**；指针 `~/Library/Application Support/知识中枢/知识存储位置.txt`
- 停止生产服务后执行 `storage_migrate.py --old-base <旧 Application Support/知识中枢> --to /Users/kevin/知识中枢资料 --pointer <.../知识存储位置.txt> --apply --json`
- 复制前 dry-run（服务仍在跑）：4513 个文件 / 535,348,875 B（[migrate-dry-run.json](migrate-dry-run.json)）
- 停服务后实际复制：**4507 个知识/系统文件 / 535,309,484 B，逐文件 SHA-256 校验一致，6.5s**；目标原本已有 0 个文件，旧数据一个不删（[migrate-apply.json](migrate-apply.json)）
- 迁移清单：`/Users/kevin/知识中枢资料/系统数据/迁移/manifest-20261226-155711.json`
- 旧数据仍保留：`~/Library/Application Support/知识中枢/data` 与 `/Users/kevin/知识库文档` 仍在。
- 只复认识的知识类型（`knowledge_types.py`）；系统索引/config/对话 JSON/台账按系统数据迁移；runtime、模型、更新缓存不迁。
- 迁移后 config 旧绝对路径改写：`系统数据/conv_sync.json`、`doubao_sync_state.json`、`config/system.json` 三份；`doubao` 来源现在指向 `/Users/kevin/知识中枢资料/原件库/对话/豆包导入`，上传目录/收件箱也在根内。

## 整理库回填（S-617）

`organizer.py --root /Users/kevin/知识中枢资料 --external --json`（停/启服务后执行）：

- 处理 658 个原件/采集文件：`done 304`，`skipped 271`（同 SHA-256 复用），`pending 83`（低置信度或正文读不出进待确认），`errors 0`
- 对话归档：23 个会话生成整理 Markdown；整理库当前共 **410** 个文件
- 台账：`/Users/kevin/知识中枢资料/系统数据/整理/manifest.jsonl`
- 根目录下已见 `整理库/方案报告/2022、标准规范/2021+、政策法规/...、会议纪要/2021、对话记录/2025+2026、待确认/...`
- 完整日志：[organizer-backfill.log](organizer-backfill.log)

## 启动后核验

- `GET /api/storage/status`：`configured=true usable=true root=/Users/kevin/知识中枢资料 issues=[]`，全部 paths 存在可写且都在根下（[prod-storage-status.json](prod-storage-status.json)）
- 生产 app 进程环境：`KB_KNOWLEDGE_ROOT=/Users/kevin/知识中枢资料`、`RAG_DATA_DIR=<根>/系统数据`、`RAG_WORKDOCS_DIR=<根>/原件库/我的文档`、`KB_LOG_DIR=<根>/日志`
- 生产 `/api/config` upload：收件箱=<根>/收件箱，文档库=<根>/原件库/我的文档
- 生产 `/api/conv/sync/status`：豆包源=<根>/原件库/对话/豆包导入，WorkBuddy 本机 5 个会话文件、DSH 42；`workbuddy_live` enabled/running/auto/last_ok=true；跨设备来源当前为空（NAS 不可达，待用户配置）
- 界面：`tools/ui/settings_check.py` **SETTINGS: OK**（5 档 17 节，[settings-check.log](settings-check.log)）；`tools/ui/audit.py --quick --pages settings` **FAIL: 0**（[ui-audit.log](ui-audit.log)）

## 未做/待办

- 真实 NAS 跨设备拉取未测（NAS 坏且在海南，不可达）；S-623 仅本地假远端目录与 SSH 配置校验通过；用户恢复 NAS 后需配共享盘/SSH 并验证。
- S-622（多 WorkBuddy/多 DSH 的会话改名/备注）已登记，未实现。
- 旧目录暂不清理；保留供人工确认。
- S-617 的手动重分类/回滚界面未做。
