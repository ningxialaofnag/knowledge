# A-10 · Windows 11 ARM64 客户端桌面：官方 `安装知识中枢.cmd` 与 `启动知识中枢.cmd` 入口端到端

时间：2026-12-28 04:07–04:20（北京时间；运行 20:07:59Z–20:20:20Z）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动、不安装产品到生产、不动生产与 NAS**。

结论：在 GitHub 托管的 **Windows 11 Enterprise ARM64 客户端桌面**（25H2，10.0.26200，
`InstallationType=Client`，ProductType=1，Cobalt 100 4 核，交互会话 2，`runneradmin`、`is_admin=true`，
Prism x64 模拟并暴露 AVX/AVX2）上，把官方 x64 Python 3.12.10 按 python.org 默认方式安装（含 `py`
启动器，不加 PATH），实测 `py -3.12` → 3.12.10 `win-amd64`。随后**不直接调用 `setup.py`，而是用用户双击的官方入口**：
`windows\安装知识中枢.cmd --root <空知识根> --yes --no-start` → **rc=0（538.2 s）**，输出以
「安装完成。下次启动可双击：windows\启动知识中枢.cmd」结束，`postcheck` **ok=true**、七项全 true；
再执行 `windows\启动知识中枢.cmd` → **rc=0**，由 `start "" pythonw windows\kbshell.py` 拉起
`kbshell`（pid 2324/4844），出现 **1 个可见原生窗口**（标题 `知识中枢`、类
`WindowsForms10.Window.8.app.0.aec740_r18_ad1`、rect `[78,78,1122,866]`），四服务全 200、
`/api/about`=2.0.72 / ok=true；对该窗口发 **WM_CLOSE** 后约 **10.8 s** 内核与四服务全部退出、四端口全关。
**官方 .cmd 安装/启动入口在该客户端镜像上的端到端补验通过**。A-10 仍剩 Windows 10 客户端桌面、
Windows 11 x64 原生客户端桌面、商业杀毒实时防护与 SmartScreen 下载信誉未验收，**A-10 不关闭**。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52164510241](https://github.com/ningxialaofnag/knowledge/actions/runs/52164510241)（`run_number=3`，job `161304909912`，`conclusion=success`，20:07:59Z–20:20:20Z，测试 `elapsed_s=644.3`、`errors=[]`），临时分支 `a10-win11-arm-cmd-entry-2072`（head `6c1d5dab0`，运行后已删除） |
| 运行器 | GitHub 托管 `windows-11-arm`：Windows 11 Enterprise **25H2** 10.0.26200，ARM64 客户端桌面，Cobalt 100 4 核，交互会话 2，`runner_name=GitHub Actions 1000000532` |
| 解释器 | 官方 `python-3.12.10-amd64.exe` 按 `/quiet InstallAllUsers=1 PrependPath=0 Include_launcher=1 Include_test=0 TargetDir=C:\kbpy312x64 Shortcuts=0` 安装；`py -3.12` 探针 rc=0、`3.12.10 … 64 bit (AMD64)`、`win-amd64`；`.cmd` 实际选中的解释器分支 `interpreter_branch=py -3.12` |
| 安装目录 / 知识根 | 管理员 `D:\a\_temp\kb-a10-win11arm-cmd-entry-2.0.72`（`app\知识中枢-2.0.72`、`kb-root`）；知识根指针为 runner 自己的 `C:\Users\runneradmin\AppData\Roaming\知识中枢\知识存储位置.txt` |
| 安装预检 / 后检 | `precheck` ok=false（空测试区）、`python_platform=win-amd64`、`python_problem=""`；安装后 `postcheck` **ok=true**，`steps` 七项（root/venv/agent_venv/base_deps/ocr/agent_deps/models）全 true，`python_problem`/`onnxruntime_problem`/`ocr_problem` 均为空 |

## 入口验收（`runner/result.json`）

| 断言 | 实测 |
|---|---|
| 安装入口 | `windows\安装知识中枢.cmd --root <空知识根> --yes --no-start`（`cmd.exe /d /c`）；`install_cmd_rc=0`、`install_cmd_elapsed_s=538.2`、`install_cmd_reported_done=true`（日志末行「安装完成。下次启动可双击：windows\启动知识中枢.cmd」） |
| 安装后自检 | `postcheck_ok=true`、七项全 true、`runtime_python_exists=true`、`postcheck_python_platform=win-amd64` 且三个 problem 字段为空 |
| 指针 | `pointer_path=C:\Users\runneradmin\AppData\Roaming\知识中枢\知识存储位置.txt`、`pointer_after_install_exists=true`、`pointer_after_install_points_to_root=true`（驱动里的 `pointer_before_exists` 键实际也是在安装之后记录的，命名有误；有效断言是后两项） |
| 启动入口 | `windows\启动知识中枢.cmd`（`cmd.exe /d /c`）；`start_cmd_rc=0`、`start-cmd.log` 为空（`start` 正常静默启动） |
| 窗口 | `kbshell_pids=[2324, 4844]`；`shell_window_count=1`；`shell_window={"hwnd":131862,"title":"知识中枢","class":"WindowsForms10.Window.8.app.0.aec740_r18_ad1","pid":2324,"visible":true,"rect":[78,78,1122,866]}` |
| 服务 | `ports_open_with_shell` 8765/8766/8770/8771 全 true；`api_health` status=ok、version=2.0.72；`about_version=2.0.72`、`about_ok=true` |
| 关闭 | 对 `hwnd=131862` 发 WM_CLOSE；`shell_close_to_all_gone_s=10.8`；`ports_open_after_close` 全 false；`kbshell_pids_after_close=[]` |

## 测试侧插曲（非产品缺陷）

| 运行 | 结果 | 原因 / 处置 |
|---|---|---|
| 52158129155 | failure（无作业启动） | 工作流 step 名称含未加引号的英文冒号（`defaults: launcher`），YAML 无效；改为逗号后重推 |
| 52158192960 | cancelled | `安装知识中枢.cmd` 实际已成功（rc=0、682 s、postcheck 七项全 true、指针正确）；但测试驱动对 `启动知识中枢.cmd` 用了 `stdout=PIPE`，该 `.cmd` 里 `start` 拉起的 `pythonw` 继承了管道写端，`subprocess.run` 在父 `.cmd` 已退出后仍等 EOF，卡住约 39 分钟；取消作业，驱动改为「输出写文件 + 超时杀进程树」后重跑（head `6c1d5dab0`） |
| 52164510241 | **success** | 归档运行：安装 538.2 s、启动窗口与服务、WM_CLOSE 后 10.8 s 全停；测试 `elapsed_s=644.3`、`errors=[]` |

## 边界与测试侧说明

- 本轮是 **Windows 11 Enterprise ARM64 客户端桌面 25H2 + Prism x64 模拟**（x64 Python），**不是**
  Windows 10 客户端桌面、**不是** Windows 11 x64 原生客户端桌面，也不是原生 ARM64 / 32 位支持；
  **商业杀毒实时防护、SmartScreen 下载信誉拦截**仍未验收。
- 只走了 python.org 默认安装带的 **`py -3.12` 分支**；`安装知识中枢.cmd` 里 `python` 在 PATH 上的回退分支
  未单独执行；标准非管理员用户下的 `.cmd` 安装入口未测（标准用户的 2.0.72 安装/OCR/四服务/桌面壳/卸载
  在 [`a10-win11-arm-stduser-20261228/`](../a10-win11-arm-stduser-20261228/README.md)、
  [`a10-win11-arm-stduser-gui-20261228/`](../a10-win11-arm-stduser-gui-20261228/README.md)、
  [`a10-win11-arm-stduser-uninstall-20261228/`](../a10-win11-arm-stduser-uninstall-20261228/README.md) 验过，
  但它们直接调用 `setup.py`，不是本轮的 `.cmd` 入口）。
- 本轮的窗口断言只覆盖「`.cmd` 启动入口能拉起真实窗口 + 四服务 + WM_CLOSE 全停」；10 个导航页、
  控制台 0 异常、单实例与 `--keep-running` 等桌面壳能力见既有 GUI 验收证据。
- 驱动在 `finally` 里停服务、尝试删除测试目录（`work_dir_removed=false`，属测试侧清理时序；runner 为
  一次性环境）并清掉测试指针（`pointer_cleanup_done=true`）。
- 测试脚本是临时分支 `.github/ci/` 的 CI 代码，**不改产品源码**；`scripts/` 为最终提交 `6c1d5dab0` 的提取。
- 未改产品代码/版本/配置/服务；未动 NAS/Hnas；主线只提交证据与文档。

## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh --staged` → 阻断 0 项
- 完整门禁（hv `kb-check-a10-win11arm-cmd-entry-final`）→ **1662 + 182 passed**（86 s / 峰值 1.11 GB / rc0；`final-gate.log` 为本目录 hv 日志副本）
