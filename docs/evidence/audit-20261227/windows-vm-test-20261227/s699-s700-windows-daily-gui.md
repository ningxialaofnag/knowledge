# S-699 / S-700：Windows 真实 GUI 日常链路与两个断点

2026-12-27 11:22–11:53 CST，Parallels `Windows 11`，Windows 11 **ARM64 主机上的
x64 模拟环境**（Python 3.12.10 AMD64，无 AVX）。这是真实 Windows 内核、文件系统、
WebView2 与控制台，不是 POSIX 上模拟 `os.name='nt'`；但**不是**真正 x86-64
Windows 或 Windows 10，**A-10 不关闭**。

## 起点与模型配置

- 2.0.64 的边界写着「配置模型后完整日常 GUI 未验收」。本轮在 2.0.64 安装副本的
  空测试知识根 `C:\kb-root60` 上配置真实模型，用 WebView2 CDP
  （`--remote-debugging-port=9222`）驱动实际界面；不更改生产数据。
- 系统模型 `/api/models`：`POST` + `/api/models/test`，**keySet=true、
  status=connected、testResult=ok、latency=154 ms**，可用模型
  `deepseek-flash,deepseek-v4-pro`（系统 `/api/config` 的 `ai.model=deepseek-flash`）。
- 智能写作模型：产品设置 API `POST /api/product/settings/models/providers`
  → `deepseek-chat-completions` @ `https://api.deepseek.com`；扫描得到
  `deepseek-flash,deepseek-v4-pro`；导入 2 个模型，默认
  `deepseek-flash`；`POST .../llm/<uuid>/test` 返回 `ok=True`。设置页/写作页刷新后
  显示「配模型：已完成」「默认（继承系统设置）」及两个 DeepSeek 模型。
  脱敏读回见 [`s699-model-configured-windows.txt`](s699-model-configured-windows.txt)。
- 凭据只经 0600 的临时 JSON 从宿主机读取，PowerShell 脚本只输出 API 的脱敏字段
  （UUID、模型名、keySet、status）。宿主机临时目录已删除，仓库/截图/日志无密钥。

## 基线：2.0.64 真实 GUI

1. **模型与问答**：配置模型后刷新 `agent?embed=1`，发送「请只回复这一句，不要调用任何
   工具：WIN2064-S699 GUI 对话链路正常。」，模型实际回复
   `WIN2064-S699 GUI 对话链路正常。`，无 console/page 错误。截图
   [`s699-02-agent-chat.png`](s699-02-agent-chat.png)，原始输出
   [`s699-agent-chat.out`](s699-agent-chat.out)。
2. **真实上传**：文档管理 → 上传文章，真实 `<input type=file>`（CDP
   `DOM.setFileInputFiles`）上传 `s699-设备巡检制度.txt`（696 B）和同名 `.docx`
   （37,144 B）。上传面板显示「上传完成 100%」；清单从 0 → 1 → 2，均为 `pending`。
   原始输出 [`s699-upload-txt.out`](s699-upload-txt.out)、
   [`s699-upload-docx.out`](s699-upload-docx.out)。
3. **第一次点「编译文档」**：任务启动；txt 单独存在时日志
   「`待处理=0 已编译=0`」——**S-700**（文本类不进候选）。上传 docx 后日志显示
   「`待处理=1`」，但直接以 `pythonw` 重启（未带 `启动知识中枢.cmd` 的
   `PYTHONUTF8=1`）时 Windows 默认 GBK stdout 打印 `✓` 抛
   `UnicodeEncodeError`；按正式启动环境重启后同一任务成功 1 篇 docx
   （实体 10 / 概念 8 / 关系 12，节点 0→19、边 0→30）。这是**测试启动方式**
   不同，不登记产品缺陷。
4. **生成知识页**：系统设置「生成知识页 50」→ 真实模型生成 2 张知识页
   （txt 与 docx 各 1，质量分 100/100，页面标题「设备巡检制度」）。
5. **仍不可检索**：`/api/doc_inventory` 给 docx
   `status=processing, progress=70, compiled=true, ingested=false, status_note=已抽取知识，待补向量索引`；
   txt 仍 `pending`。此时 `/api/ingest/status` running=false，四服务正常——
   **S-699**（Windows 没有 cron 的入库守护）。
6. **同一 VM 手动验证既有 bulk_ingest**：用应用相同环境跑
   `bulk_ingest.py --limit 2 --minutes 8 --threads 1 --cpus '' --no-ocr --cpu-watermark 70`：
   成功 2 篇、每篇 1 块（txt 0.7s、docx 1.2s），随后清单 completed=2，语义检索
   由空变为 2 条结果（docx/txt 相似度 51%），证明本地 ONNX 编码与向量库本身正常。
   手工入库后的状态 [`s699-after-manual-ingest-state.json`](s699-after-manual-ingest-state.json)，
   搜索结果截图 [`s699-04-search-result.png`](s699-04-search-result.png)。

## 候选修复验证（2.0.64 安装副本 + S-699/S-700 文件）

将 `app.py`、`upload_handler.py`、`fast_compile.py`、`night_worker.py`、
`kb-next/src/kb_core/knowledge/docupload.py` 覆盖安装副本并重启（SHA 与主线一致），
再用真实 GUI 上传 `s700-设备巡检补充规定.md`（440 B，唯一标记 `WIN2064-S700`）。

- **S-699 自动入库**：约 30 秒内文档自动变成
  `status=completed, progress=100, ingested=true`（无需手动命令）；
  `windows_ingest.log` 记录 `[done] ... 成功=1 失败=0 向量库来源=3`；
  `app.log` 启动后出现「Windows 向量入库监视线程已启动（.ingest_kick）」。
  输出 [`s700-upload-md.out`](s700-upload-md.out)、
  [自动入库后](s700-01-auto-ingest.png)、
  [`s699-s700-windows-ingest.log`](s699-s700-windows-ingest.log)、
  [`s699-s700-windows-app-thread.txt`](s699-s700-windows-app-thread.txt)。
- **S-700 文本编译**：点设置页「编译文档 30」，日志从旧版「待处理=0」变为
  `=== 快速编译 === 待处理=2 已编译=1 并发=3`，真实模型成功 2 篇
  （s699 `.txt` 实体 10/概念 8/关系 12；s700 `.md` 实体 9/概念 8/关系 12），
  `节点=36 边=84`（19/30 → 36/84）。等待 30 秒缓存刷新后三篇文档均
  `compiled=true`、`ingested=true`。原始
  [`s699-s700-windows-fast_compile.log`](s699-s700-windows-fast_compile.log)、
  [`s700-after-compile-fresh.json`](s700-after-compile-fresh.json)。
- **知识页**：再点「生成知识页 50」→ 新增 `s700-设备巡检补充规定` 页，
  质量分 100，共 3 张知识页。`kpages` 和 Wiki 页面（缓存 20s 后）均显示 3 篇/3 页。
  [`s700-kpages.out`](s700-kpages.out)、[截图](s700-02-kpages.png)、
  [`s700-wiki.out`](s700-wiki.out)、[截图](s700-04-wiki.png)。
- **检索**：在语义检索页输入「机房温度达到 30 摄氏度时值班员要做什么？」，
  返回 1 条结果、命中 `s700-设备巡检补充规定.md`，证据为「温度告警：机房温度达到
  30 摄氏度时，值班员立即通知值班长」。无 page error。
  [`s700-search.out`](s700-search.out)、[截图](s700-03-search-result.png)。
- 全程 WebView2 窗口与四服务正常，页面 `Runtime.exceptionThrown` / console error 为 0。
  CDP 与场景脚本在 [`scripts/`](scripts/)。

## 修复代码（2.0.65）

- **S-699**：`kb-next/src/kb_core/knowledge/docupload.py::trigger_compile()` 除
  `.compile_kick` 外写 `.ingest_kick`。`upload_handler.py::windows_ingest_tick()`
  在 app 进程内用既有 `bulk_ingest.py`（`--limit 0 --minutes 15 --threads 1
  --cpus '' --cpu-watermark 65`；`paddle_boot.runtime_problem()` 非空时加
  `--no-ocr` 保留 OCR 队列）入库；`.windows_ingest.lock` 防重入，成功后 marker
  未变才删除，失败或运行期间有新上传保留信号。`app.py` 仅 Windows 启动
  `windows-ingest-watch` 守护线程（与编译线程分离，避免编译几十分钟时入库等待）。
- **S-700**：`fast_compile.EXTS` 与 `night_worker.collect_docs()` 纳入
  `.md/.markdown/.txt/.csv/.html`；`fast_compile.read_text` 与
  `night_worker.compile_one` 用 UTF-8 直读 md/markdown/txt/csv、html 去
  script/style 与标签。仍跳过 0 字节与隐藏/临时文件。
- 新增回归：`test_windows_ingest_s699.py` 4 条、`test_compile_text_formats_s700.py`
  2 条。旧 HEAD 临时 worktree：**6 failed**（[`s699-s700-before-red.txt`](s699-s700-before-red.txt)）；
  修复后 **6 passed**。相关定向回归 26 passed；完整门禁
  **1638 passed + 180 passed**（`kb-check-2065-pre`，61.09s+1.82s，hv 68s / 1.03GB）。

## 边界（不写成已完成）

- 本 VM 是 Windows 11 **ARM64 + x64 模拟层**，无 AVX；真实 PaddleOCR 不可用，
  本轮没有 OCR 验收；真正 x86-64 Windows、Windows 10、原生 ARM64/32 位、
  完整普通交互用户日常流程仍未验收，**A-10 不关闭**。
- 真实测试只用 3 篇自建文档、1 个模型；未做真实大库/并发/杀毒拦截/跨盘符等。
- S-698（旧 `doctor.py` 的 Linux cron CLI）仍只登记未修。
- 未改 NAS/Hnas；未做生产数据批量操作；未改用户个人文件。
- 本轮修复的是「Windows 新壳上传 → 自动向量入库 → 文本格式编译」这条断点；
  原 Mac/Linux 的 cron 语义不变。
