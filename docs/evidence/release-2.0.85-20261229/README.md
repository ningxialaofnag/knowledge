# 2.0.85（2026-12-29）：飞牛 FPK 扫描件 OCR 补齐（ARM64 改用 RapidOCR）

## 现象
飞牛应用中心版（FPK）从应用中心安装的 venv 里没有 OCR 依赖（`deploy/requirements-server.txt` 未声明 paddle），2026-12-29 飞牛实测 21 份扫描版 PDF 长期停在 OCR 队列，每轮入库都报 `No module named 'paddle'`、状态 `engine_error`，这些文档永远不入库。补装 Paddle 后又发现这台 NAS 是 **aarch64**：`paddlepaddle==3.2.2` 加载检测模型时 `SaveOrLoadPirParameters` SIGSEGV；降到 `3.1.1` 模型能加载，但一 `predict` 就 SIGSEGV。

## 修法
- `deploy/requirements-server.txt` 按架构补齐 OCR 依赖：Linux x86_64 → `paddlepaddle==3.3.1` + `paddleocr==3.8.0`；Linux aarch64 → `rapidocr-onnxruntime==1.4.4`（复用既有 `onnxruntime==1.32.0`）。
- `ocr_engine.ocr_backend()` 分派：macOS → Vision；Linux aarch64/arm64 → RapidOCR；其余 → PaddleOCR；`KB_OCR_BACKEND=paddle|rapidocr` 可覆盖。
- `_RapidOCRAdapter` 将 RapidOCR 的 `[[box, text, score], ...]` 适配为 `[{'rec_texts': [...]}]`，`ocr_image()` 上层零改动。
- `bulk_ingest.configure_paddle()` 在 RapidOCR 后端跳过 paddle 导入与线程设置。

## 验证
- `venv/bin/python tests/test_ocr_backend.py`：9 项全 ok（macOS/Linux ARM64/Linux x86_64 分派、覆盖开关、适配器映射、空结果）。
- `venv/bin/python -m py_compile ocr_engine.py bulk_ingest.py`：通过。
- 飞牛 NAS（Debian 12 aarch64，venv Python 3.11.2）：`pip install rapidocr-onnxruntime==1.4.4`（+ opencv-python 5.1.0.95），卸载 paddlepaddle/paddleocr/paddlex；正式 `ocr_engine.get_ocr()` 返回 `_RapidOCRAdapter`，加载 0.2s、单页识别 0.6s / 399 字；随后恢复入库，OCR 队列 21 份全部识别成功（0 失败），最后一个 `ocr_queue` 见 ../release-2.0.85 部署验证。
- 备注：验证期间用户正在上传 `知识资料-去重/`，为避免打断上传，2.0.85 FPK 的覆盖重启延后到上传结束。

## 飞牛 2.0.85 正式升级验证（12:33）
- 用 FPK 2.0.85 覆盖 `/vol1/@appcenter/kb-agent/kb` 并重启应用后，`GET /api/version` 返回 `"version":"2.0.85"`。
- `GET /api/ingest/control`（带 `X-KB-Shell: 1`）：`paused=false, running=true, ingest_processes=1`；venv 内 `import rapidocr_onnxruntime` 成功。
- OCR 队列实机结果：21 份扫描版 PDF 全部 `✓`，`[done] 成功=21 失败=0 OCR排队=0`，`ocr_queue=0`。
- 入库进度：`completed=839, pending=3072, failed=0`，`current_file=知识资料-去重/...docx`，持续处理中。

## 用户误传清理（12:31–12:33，用户明确要求只保留 知识资料-去重）
- 通过产品接口 `POST /api/docs/delete {"paths":[目录],"delete_files":true}` 删除 13 个误传目录（桌面文件/项目审核/2022年信息化项目/基层单位/方志宁/宁夏新能源/葛永东 等），共 **1924 个文件**、失败 0。
- 删除后文档库仅剩：`知识资料-去重`（3450 个文件 / 6.5 GB）、`SynologyDrive`（650）、`办公文件同步`（3）；磁盘可用 20 GB。
- 向量库核对：被删 13 个前缀 `deleted_prefix_remaining=0`；下架名单 `unlisted=1924`。
