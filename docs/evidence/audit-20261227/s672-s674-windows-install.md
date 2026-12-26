# S-672 / S-673 / S-674：Windows 11 实机首装暴露的安装器问题

日期：2026-12-27 04:00–04:20（Asia/Shanghai）。环境和原始输出见
`windows-vm-test-20261227/README.md`；这里是问题和修复的索引。

## S-672：编码自检成功后的 numpy 数组真值判断

- 现象：Windows 11 上装好 ONNX Runtime 后的重跑，`make_encoder` 已成功，编码也执行了，
  但 `print("KB_ENCODER_OK", len(v), len(v[0]) if v else 0)` 报
  `ValueError: The truth value of an array with more than one element is ambiguous`。
- 根因：`embed_onnx.OnnxEncoder.encode()` 返回 `numpy.ndarray`，多元素数组不能做 `if`。
  旧测试只验证依赖下载/模型文件，没有跑成功的编码自检。
- 修法：`windows/setup.py` 提出 `_encoder_probe_code()`，改用
  `len(v[0]) if len(v) else 0`。
- 回归：`kb-next/tests/product/test_windows_encoder_probe_s672.py` 2 条；一条用真实
  numpy 数组 + 临时假 `embed_onnx` 实际调用 `_encoder_probe`，旧代码在该测试下失败。
- 实机读回：修复后的 setup 在 Windows 11 上输出 `KB_ENCODER_OK 2 512`
  （`windows-vm-test-20261227/kb-install-retry2.log`）。

## S-673：缺 Visual C++ 运行库时给出可操作提示

- 现象：全新 Windows 11 上旧站 pip 与 91MB ONNX 模型都成功，最后只报「向量模型自检
  失败」；实际 `import onnxruntime` 报 `ImportError: DLL load failed while importing
  onnxruntime_pybind11_state`。系统缺 `msvcp140.dll`（只有旧 `*_clr0400` 运行库）。
- 根因：`_module_missing` 只用 `find_spec('onnxruntime')`，测不到二进制扩展导入；
  `make_encoder` 捕获 ImportError 后静默返回 None。
- 修法：`windows/setup.py::onnxruntime_problem()` 真实 import；失败时明确说明常见原因是
  缺 Microsoft Visual C++ 2015–2022 x64 运行库，给微软官方
  <https://aka.ms/vs/17/release/vc_redist.x64.exe> 链接，并说明重跑会复用 venv/模型。
  安装在下载模型前检查；`verify_runtime`、`inspect_install`、`print_inspect` 共用。
- 回归：`kb-next/tests/product/test_windows_onnxruntime_s673.py` 4 条（DLL 失败提示、
  成功导入、缺 python 不误报、`--check` 的 `ok=false`）。
- 实机读回：Windows 11 上安装微软 `vc_redist.x64.exe` 后 `import onnxruntime` 输出
  1.32.0（`onnxruntime-after-vcredist.txt`）。新安装器现在会提前停下给出提示，而不是
  下载完 91MB 模型后只报错。

## S-674：开机启动脚本直接运行时的 sys.path

- 现象：`runtime\venv\Scripts\python.exe windows\autostart.py --status/--on` 报
  `ModuleNotFoundError: No module named 'windows'`；双击 `开机启动.cmd` 同样走这条路径。
- 根因：`autostart.py` 只在 `_setup_module()` 里插安装根，但 `main()` 先导入
  `windows.console`（S-671 新增）；直接跑脚本时 `sys.path[0]` 是 `windows\`。
- 修法：`autostart.py` 顶层先插 `BASE = 安装根`。回归
  `kb-next/tests/product/test_windows_autostart_script_s674.py` 1 条（任意 cwd 子进程）。
- 实机读回：修复后 `--status`、`--on`（真实 HKCU Run 值）、`--off` 均通过；
  `autostart-before-fix-error.txt` 存旧报错，`autostart-on.txt` 等存修复后输出。

## 验证汇总

- Windows 11 ARM64（x64 模拟层） 实机（旧 2.0.53 包）：S-671 先在 setup --check 复现，S-673 在首次安装
  复现，S-672 在装上 VC++ 后复现；逐项修复后首次安装成功、四服务健康。
- 2.0.54 源码 overlay：`setup --check` 7 项 ✓、`KB_ENCODER_OK 2 512`、
  `KB_AGENT_IMPORT_OK`、`kbctl start/status/restart`、`/api/about`=2.0.54、`/` 200、
  登录启动 HKCU Run on/off。
- macOS 全量门禁（S-672–S-674 后）：**1586 + 180 passed**（59.59s + 1.68s；
  hv 64s / 0.79GB / 99%，`full-check-s672-s674-raw.log`）。
- Windows 实机是 VM/SYSTEM、Python 3.12.10 x64；不能代替普通用户桌面和 Windows 10。

## 边界

- A-10 不关闭；无 Windows 原生桌面壳，Windows 10/ARM64/32 位、OCR 真实模型下载与
  识别、杀毒拦截、普通交互用户完整流程未验收。
- 正式 2.0.54 包官方自动升级/卸载记录随后写入；测试后恢复 VM 自动共享设置、删除临时
  用户并停 VM。NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 未碰。
