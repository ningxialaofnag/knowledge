# 知识中枢 2.0.63 发布与本机升级证据

日期：2026-12-27 09:30–09:45（Asia/Shanghai）。基线 2.0.62（`c63866104`）。
发布 tag `v2.0.63`（annotated `31f96d7649b790fa271d2091dc19f38dbe8227c5`，
peeled **`64d7eab766f7c8ffc99e9e9caa0b5787e00c05d9`**）。

## 本版内容

- **S-691（Windows，BM25 索引重建）**：`bm25_fast.load()` 无条件用
  `np.load(..., mmap_mode='r')`。Windows 上被 mmap 的 `.npy` 仍持有文件映射，
  后台重建/定时刷新在子进程 `bm25_build.py` 调 `save()` 时，`os.replace()` 覆盖旧文件
  被拒（`PermissionError(13, '拒绝访问。')`），索引无法更新。
  修：新增 `_load_mmap_mode()`：Windows 返回 `None`（数组整块读入内存、释放句柄），
  POSIX 保持 `'r'`；根 `bm25_fast.py` 与抽取的 `kb-next/src/kb_core/bm25.py` 同步；
  新增 `test_bm25_windows_mmap_s691.py`。
- **Windows 直接对照**（Parallels Windows 11 ARM64 VM 的 x64 模拟层，Python 3.12.10
  AMD64，numpy 2.3.5）：HEAD 旧码 `load_type=memmap`、`REBUILD_SAVE=FAIL
  PermissionError(13)`；修复版 `load_type=ndarray`、`REBUILD_SAVE=OK`
  （`docs/evidence/audit-20261227/s691-bm25-windows-mmap-raw.txt`）

## 代码 / 文档提交

- `12017c4a6` S-691：Windows BM25 索引用内存加载，解除 mmap 文件占用
- `18853986c` 2.0.63：版本与说明（README / README.en / 安装-Windows / CHANGELOG / PLAN）
- `64d7eab76` 2.0.63：重建通用 macOS KBShell（tag peeled 指向本提交）

## 工程验证

- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2063b`）：**1627 passed + 180 passed**
  （70.96s + 2.96s；hv 77s / 0.95GB / rc=0，`../audit-20261227/full-check-2063b-raw.log`）。
- `kb_ver.sh --check` ✓ 2.0.63；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK；`secret_scan.sh` 阻断项 0 / 提示项 2；
  `git diff --check` 无输出。
- `test_bm25_windows_mmap_s691.py` 1 passed；kb-next 检索相邻测试 15 passed；
  根 `tests/test_bm25_incremental.py` 5 passed。

## 三包（2.0.63）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.63_all.fpk` | 87,575,718 | `3d8600ec7a530e24f8bf109f307ca75775533fd36c975856728670a972d13d29` |
| `知识中枢-2.0.63-macOS.dmg` | 51,967,343 | `92622d6ea23fbd7504b24cf0748d5450a0086bfe72e1cfae6ad36878299e20c0` |
| `知识中枢-2.0.63-Windows-x64.zip` | 101,507,690 | `bc73a76c0a0ac204dda14024609b8e812340fb5e3916419a5cb4e8056f378ade` |

- 构建 hv：shell 10s / 0.23GB；FPK 15–16s / 0.01GB；DMG 24s / 0.35GB；
  Windows 3s / 0.02GB；全部 rc=0（`build-*.log`）。
- 三包回读（`package-audit.txt`）：FPK app 3327 条目 private=0、amr=0；
  Windows zip 8261 条目 private=0；DMG payload 2975 文件 private=0。
- 三包内的 `bm25_fast.py` 与 `kb-next/src/kb_core/bm25.py` SHA-256 均与主线一致：
  `55629478d8e68d03a2b2e2be4b775dbf06f526e8b9c484d3267d947bd66f12bc` /
  `6028c08fee871c12c280d065716a3d6e22312d4aed057191a4773ed27afe2bc7`。

## 双站发行版

- **Gitee**：发行版 **1522213**，`v2.0.63` 三附件：DMG 51,967,343、
  FPK 87,575,718、Windows zip 101,507,690；旧 v2.0.62 发行版（1522134）已清理。
- **GitHub**：发行版 **499062636**，三附件（`KnowledgeHub-2.0.63-macOS.dmg`、
  `kb-agent_2.0.63_all.fpk`、`KnowledgeHub-2.0.63-Windows-x64.zip`，大小同上，
  state=uploaded）；两站均只留 `v2.0.63` 发行版与 tag（`remote-release-verify.txt`）。
- 两站/本地 tag 均仅剩 `v2.0.63`；旧 v2.0.62 tag 已删。

## 本机官方自升级

- 操作 **`20261227-094131-b5bb8c`**：`2026-12-27 09:41:31` 开始 →
  `09:42:41` 完成 → **done**，2.0.62 → 2.0.63（`update-final-status.json`）。
- 升级后 `/api/about` = **2.0.63 / `64d7eab766f7c8ffc99e9e9caa0b5787e00c05d9`**；
  `/api/health` ok / version 2.0.63（`post-health.json`）；`/api/stats`：
  nodes 1443 / edges 6354 / docs 239 / chunks 28548 / compiled 237 / kpages 299；
  `/api/update/status`：up_to_date、can_apply=false（`update-status-after.json`）。
- 安装副本 `bm25_fast.py`、`kb-next/src/kb_core/bm25.py`、`config.py`、README、CHANGELOG
  与主线 SHA-256 一致；三处 KBShell 均
  `28a575ce62bb5b62f033bb974defc464a20359f20de012d2f957ddcb0960af7b`
  （`installed-hashes-check.txt`）。

## 发布过程更正

发布前误执行 `kb_release.py --help`，脚本不识别该参数，按无 `--site` 执行发布；
当时远端 main/tag 尚未包含 2.0.63 提交，误建了指向旧 main 的发行版。发现后立即中止，
核对并删除误建的 GitHub 499060750 / Gitee 1522208 与旧远端 tag，推送 main/tag 后重发得到
上列最终发行版；误建项未保留。同轮修复 S-692：改用 `argparse`，`--help` 只打印用法退出 0，`--site` 限定 both/github/gitee，未知参数或缺值退出 2 且不调用发布；新增 `test_kb_release_cli_s692.py` 4 条，完整门禁 `kb-check-2063c` **1631+180 passed**（80s / 1.03GB，`../audit-20261227/full-check-2063c-raw.log`）。

## 清理

- `dist/` 只留 2.0.63 三包、Windows zip `.sha256` 与用户手册.pdf；旧 2.0.62 三包/散列已删。
- `deploy/.build`、`mac/installer/.build` 已删；知识根升级备份
  `系统数据/update/backups/20261227-094131-b5bb8c` 已清。

## 边界

Windows 侧本轮只做真机（同一 ARM64 + x64 模拟环境）文件锁/索引加载库级对照，未重新
安装/运行 2.0.63 的 Windows 完整应用或 GUI；真正 x86-64 Windows、Windows 10、原生
ARM64/32 位、真实 x64 PaddleOCR 与完整日常 GUI（配模型、编译、知识页、检索、聊天）
仍未验收，**A-10 不关闭**；NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户。
