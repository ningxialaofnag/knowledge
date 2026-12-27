# S-711：Windows 安装器误接受原生 ARM64 Python

日期：2026-12-27 16:47–16:52（Asia/Shanghai）。

## 环境

- Windows 11 专业版 10.0.22000，主机 **ARM64**（Parallels）。
- 现有安装：`C:\kb60\知识中枢-2.0.60`，`/api/about`=2.0.71
  / `fae5f094d9c3ae223ae069bb07b3f862e027d2ee`，四服务 8766/8767/8770/8771
  全部 200；主实例 Python 是 3.12.10 **AMD64**（x64 模拟层）。
- 复现用解释器：python.org 官方 `python-3.12.10-embed-arm64.zip`，
  10,413,299 B，SHA-256
  `3065efc3d382d1cda66757ac71ade11904fa6e350f5a97eb74811acd71ba5532`；
  解压到 `C:\Users\kevin\kbwin-2072\arm64py`。不安装、不改 PATH。
- 该 ARM64 Python 自报 `3.12.10 ... [MSC v.1943 64 bit (ARM64)]`、
  `sysconfig.get_platform()=win-arm64`、`struct.calcsize('P')*8=64`。
- 对照：现有 AMD64 Python 在 ARM64 主机上 `platform.machine()` 也返回
  `ARM64`，但 `sysconfig.get_platform()` 返回 `win-amd64`。因此不能用
  `platform.machine()` 判断当前解释器能否加载 win_amd64 轮子。

## 现象

用原生 ARM64 Python 运行 2.0.71 已安装的 `windows\setup.py --check --json`
（`02-arm64-python-before-fix.txt`，rc=1 仅因该已安装状态另有无 AVX 的 OCR 问题）：

- `"python": "3.12.10"`, `"python_bits": 64`, **`"python_problem": ""`**；
- `onnxruntime_problem` 也是空，直到 OCR 探针才提到“ARM64 无 AVX”。

S-667 只检查了版本和指针位数，所以把原生 ARM64 Python 当成可安装的 x64
Python。真正的安装会继续创建 venv、进入 pip；`deploy/requirements-windows.txt`
的二进制依赖是 win_amd64 轮子，原生 ARM64 解释器不能加载，失败会拖到依赖阶段，
与入口检查“Python ✓”矛盾。

## 修复

`windows/setup.py` 导入 `sysconfig`，新增
`SUPPORTED_PYTHON_PLATFORM = 'win-amd64'`；`python_problem()` 在版本与位数
检查后校验 `sysconfig.get_platform()`，只接受 `win-amd64`，拒绝时明确说明当前
构建平台、需要 Windows x64（AMD64）Python 3.12、不要选 ARM64 版本。
`inspect_install()` 增加只读字段 `python_platform`，不新增写盘。
可选 `platform_tag` 便于在非 Windows 单测中精确检查各构建平台。

新回归 `kb-next/tests/product/test_windows_setup_python_arch_s711.py`：

- `test_python_problem_accepts_windows_amd64_build`；
- `test_python_problem_rejects_native_arm64_build`；
- `test_python_problem_uses_build_platform_not_host_machine`。

## 验证

- 旧 HEAD `288efe0c9` 临时 worktree 抄入新测试：**3 failed**（旧函数没有
  平台参数/平台判断；`04-old-head-new-tests-red.txt`）。
- 修复后新回归 + 相邻安装器测试：**21 passed**
  （`05-new-and-adjacent-tests-passed.txt`）。
- macOS 全部 31 个 `test_windows*.py`：**127 passed**
  （`06-all-windows-tests-macos-after-fix.txt`）。
- 真实 Windows 11 ARM64+x64 模拟、2.0.71 安装副本先跑原有 30 个
  `test_windows*.py`：**123 passed / 1 skipped**（41.59s，`01-...txt`）。
- 同一 Windows ARM64 Python 上直接运行候选源码 `windows\setup.py --check --json`
  （从 Mac 共享目录，仅用来核对 Python 字段）：`python_platform=win-arm64`，
  `python_problem` 明确拒绝，不再显示 Python 通过
  （`03-arm64-python-candidate-fix.txt`）。正式安装副本的复核见发布后记录。
- 版本号升到 2.0.72 后完整门禁 `kb-next/scripts/check.sh`：**1652 + 182 passed**
  （hv `kb-check-2072-postbump`，68s / 0.84GB / rc0，
  `08-full-check-postbump-1652-182.txt`；升级版本前另有一次 97s 的
  `1652+182 passed`，`07-full-check-prebump-1652-182.txt`）；`kb_ver.sh --check`
  ✓ 2.0.72。S-711 修复提交 `874612eba`。
- **2.0.72 已发布并双端升级**：tag `v2.0.72`（`0031237…` → `498597a95…`）；
  GitHub release **499353703** / Gitee **1524297**；Mac op
  `20261227-170035-21fc83`（17:00:35→17:01:19 done）与 Windows op
  `20261227-170138-661e06`（17:01:38→17:03:16 done）均到 2.0.72；两安装副本
  34 个关键文件 SHA 全匹。Windows 升级后在正式安装副本上用同一 ARM64 Python
  自检：`python_platform=win-arm64`、`python_problem` 明确拒绝
  （`../../release-2.0.72-20261227/arm64-installed-check.json`）；安装副本
  31 个 `test_windows*.py` **126 passed / 1 skipped**。
  发布、三包回读、双站回读与清理见
  [`../../release-2.0.72-20261227/README.md`](../../release-2.0.72-20261227/README.md)。

## 边界

本项只修安装器对解释器架构的预检；不宣称原生 ARM64 平台受支持，也不改变
Windows x64 Python 在 ARM64 模拟层仍因无 AVX 而被拒绝的既有边界。
真正 x64/Windows 10、真实 PaddleOCR、第三方杀毒和标准用户全新安装仍未验收，
Windows 专项 A-10 不关闭。
