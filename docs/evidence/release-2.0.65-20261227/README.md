# 知识中枢 2.0.65 发布与 Mac / Windows 官方升级证据

日期：2026-12-27 11:53–12:08（Asia/Shanghai）。基线 2.0.64（`92ffc33c7`）。
发布 tag `v2.0.65`（annotated `cfd7da1fba7fc4700dd3dd5fc42951f75460ab51`，
peeled **`0e3d1b4f9f4a14a8e505ae6ced4986e2d57adf51`**）。
本版是等待用户实测挑毛病的迭代版，不是用户要求的正式版。

## 本版内容

- **S-699（高，Windows 新壳上传后没有自动向量入库）**：Windows 没有 cron 的
  `kb_ingest_daemon → bulk_ingest.py`，新壳上传只写 `.compile_kick`，文档一直停在
  pending；手动「编译文档」后 `compiled=true / ingested=false`，语义检索查不到。
  修：`docupload.trigger_compile()` 同时写 `.ingest_kick`；`app.py` 在 Windows 启
  `windows-ingest-watch` 线程消费信号，用 `sys.executable` 跑既有
  `bulk_ingest.py --limit 0 --minutes 15 --threads 1 --cpus '' --cpu-watermark 65`
  （无 AVX 时追加 `--no-ocr`）；成功且 marker 未变才清信号，失败/运行中遇到新上传
  保留信号。真实 GUI 实测上传 `.md` 约 30 秒内 `completed / ingested=true`，向量库
  2→3，语义检索命中新内容。
- **S-700（中，md/txt/csv/html 不进快速/夜间编译）**：`fast_compile.EXTS` 与
  `night_worker.collect_docs()` 都漏了这些扩展名，`compile_one` 的 md/txt 分支成
  死代码，`fast_compile.read_text` 又依赖未安装的 markitdown。修：两个收集器纳入
  `.md/.markdown/.txt/.csv/.html`；`fast_compile.read_text` 与
  `night_worker.compile_one` 对 md/markdown/txt/csv 用 UTF-8 直读，html 去
  script/style 与标签，仍跳过 0 字节与隐藏/临时文件。真实 GUI 点「编译文档」把
  `待处理=2` 的 txt + md 成功编译 2 篇，图谱节点 19→36、边 30→84。
- **回归**：新增 `test_windows_ingest_s699.py` 4 条、`test_compile_text_formats_s700.py`
  2 条；旧 HEAD 临时 worktree **6 failed**，修后 **6 passed**；定向 26 passed。
- **边界保留**：`S-698`（旧 Linux cron `doctor.py` 不支持 Windows）只登记未修，
  不从 Windows 界面/四服务调用；A-10 的 Windows 10、真正 x64、真实 PaddleOCR
  仍未验收。

完整真实 GUI 记录：`../audit-20261227/windows-vm-test-20261227/s699-s700-windows-daily-gui.md`。

## 代码 / 文档提交

- `7359adda7` S-699：Windows 新壳上传后补自动向量入库
- `2c6a8075a` S-700：快速/夜间编译纳入 md、txt、csv、html
- `f0a37bd7b` 2.0.65：版本、说明与 Windows 真实链路证据
- `0e3d1b4f9` 2.0.65：重建通用 macOS KBShell（tag peeled 指向本提交）

## 工程验证

- 旧 HEAD 临时 worktree：S-699 4 failed、S-700 2 failed（`s699-s700-before-red.txt`）；
  修复后 6 passed；定向 26 passed。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2065-pre`）：
  **1638 passed + 180 passed**（61.09s + 1.82s；hv 68s / 1.03GB / rc=0，
  `../audit-20261227/full-check-2065-pre-raw.log`）。
- `kb_ver.sh --check` ✓ 2.0.65；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK；`secret_scan.sh` 阻断 0 / 提示 2；
  `git diff --check` 无输出。
- 真实 Windows 11 **ARM64 + x64 模拟环境**（Python 3.12.10 AMD64，无 AVX）的
  2.0.64 安装副本上，先覆盖 5 个修复文件跑真实 WebView2 GUI：配置真实 DeepSeek
  模型并对话；上传 docx/txt/md；验证修复前后自动入库与快速编译；生成 3 张知识页
  （质量 100）；语义检索命中；无 console/page 错误。包构建后在 Windows 官方升级
  到 2.0.65，再复核 API 与安装文件哈希。

## 三平台包（2.0.65）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.65_all.fpk` | 87,594,214 | `03f4518ecb3ee3f72e59ddd0dd3689fc810ace14613c47ff6a1988fe11c4d049` |
| `知识中枢-2.0.65-macOS.dmg` | 53,547,719 | `3a936a76dc0813e62818c25aedf0eecc145f99d70b672b2f9f3262bbc9eadd8e` |
| `知识中枢-2.0.65-Windows-x64.zip` | 104,336,480 | `9cd82e2e50ac9359962d0598433e1c9416fb22d04956589fb362ad6a46c5ec24` |

- 构建 hv：shell 6s / 0.04GB；FPK 15s / 0.01GB；DMG 34s / 0.35GB；
  Windows 3s / 0.02GB；全部 rc=0（`build-*.log`）。
- 包回读（`package-audit.txt`）：FPK 外层 38 条、app 3327 条（2926 文件）、
  私有条目 0；Windows ZIP 8387 条、私有 0；DMG payload 2975 文件、私有 0。
  关键源码/测试/文档文件在对应包中全部逐字节 SHA 匹配（`ALL_KEY_MATCH=True`）。
  三包 `KBShell` 与本地/仓库同为
  `bd2573bb72b4f95f21519ef1b563aef37ef7a8c57327a0bc8dea70b64bbeecb7`
  （410,192 B）。
- **Gitee 三附件逐个完整下载回读 SHA-256 全匹配**（128s，`remote-release-verify.txt`）；
  **GitHub 三附件 API 的 size + sha256 digest 全匹配**（同文件）。

## 双站发行版

- **GitHub**：发行版 **499152657**，`v2.0.65` 三附件（ASCII 名
  `kb-agent_2.0.65_all.fpk`、`KnowledgeHub-2.0.65-macOS.dmg`、
  `KnowledgeHub-2.0.65-Windows-x64.zip`）size/digest 与本地一致。
- **Gitee**：发行版 **1522794**，主附件 `知识中枢-2.0.65-macOS.dmg`、
  `kb-agent_2.0.65_all.fpk`、`知识中枢-2.0.65-Windows-x64.zip` 均完整下载
  回读一致；Gitee 自动源码包 `v2.0.65.zip` / `.tar.gz` 不属于上传附件。
- 两站与本地均只保留 `v2.0.65` 标签/发行版（旧 `v2.0.64` 发行版由发布脚本清理，
  tag 由本地/两站删除：`old-tag-cleanup.log`）；下载页 `docs/下载.md` 已生成
  2.0.65 三平台表并通过 `--check`。

## 本机官方自升级（macOS）

- 操作 **`20261227-120114-bb7978`**：**2026-12-27 12:01:10 开始 → 12:02:22 done**，
  2.0.64 → 2.0.65（`update-final-status.json`）。`update-apply.log` 记录
  fetching → checking → updating → 重启连接短暂中断 → restarting → done。
- 升级后 `/api/about` = **2.0.65 / `0e3d1b4f9f4a14a8e505ae6ced4986e2d57adf51`**；
  `/api/health`: `status=ok`、version 2.0.65；`/api/stats`：docs 239 /
  chunks 28,610 / nodes 1,443 / edges 6,354 / compiled 237 / kpages 299；
  `/api/update/status`：`up_to_date`、`can_apply=false`。
- 安装副本 21 个关键源码/测试/文档文件与仓库逐字节一致
  （`installed-hashes-macos.txt`）；`/Applications/知识中枢.app/Contents/MacOS/知识中枢`
  与 Support、仓库三处 `KBShell` 同为 `bd2573bb…`（410,192 B）。

## Windows 官方自升级

- 官方接口 `POST /api/update/check` 读到 `update_available latest=2.0.65
  can_apply=True`；`POST /api/update/apply` 操作 **`20261227-120244-a772e0`**，
  12:02:44 queued → fetching → checking → updating → restarting（短暂连接失败）→
  **12:04:48 done**（`windows-update-apply.log`，124s）。
- 环境：Windows 11 ARM64 主机的 x64 模拟层、无 AVX；安装根仍是
  `C:\kb60\知识中枢-2.0.60`（原地更新），gateway 端口 8766。
  `/api/about` = **2.0.65 / `0e3d…`**，health ok、`/api/update/status`
  `up_to_date/can_apply=false`；`/api/stats`：docs 3 / chunks 3 / nodes 36 /
  edges 84 / compiled 3 / kpages 3。WebView2 主窗 `MainWindowHandle=395546`
  仍在，全部 `python.exe` 控制台窗口句柄为 0。
- 安装副本 21 个关键源码/测试/文档文件与仓库逐字节一致
  （`installed-hashes-windows.txt`）；`.kb-release.json` version=2.0.65 /
  tag=v2.0.65 / commit=`0e3d…`。

## 清理

- `dist/` 只留 2.0.65 三包、Windows zip `.sha256`、用户手册；旧 2.0.64 三包已删。
- `deploy/.build`、`mac/installer/.build`、知识根升级备份
  `系统数据/update/backups/20261227-120114-bb7978`、临时 Windows 测试目录
  `/Users/kevin/kbwin-2065` 与本轮临时文件已删（`cleanup.txt`）。
- 生产数据未改；NAS/Hnas 未动。

## 边界

仍没有真正的 x86-64 Windows / Windows 10 机器和真实 x64 PaddleOCR 验收；
本轮验证的是 Windows 11 ARM64 的 x64 模拟层（无 AVX）。**A-10 不关闭**；
S-698 旧 `doctor.py` 仅登记；NAS/Hnas 未验收。2.0.65 发布后由用户实测，
集中修完挑出的问题，再定**正式版**。
