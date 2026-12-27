# S-701–S-703：Windows 2.0.65 多格式知识页链路验收与修复

2026-12-27 12:10–12:36 CST，Parallels `Windows 11`，Windows 11 **ARM64 主机上的
x64 模拟环境**（Python 3.12.10 AMD64，无 AVX）。安装程序 `C:\kb60\知识中枢-2.0.60`
已通过 2.0.65 官方升级；测试知识根 `C:\kb-root60`，不是生产数据；Mac 生产未参与。
仍是真实 Windows 内核、文件系统、WebView2 与控制台，**不是**真正 x86-64/Windows 10；
**A-10 不关闭**。

## 一、扩展场景：2.0.65 当前版本的多格式真实上传

目的：2.0.65 只在真实 GUI 上传过 txt/docx/md。本轮用真实 `<input type=file>`
逐个上传自建样本文档，观察自动向量入库、知识图谱编译、知识页、检索和 Wiki。

| 样本 | 大小 | 真实 GUI 上传结果 | 自动向量入库 | 第一次「编译文档 30」 |
|---|---:|---|---|---|
| `s701-值班安排表.xlsx` | 5,468 B | completed | 12s，ingested=true | ✓ 编译（实体8/概念8/关系12） |
| `s701-消防演练方案.pptx` | 30,481 B | completed | 30s，ingested=true | ✓ 编译 |
| `s701-机房出入管理办法.pdf`（数字文本 PDF） | 1,571 B | completed | 30s，ingested=true | ✓ 编译 |
| `s701-访客登记字段.csv` | 149 B（正文 73 字） | completed | 30s，ingested=true | ✗ 内容过短（正文 73 < 100 字阈值，测试样本过短，不是产品缺陷） |
| `s701-应急联络页.html` | 415 B | completed | 30s，ingested=true | ✓ 编译 |
| `s701-访客登记与升级规则.csv`（第二轮） | 462 B（正文 193 字） | completed | 34s，ingested=true | ✓ 编译（实体7/概念8/关系12） |

- 6 个样本均通过真实 WebView2 文档管理页的 `DOM.setFileInputFiles` 上传；5 个格式
  聚合在 `s701-multiformat-upload.log`，补充 CSV 在 `s701-csv2-upload.log`。
- 第一次编译：`compiled` 3→7，新增 xlsx/pptx/pdf/html 4 篇；短 CSV 因 73 字
  <100 字被 `fast_compile` 按设计记为「内容过短」。图谱 36 节点/84 边→88/177。
- 补充 CSV 后第二次编译：`s701-访客登记与升级规则.csv` compiled=true，图谱
  88/177→103/204，`compiled` 共 8/9 篇，9 篇全部 ingested=true。
  日志 `s701-csv2-compile.log`、`s701-windows-fast_compile.log`。

## 二、发现 1（S-701，中）：csv/html 已入库可检索，但永远不生成知识页

2.0.65 点击真实设置页「生成知识页 50」后，知识页只从 3→5：「值班安排表.xlsx」
 与「消防演练方案.pptx」。CSV/HTML 没有页面。`manual_task.log` 当时显示
`[kpage] 总6 已完成3 本轮3`，随后只尝试 xlsx/pdf/pptx 3 篇——`.csv`/`.html` 根本
不在候选里；`.markdown` 也同样不在 `knot.py` 的扩展名集合里。复现输出
`s701-multiformat-kpages.log`，Windows 侧原始日志 `s701-windows-manual_task.log`。

修复：`knot.main` 候选补 `.markdown/.csv/.html`；`knot.to_text` 直读
`.markdown/.csv`，HTML 去 script/style 与标签（与 S-700 的 fast_compile/night_worker
文本范围一致）。新增 `kb-next/tests/product/test_kpage_text_formats_s701.py`。

## 三、发现 2（S-702，高）：数字文本 PDF 在 Windows 被送去不可用的 OCR

同上日志：`[kpage] ... 知识页解析失败 s701-机房出入管理办法.pdf: No module named
'markitdown'` → `WARNING OCR 图片失败 p0.png ... 当前 Windows 环境 ... 不提供 AVX` →
`解析不出正文 ...pdf` → `[2/3] ✗ ...pdf 内容不足`。

根因：该数字 PDF 在自动向量入库和 fast_compile 都能读到正文（前者自有 PDF 解析，
后者直接 PyMuPDF），但 `knot.to_text` 走 `doc_pipeline.convert_to_md`；后者在无
markitdown/MinerU 时直接 OCR，没有先抽文本层。

修复：`doc_pipeline` 新增 `_pdf_direct_text`（PyMuPDF，最多 80 页），在 markitdown
之后、OCR 之前使用。新增 `kb-next/tests/product/test_kpage_digital_pdf_s702.py`。
真实 Windows 覆盖后 `knot.to_text` 对同一 PDF 返回 **0→188 字符**完整中文正文，
见 `s701-text-inspect-after-fix.log`。

## 四、发现 3（S-703，中）：xlsx 直读文本是 XML 数字实体，知识页质量 0

修复前 xlsx 确实生成了页面，但 `quality.score=0`，5 条证据全部「原文中未找到」。
读回 `knot.to_text(xlsx)` 得到 1041 字符的 `&#26426;&#25151;...`，而示例页面的证据
是正常中文。根因：`doc_pipeline._ooxml_direct_text` / `_salvage_ooxml_text` 去掉 XML
标签后没有 `html.unescape`；openpyxl 生成的 `sharedStrings.xml` 把中文写成数字实体。

修复：两条直读路径去标签后统一 `html.unescape`。新增
`kb-next/tests/product/test_ooxml_direct_text_s703.py`。真实 Windows 覆盖后同一文件
`knot.to_text` 为 **1041→194 字符、可读中文**，5 条旧页面证据现在 5/5 原文匹配
（见 `s701-text-inspect-after-fix.log`；旧页面是模型幻觉了一个「备件检查」，重新
生成后的页面质量 100）。

## 五、修复后真实 Windows 复核

1. 将本机主线 `knot.py`、`doc_pipeline.py` 覆盖到 Windows 2.0.65 安装副本，SHA-256
   逐字节一致（`knot.py e94f91b8…`、`doc_pipeline.py ce71b947…`）。为避免旧页缓存，
   仅在测试知识根删除 xlsx/pdf 的旧知识页与对应 state 条目后，重新点击真实设置页
   「生成知识页 50」。
2. **知识页 4→8，8 页全部 quality 100**（`s701-multiformat-kpages-after-fix.log`）：
   - `s701-访客登记与升级规则.csv` → 「访客事件升级规则」100
   - `s701-机房出入管理办法.pdf` → 「核心机房出入管理」100
   - `s701-应急联络页.html` → 「应急联络页」100
   - `s701-值班安排表.xlsx` → 「S701机房运维值班安排」100
   - 既有 `s701-消防演练方案.pptx` 及 3 篇旧文档均 100
   - 另一份 73 字短 CSV 按设计仍「内容不足」（<80 字知识页阈值），不计入 8 页
3. **真实搜索页 5/5**（`s701-multiformat-search.log`）：
   - 「重要告警几分钟内要电话通知值班长？」→ `s701-值班安排表.xlsx`（5 分钟）
   - 「消防演练在哪里集合，到达后几分钟内清点人数？」→ `s701-消防演练方案.pptx`（北门停车场、10 分钟）
   - 「外部人员进入核心机房有什么陪同要求？」→ `s701-机房出入管理办法.pdf`（接待人、全程陪同）
   - 「紧急事件启动应急预案后提交书面报告」→ `s701-访客登记与升级规则.csv`（一小时内提交书面报告）
   - 「夜间发生停电时应先确认什么？」→ `s701-应急联络页.html`（UPS 续航）
4. **Wiki 页面**（`s701-wiki-after-fix.log`、`s701-05-wiki.png`）：8 个页面、9 个知识块、
   「知识页 8/9」。真实 WebView2 无 console/page error。
5. 测试证据：新增 3 条回归，修复前在修复前工作树 **3 failed**（见 §三/§四及
   S-701 的扩展名遗漏）；修复后 **3 passed**；完整门禁
   `kb-check-2066-pre` **1641 passed + 180 passed**（66.95s + 2.17s；hv 71s / 0.87GB / rc=0，
   `docs/evidence/audit-20261227/full-check-2066-pre-raw.log`）。ruff 对新增测试通过。

## 六、边界

- 仍是 Windows 11 ARM64 + x64 模拟层，无 AVX；真实 PaddleOCR、真正 x86-64/Windows 10、
  原生 ARM64/32 位、普通交互用户完整流程都未验收，**A-10 不关闭**。
- 短 CSV（73 字）是故意保留的阈值样本：`fast_compile` 的正文阈值 100 字与
  `knot` 的 80 字门槛会把它判为「内容过短/内容不足」；不作为失败，也不写入知识页。
- 检索对问题措辞较敏感（同义改写可能 0 条），属已有检索质量问题，本轮未修改/未扩大范围。
- 本轮不碰 NAS/Hnas，不批量编译用户生产资料，不改界面模板/样式。

## 证据文件

- 真实 GUI 驱动脚本（`scripts/`）：`s701_upload_formats.py`、`s701_upload_csv2.py`、
  `s701_compile.py`、`s701_compile2.py`、`s701_kpages.py`、`s701_search_formats.py`、
  `s701_wiki.py`、`s701_inspect_text.py`、`s701_probe_errors.py`、
  `s701_reset_kpages_for_fix.py`。
- 实测输出：`s701-multiformat-upload.log`、`s701-csv2-upload.log`、
  `s701-multiformat-compile.log`、`s701-csv2-compile.log`、
  `s701-multiformat-kpages.log`（修复前）、`s701-multiformat-kpages-after-fix.log`、
  `s701-multiformat-search.log`、`s701-wiki-after-fix.log`、
  `s701-text-inspect-after-fix.log`、`s701-windows-manual_task.log`、
  `s701-windows-fast_compile.log`。
- 截图：`s701-01-after-upload.png`、`s701-02-after-compile.png`、
  `s701-03-kpages-after-fix.png`、`s701-04-search.png`、`s701-05-wiki.png`。
- 可复现样本：`s701-samples/`（含 `SHA256SUMS.txt`）。
