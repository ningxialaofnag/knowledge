# 知识中枢 2.0.54 发布与本机升级证据（S-669–S-674）

日期：2026-12-27 03:45–04:25（Asia/Shanghai）。基线 2.0.53（`78b08de41`，tag `v2.0.53`）。

## 本版内容

- **S-669 Windows 可选登录启动（代码层）**：`windows/autostart.py` +
  `windows/开机启动.cmd`，只写当前用户 HKCU Run 的「知识中枢」值，用 pythonw 调
  `kbctl.py start`；安装器 `--autostart` / `--no-autostart`。4 条回归。
- **S-670 Windows 卸载器（代码层）**：`windows/uninstall.py` +
  `windows/卸载知识中枢.cmd`；默认停服务、删启动项、删 `runtime\`，始终保留知识根和
  应用级指针；`--remove-program` 显式且先校验程序标记/拒绝知识根在程序目录内；退出后
  临时 .cmd 清理。9 条回归。
- **S-671 Windows 重定向输出 GBK 崩溃（Windows 11 实机复现）**：2.0.53 的
  `setup.py --check` 管道输出打印 ✓ 报 `UnicodeEncodeError: 'gbk'`；
  `windows/console.py::use_utf8_stdio()` + 六个 .cmd 的 `PYTHONUTF8=1`。3 条回归。
- **S-672 编码自检 numpy 数组真值判断（Windows 11 实机复现）**：`if v` 对 ndarray
  报 `ValueError`；改 `len(v[0]) if len(v) else 0`，提为 `_encoder_probe_code()`。2 条回归。
- **S-673 ONNX Runtime 实际导入预检（Windows 11 实机复现）**：全新 Windows 缺
  Microsoft Visual C++ 2015–2022 x64 运行库，`import onnxruntime` DLL load failed
  被 `find_spec` 掩盖；新增 `onnxruntime_problem()` 实际导入，先停下来并给
  `https://aka.ms/vs/17/release/vc_redist.x64.exe` 链接，重跑复用 venv/模型。4 条回归。
- **S-674 开机启动脚本直接运行 sys.path（Windows 11 实机复现）**：
  `autostart.py --status/--on` 报 `ModuleNotFoundError: windows`；在导入本地模块前
  插入安装根。1 条回归。

## 代码提交

- `7a0f60a30` S-669
- `492cb1e94` S-670
- `2c0f1c58a` S-671
- `9346f21a3` S-672
- `0eabee671` S-673
- `bd5f3c006` S-674
- `1166b6971` 版本/说明升至 2.0.54
- `dad753fed` Windows 11 实机证据/文档
- `e21dff9cb` 重建 2.0.54 通用 macOS 壳
- 本发布提交：`（提交后写回）`

## 工程验证

- 定点：S-669 4 + S-670 9 + S-671 3 + S-672 2 + S-673 4 + S-674 1，另含既有
  最终 `kb-next/tests/product/test_windows_*.py` **82 passed**（4.96s，
  `docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions.txt`）。
- 完整 `kb-next/scripts/check.sh`（S-669–S-671 后）：**1579 passed + 180 passed**
  （75.97s + 2.21s；hv 83s / 0.82GB，`audit-20261227/full-check-s671-raw.log`）。
- 完整 `kb-next/scripts/check.sh`（S-672–S-674 后）：**1586 passed + 180 passed**
  （59.59s + 1.68s；hv 64s / 0.79GB / 99%，rc=0，
  `audit-20261227/full-check-s672-s674-raw.log`）。
- `kb_ver.sh --check` ✓ 2.0.54；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK；`git diff --check` 干净。
- **Windows 11 实机**（Parallels，中文 Windows 11 10.0.22000；S-685 更正：实际是 ARM64 主机上的 x64 模拟环境，Python 3.12.10 AMD64，非真正 x64 硬件）：
  旧 2.0.53 包复现 S-671/S-673/S-672；装微软 vc_redist.x64 后 `onnxruntime 1.32.0`
  可导入；修好的 setup 实机输出 `KB_ENCODER_OK 2 512`、`KB_AGENT_IMPORT_OK`。
  合入 S-671–S-674 的 2.0.54 程序（源码 overlay，保留 venv/模型/根）四服务全部健康
  （`kbctl status` rc=0）、`/api/about` 200 / 2.0.54、`/` HTTP 200 662,875 B；`kbctl
  restart` rc=0；`autostart.py --status/--on/--off` 真实 HKCU Run 读写通过。详见
  `docs/evidence/audit-20261227/windows-vm-test-20261227/README.md`。
- 注意：以上实机由 SYSTEM 执行（当时无交互登录用户），不是普通桌面用户验收；Windows 10/
  ARM64/32 位、真实 PaddleOCR 模型下载/识别、杀毒拦截仍未验收；**A-10 未关闭**。

## 构建物（预发布时哈希）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.54_all.fpk` | 87,626,622 | `4d288102f0da8ee7c714697f0a0fb1b7ced89502ac4ecf635f45fa39dfe1466d` |
| `知识中枢-2.0.54-macOS.dmg` | 53,524,417 | `fe2a9bba01e80028b4df87af6f13d111254cd3957993a7c62f4589162c9a8893` |
| `知识中枢-2.0.54-Windows-x64.zip` | 93,364,324 | `4643883c832861e313e01ff2b52d6d4c4ef8049905a062e5c834c2debf27259a` |

（字节数最终以 `artifacts-sha256.txt` 与 `ls -l dist/` 为准；发布上传、双站 release
ID、本机官方自升级、清理与 Windows 11 正式包升级/卸载结果随后补入本文件。）

## 双站发布与本机升级

待发布后补：GitHub/Gitee release ID、附件核对、本机 `/api/about` 与 shell 哈希、
Windows 11 正式包自动升级与卸载记录、清理结果；A-10 保持未关闭。

## 2.0.54 实际上传结果（后被 2.0.55 取代）

- 上传在 04:23:02 起运行 131s（`release-upload.log`）：GitHub 发行版 **498823954**、
  Gitee 发行版 **1521813**，各三附件上传成功；清理了两站的 v2.0.53 旧发行版。
- 脚本最后 exit 1 **不是上传失败**：上传期间本地已经为 S-675 升到 2.0.55 并改了
  README，上传脚本生成/核对 2.0.54 下载页时发现本地源码是 2.0.55，故 `check-docs`
  报文案不一致；两站 2.0.54 发行版已经建成。随后的 2.0.55 发布会清理 v2.0.54。
- 2.0.54 没有在本机或 Windows 11 走官方自升级；紧接发布 S-675 的 2.0.55，由
  2.0.55 发布证据记录官方升级与卸载实机。
