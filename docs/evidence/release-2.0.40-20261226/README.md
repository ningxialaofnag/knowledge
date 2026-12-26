# 知识中枢 2.0.40 发布与本机升级证据（S-631 / S-633 旧站副本）

日期：2026-12-26 22:02–22:10（Asia/Shanghai）

## 修了什么

- **S-631（高）**：生产运行环境没有 markitdown（不在最小依赖里），`fast_compile.read_text`
  的非 PDF 分支只试它，docx/xlsx/pptx 全部取空 → `extract()` 报「内容过短」。
  剩余 228 个候选中 186 个 OOXML 文档（docx 174 / xlsx 7 / pptx 5）会失败，只有 42 个 PDF 能编。
  改为 `doc_pipeline.convert_to_md(path, allow_ocr=False)`（markitdown 缺失/为空时直读 OOXML）。
- **S-633（中，部分）**：编译子进程写 graph.json 后 `nebula_data.invalidate()` 碰不到
  常驻 app 进程缓存 → `payload()/payload_js()` 加 `_graph_key()` / `_stale(age)`（文件键变即后台重算）。
  事后确认本版只修到**根目录旧站 8767** 副本；8765 网关实际走 kb-next 副本 → 2.0.41 补。
- S-632（低）只登记：`gen_kpages` 候选不过滤 0 字节文件（`0000test.txt`）。

## 测试与门禁

- 新增 `test_fast_compile_readtext.py` 2 条、`test_nebula_cache_graph_change.py` 2 条：
  先红 4 failed → 修后 4 passed；ruff clean。
- 全量 `kb-next/scripts/check.sh`：**1489 passed + 180 passed**（70s，0.80GB，CPU 99%，rc=0）。

## 发布物

- 版本 `2.0.40`，发布提交 `f56ef3dcf05fe5438b889efa7f22b691d4da972a`，tag `v2.0.40`。
- 壳 SHA-256 `052ab0fadd9d914b7b1c5aa2b4591752b532d00da6a5c9ef206e588d1757f4cc`（410,192 B）。
- FPK：`87,340,566 B`，SHA-256 `faee814de02f37bcf3187a5d788bda3911257a6ebeb2381edb0b459c9a4f4299`。
- DMG：`51,746,050 B`，SHA-256 `6da5ea373afc25d67b6aba3add121f3ebd1c2dd2d67c61c256023abe50ea5a35`；
  `codesign --verify --strict` rc=0、dangling=0、Info.plist 2.0.40、payload 含两处修复。
- GitHub release 498476995 / Gitee 1520426（各 FPK+DMG；发布后两站旧发行版 v2.0.39 已清）。
- 发布 / 推送细节：`release-upload.log`、`push-and-tag-replace.log`、`remote-verify.txt`。

## 本机升级与复核

- 官方自升级操作 **`20261226-220526-57120a`**：2.0.39 → 2.0.40 done；`/api/about` = 2.0.40 / f56ef3dcf。
- 三处壳 SHA 一致 `052ab0fa…`；`launcher-hashes-after.txt`。
- 真实编译 3 篇（`compile_docs limit=3`）→「成功3 失败0 节点38 边87」，含 1 篇 xlsx。
  证据 `compile3-start.json`、`meta-before-compile-2040.json`、
  `docs/evidence/compile-real-20261226/post-2.0.40-probe.txt`。
- **未达预期**：8765 `/api/nebula/meta` 在编译后 10 秒仍 16/25，直到 180s TTL 才变 38/87
  （旧站 8767 直连已秒级生效）→ 2.0.41。
- 另发现 S-634：编译子进程结束后成僵尸，第二次 `POST compile_docs` 409（`.../s634-zombie-409.txt`）。
