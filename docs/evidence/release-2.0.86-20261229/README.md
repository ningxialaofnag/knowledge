# 2.0.86 工程记录（2026-12-29）：支持类型 `.xls/.ppt/.htm` 自动入库与编译补齐

## 现象

- 飞牛应用中心版 `我的文档` 实盘 4103 个文件：支持类型（与上传白名单一致）4017 个，非支持类型 86 个（jpg/zip/rar 等）。
- 入库进度 `total=3911`，`bulk_ingest` 日志 `[scan] workdocs 文件总数=3911`；差 **106 个**：`.xls` 98 个 + `.ppt` 8 个。这些文件上传页允许上传、但自动入库永远不扫，也不会进入编译。
- `.htm` 在 NAS 现盘为 0 个，但上传白名单把 `.htm` 列为支持，清单同样不一致。

## 根因

- 上传/目录/索引侧（`docupload.UPLOAD_EXTS`、`docindex.py`、`dirsync.DOC_EXTS`）认 `.xls/.ppt/.htm`；
  但 `bulk_ingest.EXTS`、`night_worker.collect_docs`、`fast_compile.EXTS`、`doc_pipeline.EXTS` 都漏这 3 种。
- 更广的扫清单还发现：`kb_core.stats.CANDIDATE_EXTS`（进度条 total 来源）也漏 `.xls/.ppt/.htm`，所以部署 2.0.86 入库扫描已变 4017 但进度条仍显示 total=3911；`insights`、`upload_handler`、`docindex`、`fileops`、`dirsync`、`knowledge_types` 同样不一致；`doc_pipeline.EXTS` 还漏 `.wps`。
- 解析层也没有旧 `.ppt`（OLE2 PowerPoint）与旧 `.xls`（OLE2 Excel）在编译/知识页路径的抽取；`.htm` 未走 HTML 去标签分支。

## 修法

- `bulk_ingest.py`：`EXTS`、`PRIORITY` 加入 `.xls/.ppt/.htm`；新增 `extract_legacy_ppt()`（olefile 读 `PowerPoint Document` 流的 TextCharsAtom UTF-16LE 与 TextBytesAtom GBK/ANSI，过滤母版占位词）；`extract_text()` OLE 分支支持 `.ppt`；`_extract_by_ext` 支持 `.xls/.ppt/.htm`。
- `doc_pipeline.py`：`EXTS` 加入三种；新增 `_html_text()`、`_xls_text()`（xlrd）、`_ppt_text()`（olefile），`convert_to_md()` 在 markitdown 不可用/正文过短时走这些直读路径（知识页与夜间编译共用）。
- `night_worker.py`：`collect_docs()` 扩展名加入 `.xls/.ppt/.htm`。
- `fast_compile.py`：`EXTS` 加入三种；`read_text()` 的 HTML 分支覆盖 `.htm`。
- `kb-next/src/kb_core/stats.py`：`CANDIDATE_EXTS` 加入 `.ppt/.xls/.htm`，`TEXT_EXTS` 加入 `.htm`；`insights.py`、`upload_handler.py`、`docindex.py`、`fileops.py`、`knowledge_types.py`、`kb-next` 的 `dirsync.py`/`docindex.py`/`fileops.py`/`ingest_progress.py` 同步统一。
- 不引入新依赖（`olefile`、`xlrd` 已在 `requirements-server.txt`），不开子进程。

## 验证

- 本地：`tests/test_legacy_formats.py` **97 项全过**；`tests/test_ocr_backend.py` 9 项全过；`py_compile` 通过。
- 飞牛 aarch64 真实文件（部署前 `/tmp/kb086` 副本加载新模块）：
  - `.xls`：`bulk_ingest` 5562 / 22458 字；`doc_pipeline.convert_to_md` 5149 字。
  - `.ppt`：`bulk_ingest` 544 字；`doc_pipeline.convert_to_md` 574 字（已过滤母版占位词）。
  - `.htm`：本地合成样本去标签正常（NAS 现盘无 .htm）。
- 部署后飞牛实测：`[scan] workdocs 文件总数` 由 **3911 → 4017**（+106），新进程开始处理 `.xls/.ppt`。

## 编译调度实机证据（同日 12:35）

- 飞牛 `crontab -u kb-agent -l` 11 条：`@reboot`、对话同步、ingest/compile/kpage/reingest/dirsync/collect/extlib/wbfiles/compact（9 条管线）。
- `compile` 每 10 分钟打点 `cron_compile.log`；`night_run.sh` 白天窗口外按用户设置 `[PAUSE] 不在夜间窗口(18:00-08:30)`，未强行打开白天编译。
- 受控单篇编译（kb-agent、nice 10、`RAG_DISABLE_OCR=1 RAG_COMPILE_MODE=day night_worker.py 1 3`）：`成功=1 失败=0 图节点=15 边=26 耗时=0.7min`，`补知识页：1 篇`，`night_state.json` 写入 `compiled=1, runs=1, backlog=3910`。
