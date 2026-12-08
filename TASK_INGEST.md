# 任务：彻底修复知识库文档入库系统

## 背景与问题

知识库系统位于 `/vol2/@appdata/trim.openclaw/rag-stack/`，服务端口 8765。

**当前严重问题**：
1. 7,609 份文档只入库了 544 份（7.1%）
2. 批量入库脚本一运行就吃满 CPU（8核全满），温度冲到 70-74°C
3. `night_state.json` 状态文件损坏：记录 1,375 份但实际入库只有 544 份，且同一个文件被重复记录多次
4. 处理速度极慢（11分钟仅6份），进程会自己退出后不再重启

## 你的任务

### 一、诊断现状
1. 阅读 `ingest_clean.py`、`night_worker.py`、`doc_pipeline.py`、`ocr_engine.py`、`wiki_engine.py`
2. 找出 CPU 占满的真正原因（注意：PaddleOCR/PaddlePaddle 默认开满所有核心，需 `paddle.base.core.set_num_threads(N)`；环境变量 OMP_NUM_THREADS 对 Paddle 无效）
3. 检查为什么状态文件计数与实际入库量不符

### 二、重写入库程序
写一个全新的 `bulk_ingest.py`，必须满足：

**资源控制（最重要）**
- 单进程串行处理，绝不多进程并发
- 限制 PaddleOCR 线程数 ≤ 2（用 `paddle.base.core.set_num_threads()`）
- 限制 torch 线程数 ≤ 2（用 `torch.set_num_threads()`）
- 每处理完一份文档，`time.sleep(1)` 让系统喘息
- **CPU 占用必须稳定在 25% 以下（8核中的2核）**
- 温度不能超过 70°C（读 `/sys/class/thermal/thermal_zone1/temp`）

**正确性**
- 用向量库真实来源（`wiki_engine.all_sources()`）做去重，**不要用 night_state.json**
- 每处理完一份立即打印：`[n/总数] ✓/✗ 文件名 | 块数 | 耗时`
- 失败的文件记录到 `data/failed_docs.json`，不再重复尝试
- 支持断点续传（中断后重跑能接着来）

**格式支持**
- docx/doc/xlsx/pptx/wps: 直接解析
- .doc/.wps 老格式：用 `olefile` 读 `WordDocument` 流 + UTF-16LE 解码（已有实现可参考 doc_pipeline.py 的 `_legacy_doc_text`）
- pdf: 优先文字层，无文字层才走 OCR（OCR 最慢，单独排队处理）

### 三、验证（必须做，不能跳过）
1. 启动后连续运行 10 分钟，每 2 分钟记录：CPU%、温度、已入库数量
2. 证明：CPU < 25%、温度 < 70°C、入库数量在持续增长
3. 杀掉进程再重启，证明断点续传生效

### 四、交付
- `bulk_ingest.py`（新程序）
- `VERIFY_REPORT.md`（验证报告，含 10 分钟运行曲线数据）
- 说明如何启动、如何查看进度

## 约束
- 工作目录 `/vol2/@appdata/trim.openclaw/rag-stack/`
- Python: `./venv/bin/python`
- 修改现有文件前必须备份
- **不要启动多进程**
- **测试时如果温度 > 70°C，立即降速或停止**
- 当前系统刚重启过，请先确认无残留进程
