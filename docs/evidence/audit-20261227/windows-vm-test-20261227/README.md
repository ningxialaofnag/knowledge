# Windows 11 实机验证（Parallels Desktop，2026-12-27）

目标：用真实 Windows 11 x64 复核 2.0.54 的 Windows 首次安装器、服务控制、读回和
登录启动；这只是本机 Parallels 的一台 Windows 11，不等于 Windows 10/ARM64/32 位或
完整普通用户日常流程已验收，**A-10 仍未关闭**。

## 环境与操作边界

- 宿主：这台 Mac；VM 名 `Windows 11`，Parallels Desktop 20.1.3；Guest：
  Windows 11 10.0.22000.2538 x64（`system.txt`）。
- 客户机预装 Python 3.12.10 x64（64 位确认见 `system.txt`）；旧站/智能体两个 venv
  是安装器创建的。
- 为了绕过启动时一直等待的 macOS 摄像头/蓝牙隐私提示，**临时关闭了该 VM 的
  “自动共享摄像头/蓝牙”**（未改 macOS 隐私权限，未点授权）。原始设置备份在
  `/private/tmp/windows11-config-before-20261227.pvs`，测试结束要恢复。
- 因当时 Windows 没有登录的交互用户，所有 install/服务/注册表命令通过
  `prlctl exec` 以 SYSTEM 运行；`%APPDATA%` 指针在 systemprofile，知识根选了
  `C:\kb-root`。因此**普通桌面用户交互、浏览器实际渲染与自动登录后的会话启动**
  仍未在这份记录中验收。另建了临时用户 `kbqa`，未用于验收，清理时要删除。
- 测试用知识根：`C:\kb-root`；程序目录：`C:\kbinst\kbapp`；2.0.53 原包解压在
  `C:\kb-old53-check\kbapp` 用于复现旧问题。
- 认证/发布状态：测试期间 2.0.54 尚未上传公网；此处读回的是本地 2.0.54 源码包
  overlay（保留旧 venv/模型）的版本号；**官方自动升级/卸载结果由发布证据补**。

## 实机发现（旧 2.0.53 包）

1. **S-671：管道输出 GBK 崩溃**（`s671-old-check-gbk-crash.log`）
   - `chcp 65001` 后 `py -3.12 windows/setup.py --check`（stdout 为 Parallels 管道/
     重定向）报 `UnicodeEncodeError: 'gbk' codec can't encode character '\u2713'`。
   - 用临时 `PYTHONUTF8=1` 可绕过，安装继续。
   - 修：`windows/console.py::use_utf8_stdio()` + `.cmd` 的 `PYTHONUTF8=1`（2.0.54）。
2. **S-673：缺 VC++ 运行库**（`kb-install-first.log`）
   - 旧站 pip 成功、ONNX 91MB 与 tokenizer 下载成功；`make_encoder` 返回 None，
     安装器只报「向量模型自检失败」。
   - 单独 `import onnxruntime` 报 `ImportError: DLL load failed while importing
     onnxruntime_pybind11_state`；全新 Windows 系统目录只有 `*_clr0400` 的旧运行库，
     缺 `msvcp140.dll`。
   - 装微软 `vc_redist.x64.exe`（`https://aka.ms/vs/17/release/vc_redist.x64.exe`）
     后 `import onnxruntime` 报 1.32.0（`onnxruntime-after-vcredist.txt`）。
   - 修：2.0.54 `setup.py::onnxruntime_problem()` 实际导入，失败时先停下并给链接；
     不再让用户误以为是模型文件坏了。
3. **S-672：编码成功后 numpy 布尔判断**（`kb-install-retry1.log`）
   - 装好 VC++ 运行库后重跑：`make_encoder` 成功，编码本身完成，但自检脚本
     `len(v[0]) if v else 0` 对 numpy 数组报 `ValueError: The truth value of an array
     with more than one element is ambiguous`。
   - 修：`_encoder_probe_code()` 用 `len(v[0]) if len(v) else 0`。

## 2.0.54 代码实机读回

用 2.0.54 源码包 overlay 程序文件（保留已装 venv/模型/知识根）并启动：

- `setup.py --check`（**不设** `PYTHONUTF8`，管道输出）：7 项全部 ✓，中文正常
  （`setup-check-2.0.54.txt`）。
- `kbctl.py start`（同样不设 `PYTHONUTF8`，输出重定向到文件）：四个服务全部就绪
  （`kb-start-2.0.54.txt`），中文未崩。
- `kbctl.py status`：exit 0，四服务正常（`kbctl-status-2.0.54.txt`）。
- `GET /api/about` → 200，version **2.0.54**、`ok=true`
  （`api-about-2.0.54.json`）；`GET /` → HTTP 200，662,875 B（`http-root.txt`）。
- `kbctl.py restart` → exit 0，四服务停后拉起均健康（`kbctl-restart.txt`）。
- `autostart.py --status`：未开启；`--on` 写入当前用户 Run 的「知识中枢」值，命令为
  `"C:\kbinst\kbapp\runtime\venv\Scripts\pythonw.exe" "C:\kbinst\kbapp\windows\kbctl.py" start`；
  `--off` 后值不存在（`autostart-*.txt`）。
- 首次跑 `autostart.py` 还复现了 **S-674**：`ModuleNotFoundError: No module named
  'windows'`（`autostart-before-fix-error.txt`）；已修（导入前插 `BASE`），上述
  on/off 是通过修复后的脚本得到的。

## 仍待（随后同一轮补）

- 正式 2.0.54 包（含 S-674）的安装/自动升级与卸载；卸载不得删除 `C:\kb-root`。
- 测试结束后恢复 VM 摄像头/蓝牙自动共享设置，删除临时 `kbqa` 用户，停止 VM。
- Windows 10/ARM64/32 位、真实 PaddleOCR 首次模型下载/识别、杀毒拦截、普通桌面用户
  的完整 GUI 流程未验收；A-10 未关闭。
