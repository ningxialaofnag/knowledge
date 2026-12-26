# 真实编译验证 2026-12-26（2.0.39 → 2.0.42）

起点：2.0.39 只修了 `fast_compile.py::candidates()` 候选恒空，尚未真实调用模型。
本轮按交接单用**真实 DeepSeek** 小批跑通，并把跑出来的问题逐个修掉、发布、升级、
复核。全程没有一次跑 229 篇。

## 1. 2.0.39 基线：知识图谱 / 知识页首次真实产出

开机自启后 `/api/about` = 2.0.39 / 631f469a；`/api/kpages` total=0；`/api/nebula/meta`
total_nodes=0 / total_edges=0。

- `POST /api/run_task {"task":"compile_docs","limit":1}` → pid 68428
  - `fast_compile.log`：21:50:51「待处理=1 已编译=0 并发=3」→ 21:50:59
    「[1/1] ✓ 国电电力北京分公司科技信息部大数据中心运维服务单一来源.pdf 实体7 概念8 关系10」
    →「=== 完成 === 成功1 失败0 节点16 边25 耗时0.1min」。
  - `/api/stats`：compiled=1, nodes=16, edges=25, types={source:1, entity:7, concept:8}。
- `POST /api/run_task {"task":"gen_kpages","limit":3}` → pid 73408
  - `manual_task.log`：「[kpage] 总298 已完成0 本轮3」→ `[1/3] ✗ 0000test.txt 内容不足`
    → `[2/3] ✓ 全量数据贯通可研 (6要点,质量100)` → `[3/3] ✓ 信息化项目费用造价表 (6要点,质量100)`
    → `[kpage] 完成 成功2 失败1`。
  - `/api/kpages`：all_total=2（分类：规范 1 / 项目 1）；落盘
    `<知识根>/系统数据/knowledge_pages/附件1…-5ec1a582.json`、`附件2…-e75ae3f6.json`。
  - 两条日志显示 `知识页解析失败 … No module named 'markitdown'`（knot 有 doc_pipeline 兜底，仍成功）。
- `/api/nebula/meta` 直到 21:53:24 仍 total_nodes=0；21:53:24 首次调用触发后台重算，
  21:53:30 再查为 total_nodes=16 / total_edges=25 / sig=0b8a58c5fbf5。

证据：本目录 `fast_compile.log`、`manual_task-tail.txt`、`kpages-after.json`、`stats-after.json`、
`nebula-meta-after.json`。

## 2. 真实跑出来的后续问题

| 编号 | 级别 | 现象 | 处理 |
|---|---|---|---|
| S-631 | 高 | 生产没装 markitdown，`fast_compile.read_text` 非 PDF 只认它 → docx/xlsx/pptx 全读空报「内容过短」。228 个剩余候选里 docx174/pdf42/xlsx7/pptx5，**186 个 OOXML 编不了** | 2.0.40：`read_text` 改调 `doc_pipeline.convert_to_md(path, allow_ocr=False)`（markitdown 缺失/为空时直读 OOXML） |
| S-632 | 低 | `gen_kpages` 候选不过滤 0 字节文件：`0000test.txt`（0 B）占掉首个名额，失败一次后自动计满 | 只登记未修（低） |
| S-633 | 中 | 编译子进程写完 graph.json，`/api/nebula/meta` 仍返回旧底稿，最长等 180 秒 TTL | 2.0.40 修根目录 `nebula_data.py`（旧站 8767 生效）；**2.0.41 才修到 8765 网关实际走的新智能体 kb-next 副本** + `legacy_graph` 10 秒窗口缓存 |
| S-634 | 高 | 真实编译成功一次后，第二次 `POST /api/run_task compile_docs` → 409「任务 compile_docs 正在运行 (PID 17039)」；`ps` 显示 17039 是 `Z <defunct>` 僵尸 | 2.0.42：`_pid_alive()` 用 `waitpid(WNOHANG)` 回收已退出子进程；`api_run_task` / `/api/task_status` / `/api/settings/status` 共用 |

## 3. 2.0.40 生产复核：OOXML 真修好

- 升级 2.0.40 完成（`20261226-220526-57120a` done，about=2.0.40 / f56ef3dcf）。
- `compile_docs` limit=3（22:06:19 → 22:06:31）：「成功3 失败0 节点38 边87」，
  含 `6200202108P00019采购结果审定数据.xlsx`（实体7 概念8 关系4）。
  → OOXML 首次真实编译成功。`/api/stats`：compiled=4, nodes=38, edges=87。
- 但 8765 meta 在 22:06:33–43 连续 10 次仍 16/25；22:09:40（>180s）才靠 TTL 刷新成 38/87；
  与此同时旧站直连 8767 一次调用后 ~2 秒即 38/87。根因见 `post-2.0.40-probe.txt`：
  **网关把 `/api/nebula/*` 交给新智能体，用 kb-next 的副本**。
- 另：2.0.41 期间第二次编译被 409 拒（pid 17039 僵尸）→ `s634-zombie-409.txt`。

## 4. 2.0.41 生产复核：星云底稿秒级刷新

- 升级 2.0.41 完成（`20261226-221529-386d45` done，about=2.0.41 / 961f6a6c0）。
- 22:16:37 首次 `GET 8765 /api/nebula/meta` → 38/87，ts=1798294598（建缓存）。
- 22:16:39 `compile_docs` limit=1 → 22:16:51 成功（`6200202108P00020采购结果审定数据.xlsx`
  实体5 概念0 关系0）；`fast_compile.log`「节点43 边92」。
- 22:18:39（距缓存 **121 秒，<180**）首次 GET 仍返旧值 38/87 → **1 秒后** 22:18:40 即
  43/92（ts=1798294719）→ 不再等 TTL。旧代码此时必须等到 180 秒（22:19:38）才会刷新。
  （采样间隔见命令记录；`meta-before-compile.json` / `meta-after-compile.json`。）
- 22:19:34 第二次 `POST compile_docs` → 409，PID 17039 僵尸（`s634-zombie-409.txt`）→ S-634。

## 5. 2.0.42 生产复核：连续两次编译都成功（S-634 闭环）

升级 2.0.42 完成（`20261226-222411-faf198` done，about=2.0.42 / 038d934dcbd7）。

- 22:25:10 `POST /api/run_task compile_docs limit=1` → `{"ok":true,"pid":30471,...}`
  → 22:25:32「[1/1] ✓ 6200202108P00020采购结果审定数据.xlsx 实体8 概念8 关系10」
  →「=== 完成 === 成功1 失败0 节点47 边118 耗时0.4min」。
- `/api/task_status`：`compile_docs.alive = False, pid = 30471`（已回收，不再报僵尸活着）。
- 22:25:34 **第二次** `POST` → `{"ok":true,"pid":30957,...}`（**没有被 409**）
  → 22:26:00「[1/1] ✓ 附件6：部分单位数据贯通项目费用明细表.xlsx 实体10 概念8 关系12」
  →「=== 完成 === 成功1 失败0 节点66 边148 耗时0.4min」。
- 最终 `/api/stats`：compiled=6, nightly.compiled=7, nodes=66, edges=148,
  types={source:7, entity:30, concept:29}, kpages=2, kpage_covered=2,
  doc_status={completed:237, failed:0, pending:2, processing:0}。
- `night_state.json`：compiled=7 篇、failed=0（2 篇同名来自不同目录，路径不同，不是重复编译）；
  `fast_compile.candidates` 剩余 222 篇（docx 174 / pdf 40 / pptx 5 / xlsx 3）。

证据：`compile-two-runs.log`、`task-status-after-run1.json`、两份 start JSON；
`docs/evidence/release-2.0.42-20261226/` 内的升级/发布证据。

## 6. 未做 / 边界

- 222 篇未继续批量编译（未获“跑全量”指令；本轮只做小批验证）。
- 未重新跑 `gen_kpages`（2.0.39 已真实产出 2 篇并经 `/api/kpages` 复核）。
- 全页 quick UI 审计的 nebula 14 项未重跑：本机 Playwright Chromium 缓存
  （`~/Library/Caches/ms-playwright`）此时不存在，`tools/ui/audit.py --quick` 启动失败
  （`Failed to launch chromium … /usr/bin/chromium`，见
  `release-2.0.42-20261226/ui-audit-quick-attempt.log`）；**未记为通过**。
- 未动 NAS / Hnas / 旧入口去留 / Windows / WPS / 外部渠道。
