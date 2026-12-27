# 知识中枢 2.0.61 发布与本机升级证据

日期：2026-12-27 08:00–08:10（Asia/Shanghai）。基线 2.0.60（`940d11e49`）。
发布提交 **`ba008a6744ce0cd5c62a79939b9d5be1fab88af6`**，tag `v2.0.61`
（annotated `7c0ef7cb678331543966f30d1b2e89930bae5c45`）。

## 本版内容

1. **S-685 实测环境更正**：此前写作“Windows 11 x64”的 Parallels VM 实际为
   Windows 11 ARM64（`Win32_OperatingSystem.OSArchitecture=ARM 64 位`，CPU=Apple
   Silicon ARMv8）；其 Python 3.12.10 AMD64 在 x64 模拟层运行。README、README.en、
   CHANGELOG、下载页、安装-Windows、HANDOFF、审计与历史证据统一更正；真正
   x64 Windows、Windows 10、原生 ARM64/32 位仍未验收，A-10 不关闭。
2. **S-686 无 AVX 的 OCR guard 与安装自检**：该模拟层
   `PF_AVX_INSTRUCTIONS_AVAILABLE=False`；PaddlePaddle 3.3.1 的 `libpaddle.pyd`
   import 报 WinError 1114 / `NameError: libpaddle`；真实扫描 PDF 上传后 OCR 返回
   0 字，app 8770 进程消失、8766 `/api/about` 502、`kbctl status`=1，而旧安装器
   `--check` 全 ✓。修：`paddle_boot.runtime_problem()` 查 AVX；
   `ocr_engine.get_ocr()` 导入前抛可读错误；`setup.paddle_ocr_problem()` 真实 import
   Paddle/PaddleOCR，`install()` 无 AVX 提前拒绝，`inspect_install/--check` 显示并
   计入“扫描件 OCR ✗”。覆盖后同一 PDF 上传 0.4s 返回、app 不崩、status=0、
   `/api/about` 200。
3. **S-687 Windows 后台控制台黑窗**：`DETACHED_PROCESS` 经 venv 的 python.exe
   launcher 转发给基解释器后仍会新建可见控制台。根与 `kb_core` 两份
   `detached_process_kwargs()` 改 `CREATE_NO_WINDOW + CREATE_NEW_PROCESS_GROUP`；
   Windows 覆盖后四服务健康、所有 `python.exe` `MainWindowHandle=0`；
   WM_CLOSE 关窗后四端口全停，`启动知识中枢.cmd` 重开后四服务与窗口恢复、无黑窗。

## 代码与文档提交

- `1120ec4b5` S-687：Windows 后台服务不再弹出可见控制台窗口
- `6496fcc8a` S-686：Windows 无 AVX 时在导入 Paddle 前挡住并让安装自检不再假通过
- `8698a6911` 2.0.61：更正 Windows ARM64 实测环境并记录 OCR guard 与无黑窗修复
- `ba008a674` 2.0.61：重建通用 macOS 壳（发布提交 / tag `v2.0.61`）

## 工程验证

- Windows 相关 `pytest -q tests/product -k windows`：**119 passed**。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2061`）：**1620 passed + 180 passed**
  （74.60s + 2.12s；hv 86s / 0.82GB / 98% 单核；rc=0，
  `audit-20261227/full-check-2061-raw.log`）。
- `kb_ver.sh --check` ✓ 2.0.61；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK。
- Windows 2.0.61 zip 内关键文件与仓库一致（`config.py`、`paddle_boot.py`、
  `ocr_engine.py`、`windows/setup.py`、根与 kb_core 两份 `rag_utils.py`、
  `windows/kbshell.py`）；SHA-256 清单文件与 zip 实际哈希一致。
- Windows 11 ARM64 + x64 模拟实测细节见
  `docs/evidence/audit-20261227/windows-vm-test-20261227/s685-s687-windows-arm64-ocr-console.md`。

## 双站发布

- **Gitee**：发行版 **1522011**，三附件（`kb-agent_2.0.61_all.fpk` 87,656,062 B；
  `知识中枢-2.0.61-macOS.dmg` 51,492,799 B；`知识中枢-2.0.61-Windows-x64.zip`
  97,896,325 B）；旧 v2.0.60 发行版已清理。日志 `release-upload-gitee.log`。
- **GitHub**：发行版 **498998265**，三附件（`kb-agent_2.0.61_all.fpk`、
  `KnowledgeHub-2.0.61-macOS.dmg`、`KnowledgeHub-2.0.61-Windows-x64.zip`，大小
  同上）；旧 v2.0.60 发行版已清理。日志 `release-upload-github.log`。
- 两站 tag `v2.0.61` 均指向 `ba008a674`；本地/Gitee/GitHub 只剩 v2.0.61；
  核对结果 `remote-release-verify.txt`。下载页自动表已是 2.0.61，两站链接一致。

## 本机官方自升级

- 升级操作 **`20261227-080719-4ea91b`**：queued → fetching → checking → updating →
  **done**；`2026-12-27 08:08:34 已升级到 2.0.61`（`update-final-status.json`）。
- 升级后 `/api/about`：2.0.61 / `ba008a6744ce0cd5c62a79939b9d5be1fab88af6`；
  `/api/health`：ok；`/api/stats`：nodes 1443 / edges 6354 / docs 239 / kpages 299 /
  compiled 237；`/api/update/status`：up_to_date、can_apply=false（`post-*.json`）。
- 安装副本 `config.py`、`ocr_engine.py`、`paddle_boot.py`、根与 kb_core 的
  `rag_utils.py`、`windows/{setup,kbshell}.py`、`mac/KBShell` 与主线逐字节一致；
  三处 KBShell SHA-256 = `d93de5de8e2a66f7de6a55895bd92b4d8903999e079a7139cb4b79d8b75bf81c`
  （`installed-hashes-check.txt`）。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.61_all.fpk` | 87,656,062 | `9e189d415cf2823b93de892edfd8751747af19227fef0d8445af58bea0a3034e` |
| `知识中枢-2.0.61-macOS.dmg` | 51,492,799 | `a5a7ab6129542422c06e455c70284b39ec6defd598f2d5c0f59cf01f81d34471` |
| `知识中枢-2.0.61-Windows-x64.zip` | 97,896,325 | `56a057cdef2138754df3667b0387b3b17534d6ef31925df390bbaeb596df9d21` |

- 构建：`hv kb-build-2061-shell`（13s / 0.27GB）、`kb-build-2061-fpk`
  （25s / 0.01GB）、`kb-build-2061-dmg`（40s / 0.35GB）、`kb-build-2061-win`
  （6s / 0.12GB），全部 rc=0；日志 `build-*.log`。
- 清理：`dist/` 只留 2.0.61 三包 + `.sha256` + `用户手册.pdf`；
  `deploy/.build`、`mac/installer/.build`、知识根升级备份
  `系统数据/update/backups/20261227-080719-4ea91b` 已删；本地/双站旧 v2.0.60 tag
  已删。
