# S-709：单块知识库的精确关键词检索被负 BM25 过滤

发现时间：2026-12-27 15:30（Asia/Shanghai）。发现场景：
[`../a10-win-standard-user-20261227/README.md`](../a10-win-standard-user-20261227/README.md)。

## 现象

临时标准用户 `kbqa` 在**全新空知识根**上传 230 字文本 `kbqa-standard-user-a10.txt`
（1 块）并 `completed/ingested=true` 后：

- 网页与 `/api/search` 搜原文精确词「青松九号」均 0 条；
- 同一时刻长句「夜间巡检复核口令是什么」能命中同一块（向量 `vec_score=0.4518`）；
- 放宽阈值可召回此块，但 `exact=false`、`kw_score=0`（`vec_score=0.0133`）；
- App 日志明确写着 BM25 用 **1 块** 构建完成，故不是索引尚未刷新。

## 根因

`bm25_fast.build()` 对齐 BM25Okapi 的 ATIRE IDF：
`ln(N-df+0.5)-ln(df+0.5)`，负值乘 `epsilon*avg_idf`。当语料只有 1 块时，
所有词 `N=df=1`，IDF 全为负（实测 `-0.274653…`，查询「青松九号」时该块得分
`-0.5493`）。

`hybrid_search._search_uncached`（以及抽取的 `kb_core/retrieval.py`）此前：

1. 只把 `scores[i] > 0` 的 BM25 候选放进 `kw_results`；
2. 只在 `kw_results` 里计算 `exact`；
3. 滤除条件要求 `exact and kw_score > 0`。

S-707 只修了「有正 BM25 分但低于 8」的情形，没有覆盖 `N=1` 的负 IDF 情形，
因此精确字面命中完全没有入口。

## 修法

- 在 `_search_uncached` 内统一计算查询归一化文本和精确命中；
- 向量候选也独立计算 `exact`，BM25 候选在 `scores[i] > 0` **或** exact 时保留；
- 精确命中不再依赖 `kw_score > 0`；它仍经过 `query_is_meaningful`（单字/虚词拒绝）；
- 两份检索源保持同一逻辑：
  `hybrid_search.py` 与 `kb-next/src/kb_core/retrieval.py`。

## 回归证据

- 新回归：`kb-next/tests/kb_core/test_retrieval_qa.py::test_single_chunk_negative_bm25_exact_match_s709`
  与根测试 `tests/test_search_relevance.py::test_single_chunk_negative_bm25_exact`。
- 旧 HEAD `ac283060c`（修复前）：
  `1 failed`（`assert 0 == 1`）；根测试四项 FAILED（`old-head-red.txt`）。
- 修复后：目标文件 `11 passed`；根测试 `all passed`（`after-fix.txt`）。
- 真实标准用户安装目录（2.0.69 代码 + 这两份修复文件 overlay）重启后：
  网页搜「青松九号」1 条「原文命中」；`/api/search` 返回
  `exact=true`、`kw_score=-0.55`、`vec_score=0.0133`、`matched=向量+关键词`；
  同页搜原主用户专属词「蓝鲸七号」仍 0 条（隔离）；`ERRORS []`。
  证据 `../a10-win-standard-user-20261227/21-search-after-fix.txt`、
  `22-api-search-after-fix.txt`。

## 复现命令

```bash
cd /Users/kevin/知识中枢/kb-next
.venv/bin/python -m pytest tests/kb_core/test_retrieval_qa.py \
  -k single_chunk_negative_bm25 -q
cd /Users/kevin/知识中枢
./venv/bin/python tests/test_search_relevance.py
```

旧 HEAD 复现使用 `/tmp/kb-s709-before` worktree（`ac283060c`），把两份新测试复制过去后
分别运行；输出已归档 `old-head-red.txt`。

## 边界

- 这是单块/极小库的字面精确检索缺陷，不改 BM25 公式、阈值、接口或模型；通用小库的
  S-707 回归仍通过。
- 修复已随 **2.0.70** 发布并升级（tag `v2.0.70`，`aa8267f…` → `dec0773…`；Mac op
  `20261227-155149-7b1d6f`、Windows op `20261227-155306-2833fb` 均 done；证据
  [`../../release-2.0.70-20261227/README.md`](../../release-2.0.70-20261227/README.md)），
  不把 2.0.69 的临时 overlay 当成已发布。
- 未改变 Windows 平台矩阵：仍非真正 x86-64/Windows 10/真实 PaddleOCR。
