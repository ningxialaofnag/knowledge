# Windows 11 实机验证（Parallels Desktop，2026-12-27）

> **架构更正（2026-12-27 07:50，S-685）**：本目录 2.0.54–2.0.60 记录中的
> “Windows 11 x64”是误标。本 VM 实际为 **Windows 11 ARM64**（Win32_OperatingSystem
> OSArchitecture=ARM 64 位；CPU=Apple Silicon ARMv8），运行的是 **x64 Python 3.12.10
> 在 x64 模拟层**。这些结果只证明该 ARM64+x64 模拟环境；真正的 x86-64 Windows、
> Windows 10、原生 ARM64/32 位仍未验收，A-10 不关闭。证据见
> [`s685-s687-windows-arm64-ocr-console.md`](s685-s687-windows-arm64-ocr-console.md)
> 与 [`s685-architecture.txt`](s685-architecture.txt)。
>
> **续测（S-686 / S-687，2.0.61）**：该模拟层没有 AVX，旧 2.0.60 的真实
> PaddleOCR 会失败并令 app 服务消失；覆盖后安装器明确报“扫描件 OCR ✗”且 app
> 不再崩溃。同一轮还修了 `DETACHED_PROCESS` 经 venv 转发后四服务各弹一个
> `python.exe` 黑窗的问题（`CREATE_NO_WINDOW`）。详见同一份续测记录。

目标（旧标题，S-685 更正）：原写作 Windows 11 x64，实际为 ARM64 + x64 模拟；复核 2.0.54 的 Windows 首次安装器、服务控制、读回和
登录启动；这只是本机 Parallels 的一台 Windows 11，不等于 Windows 10/ARM64/32 位或
完整普通用户日常流程已验收，**A-10 仍未关闭**。

## 环境与操作边界

- 宿主：这台 Mac；VM 名 `Windows 11`，Parallels Desktop 20.1.3；Guest：
  Windows 11 10.0.22000.2538 ARM64（x64 模拟）（`system.txt`）。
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

## 最终结果（2.0.58 官方升级成功、卸载修复、清理）

- **正式包官方升级 2.0.54→2.0.58 成功**（`update-wait-2.0.58.txt`）：
  fetching→checking→updating→restarting→**done**，`05:09:27` 日志
  `已升级到 2.0.58`；升级后 `/api/about`=2.0.58 / `582de2c401be`、`/api/health` ok、
  `/` HTTP 200；`kbctl status` 四服务正常（`api-about-2.0.58.json`、`kbctl-status-2.0.58.txt`）。
  这次走的是旧 2.0.54 worker：S-677 的 kbctl GBK 兼容、S-678 的旧端口 env 回退、
  S-676 的新 worker UTF-8 全部在实机路径上得到验证。
- **2.0.58 的卸载清理卡住（S-679）**：默认删 runtime 与 `--remove-program` 在 8s/90s
  后均未删；清理 cmd 在父进程退出后不结束。把修复后的 `uninstall.py` 覆盖到 2.0.58
  剩余程序目录重测：`卸载知识中枢.cmd --yes --remove-program` 15 秒内 `APP_DIR_REMOVED`，
  `C:\kb-root\日志\update.log` 与指针仍在（`uninstall-remove-program-fixed.txt`）；
  2.0.59 发布包含同一修复。
- **清理**：删除了 `C:\kbinst`、`C:\kb-old53-check`、`C:\kb-root`、系统 profile 的
  知识中枢指针、临时 `kb-*` 文件/目录和临时用户 `kbqa`；验证 `ROOT_GONE/KBINST_GONE/KBQA_GONE`。
  摄像头/蓝牙自动共享写回 on（`config.pvs` 中两个 `<Enabled>1</Enabled>` 已核对）。
  VM 已发出关闭，Windows 内已写 termination 日志；但测试结束时 Parallels 仍显示
  `Windows 11: stopping`，`prl_vm_app` 根进程 13000 未回收（需重启 Parallels Desktop
  或宿主后清理）。没有改 macOS 隐私授权，也没有保留任何 Windows 测试源码/知识根。
- 未再在 Windows 11 从零安装 2.0.59（2.0.58 的官方升级与同版 uninstall.py 重测已覆盖
  本轮修复）；A-10 仍未关闭：无原生桌面壳，Windows 10/ARM64/32 位、真实 PaddleOCR、
  普通交互用户完整流程未验收。NAS/Hnas 未动。
