# Windows 2.0.68 日常全流程复测与 S-707 / S-708（A-10 续验）

2026-12-27 14:29–14:47 CST。环境为 **Windows 11 ARM64 + x64 模拟层**（Windows 11 专业版
10.0.22000、ARM 64 位处理器；Python 3.12.10 AMD64 在 x64 模拟层运行，无 AVX）。
安装根 `C:\kb60\知识中枢-2.0.60`，升级后在 `.kb-release.json` 记录 2.0.68 / `779c7d15afc3…`；
测试知识根 `C:\kb-root60`；没有使用 Mac 生产数据。环境读回见 `win2068-env.txt`。

## 1. 2.0.68 升级后真实 WebView2 日常链路

| 步骤 | 结果 | 证据 |
|---|---|---|
| 基线 | 2.0.68 / `779c7d15afc3…`；9 篇文档 / 8 篇已编译 / 8 张知识页 / 9 个检索块；模型 `deepseek-flash` | `win2068-baseline.txt` |
| 上传 | 通过 WebView2 文档管理页文件输入上传 `win2068-night-drill.docx`（37,796 B，698 字）；T+26s pending，T+56s `completed/ingested=true`，全库 10 篇 | `win2068-upload-flow.txt`、`win2068-after-upload.png` |
| 编译 | 设置页点击「编译文档」；T+44s 新文档 `compiled=true`，全库 9 篇已编译（余下短 CSV 低于长度阈值，按设计不编译） | `win2068-compile-flow.txt`、`win2068-after-compile.png` |
| 知识页 | 设置页点击「生成知识页」；6 秒内新增《夜间机房应急演练规定》，quality **100/100**、6 条要点含「蓝鲸七号」；全库 9 张 | `win2068-kpages-flow.txt`、`win2068-after-kpages.png` |
| 检索 | 短关键词修复后，`/api/search` 对「蓝鲸七号」「蓝鲸」「七号」「6677」「WIN2068-FLOW」均返回该文档，`exact=True`；「每周五」命中现有 2 篇制度；长句仍返回 3 条 | `s707-windows-keyword-before.txt`、`s707-windows-keyword-after.txt` |
| Wiki | 进入私有文档库，页面列出新知识页（规范，6 要点，Q100）与 6 条原文证据 | `win2068-wiki-flow.txt`、`win2068-wiki.png` |
| 智能写作 | 真实提问「WIN2068-FLOW 夜间机房应急演练的唯一口令是什么？」回答口令“蓝鲸七号”，并引用 `win2068-night-drill.docx` 第七条；0 页面错误 | `win2068-agent-flow.txt`、`win2068-agent-chat.png` |

说明：测试初始一次上传未出现文档，原因是测试脚本把共享文件写成不存在的 `C:\kbwin-2068-gui\…` 本地路径
（`LOCAL=False`、共享路径 `UNC=True`）；改用实际共享路径后按上表通过，**不是产品上传失败**。

## 2. S-707：短关键词精确命中被相关性门槛提前过滤

**现象**：Windows 10 篇文档的小库上，搜「蓝鲸七号」「每周五」「6677」等精确关键词都返回 0；
放宽阈值的探针返回原文块且 `exact=True`，但 `kw_score` 只有 0.96–1.91、`vec_score` 为负
（`s707-windows-threshold-before.txt`）。两字词「蓝鲸」「七号」也被漏。

**根因**：两份检索源（`hybrid_search.py` 和 `kb-next/src/kb_core/retrieval.py`）先按
`passes_relevance`（`MIN_BM25=8`、`MIN_VEC_SIM=0.2`）过滤，再给 `exact` 加 0.05 分；
小库 BM25 绝对值不可能达到 8，短关键词向量分又为负，因此 exact 结果在加分前被丢弃。
此外字面命中原本要求查询去空白后至少 3 字，挡住两字词。

**修法**：`exact=True` 且 `kw_score>0` 的融合结果跳过相关性门槛；精确字面命中最小长度 3→2；
单字/常见虚词仍由 `query_is_meaningful` 拦截。两份检索源同步修改。

**验证**：
- 目标回归 `test_hybrid_fusion_exact_short_keyword_survives_low_bm25`：旧 HEAD 1 failed、修后
  10 passed（`s707-old-head-red.txt`、`s707-after-fix.txt`）。
- 真实 Windows 覆盖两个文件并重启四服务：SHA-256 由 `a74e2919e2f8…`→`072eee651d6d…(hybrid_search.py)`、
  `553e6cbd43fc…`→`1018c2dc2f74…`（首版修复）后两字词仍不命中；补上 3→2 后最终
  `6736f2f74c65…` / `50a9e51faa6f…`，短词全部命中（`s707-windows-overlay.txt`、
  `s707-windows-keyword-after.txt`）。

## 3. S-708：命中了，但证据摘录把命中词截掉

S-707 修复后网页显示 1 条「原文命中」，但 698 字原文末尾的「蓝鲸七号」被
`r.text.slice(0,600)` 裁掉，用户无法从证据摘录看出为什么命中（`s708-windows-search-ui-before.txt`）。

**修法**：`templates/main.html` 新增 `_searchExcerpt(text, limit)`，按第一个命中位置向前约 35%、
向后约 65% 取 600 字并加省略号，再交给 `_searchHighlight`；无命中时保持原行为。
不改检索接口、排序与命中标签。

**验证**：`test_search_excerpt_s708.py` 旧 HEAD 1 failed → 修后 1 passed；真实 Windows 覆盖模板、
重启并重载 WebView2 后，页面显示 1 条、正文包含「蓝鲸七号」并出现 `mark.result-mark`
高亮，原文命中/关键词 1.9/来源文档不变（`s708-windows-search-ui-after.txt`、
`win2068-search-excerpt-fixed.png`）。
