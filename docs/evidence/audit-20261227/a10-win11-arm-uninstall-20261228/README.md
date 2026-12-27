# A-10 · Windows 11 ARM64 客户端桌面：2.0.72 官方卸载器（程序目录删除、知识根保留）

时间：2026-12-28 02:15–02:29（北京时间；运行 18:15:05Z–18:29:24Z）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动、不安装产品到生产、不动生产与 NAS**。

结论：在 GitHub 托管的 **Windows 11 Enterprise ARM64 客户端桌面**（25H2，10.0.26200，
`InstallationType=Client`，ProductType=1，Cobalt 100 4 核，交互会话 2，用户 `runneradmin`、
`is_admin=true`，Prism x64 模拟并暴露 AVX/AVX2）上用官方 ZIP 全新安装 2.0.72，
`kbctl.py start` 拉起四服务（全 200、`/api/about`=2.0.72 / ok=true），
`autostart.py --on` 写入 HKCU Run 登录启动项；在知识根放入标记文件和嵌套文件后，
经官方入口 `windows\卸载知识中枢.cmd --yes --remove-program` 卸载：
**rc=0（1.0 s），四服务全部停止，HKCU Run 值被移除，约 11.0 s 后整个程序目录被删除；
知识根（前后 12 项完全一致，含标记文件与嵌套文件）与知识根指针都保持不变，四端口全关**。
**Windows 11 ARM64 客户端桌面 25H2 上的官方卸载补验通过**。A-10 仍剩 Windows 10 客户端桌面、
Windows 11 x64 原生客户端桌面、商业杀毒实时防护与 SmartScreen 下载信誉未验收，**A-10 不关闭**。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52150844217](https://github.com/ningxialaofnag/knowledge/actions/runs/52150844217)（`run_number=1`，job `161261161909`，`conclusion=success`，18:15:05Z–18:29:24Z，测试 `elapsed_s=764.9`、`errors=[]`），临时分支 `a10-win11-arm-uninstall-2072`（head `07b94bfc7`，运行后已删除） |
| 运行器 | GitHub 托管 `windows-11-arm`：Windows 11 Enterprise **25H2** 10.0.26200，ARM64 客户端桌面，Cobalt 100 4 核，交互会话 2（`runneradmin`、`is_admin=true`） |
| 解释器 / 运行时 | 官方 `python-3.12.10-amd64.exe` 装的 x64 Python 3.12.10（`win-amd64`、64 位，Prism x64 模拟，AVX/AVX2）；安装器建的两个 venv 都在程序目录 `runtime\` 下 |
| 安装 | ZIP 解压到 `D:\a\_temp\kb-a10-win11arm-uninstall-2.0.72\app`（`precheck`/`install`/`postcheck` 日志）；`setup.py --root <空知识根> --yes --no-start` 成功；`postcheck` **ok=true**，`steps` 七项（root/venv/agent_venv/base_deps/ocr/agent_deps/models）全 true，`python_platform=win-amd64`、`python_problem`/`onnxruntime_problem`/`ocr_problem` 均为空 |
| 知识根 | 独立空目录 `D:\a\_temp\kb-a10-win11arm-uninstall-2.0.72\kb-root`，指针 `C:\Users\runneradmin\AppData\Roaming\知识中枢\知识存储位置.txt`（安装后存在并指向该根）；未借用已有用户数据 |

## 卸载验收（`runner/result.json`）

| 断言 | 实测 |
|---|---|
| 卸载入口 | 发布包原样 `windows\卸载知识中枢.cmd --yes --remove-program`（`cmd.exe /d /c`），`uninstall_rc=0`、`uninstall_elapsed_s=1.0` |
| 卸载输出 | `uninstall.log`：打印卸载计划（程序目录、知识根、指针、`会停止服务、移除登录启动项…`），`[kbctl] 停止 gateway pid=5928 / agent pid=6132 / app pid=5140 / api pid=11096`，`已安排退出后删除程序目录（不会删除知识根）`，`卸载完成。知识根保持不动` |
| 程序目录 | `app_dir_removed=true`、`app_dir_removed_s=11.0`（退出后清理脚本删除整个程序目录，`app_dir_leftovers` 无） |
| 知识根保留 | `root_dir_exists_after=true`；`root_entries_before` 与 `root_entries_after` 完全一致（`.knowledgehub-root.json`、`卸载保留标记.txt`、`原件库`、`外部采集`、`对话记录`、`导出`、`收件箱`、`整理库`、`日志`、`知识库位置.txt`、`系统数据`、`证据保留目录`）；`root_marker_preserved=true`、`root_nested_file_preserved=true` |
| 知识根指针 | `pointer_exists_after=true`、`pointer_still_points_to_root=true` |
| 登录启动项 | 卸载前 `autostart.py --on` rc=0，HKCU Run 值 = `…pythonw.exe … windows\kbctl.py start`，`--status` 显示「已开启」；卸载后 `autostart_run_value_after=""` |
| 服务与端口 | 启停前后：`about_version=2.0.72`、`about_ok=true`、`api_health` 200、`start_services_rc=0`；`ports_open_before` 8765/8766/8770/8771 全 true，`ports_open_after` 全 false |

## 测试侧说明与边界

- 本轮由运行器当前用户 `runneradmin`（管理员、交互会话 2）执行；**未复验标准非管理员用户的卸载**
  （标准用户安装/OCR/四服务与 WebView2 桌面壳已在
  [`a10-win11-arm-stduser-20261228/`](../a10-win11-arm-stduser-20261228/README.md) 与
  [`a10-win11-arm-stduser-gui-20261228/`](../a10-win11-arm-stduser-gui-20261228/README.md) 验过）。
- 驱动在断言完成后会自行删掉本次测试的知识根与 `%APPDATA%` 指针（`pointer_cleanup_done=true`）；
  其最后一步 `rmtree(WORK)` 因服务刚退出时文件仍被占用而报告 `work_dir_removed=false`
  （测试侧清理，不是产品行为；runner 为一次性环境，随作业结束销毁，不影响上面的卸载断言）。
- 测试脚本是临时分支 `.github/ci/` 的 CI 代码，**不改产品源码**；证据 `scripts/` 为最终提交
  `07b94bfc7` 的提取。
- 本轮是 **Windows 11 Enterprise ARM64 客户端桌面 25H2 + Prism x64 模拟**（x64 Python），
  **不是** Windows 10 客户端桌面、**不是** Windows 11 x64 原生客户端桌面，也不是原生 ARM64 /
  32 位支持；**商业杀毒实时防护、SmartScreen 下载信誉拦截**仍未验收。
- 未改产品代码/版本/配置/服务；未动 NAS/Hnas；主线只提交证据与文档。

## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh --staged` → 阻断 0 项
- 完整门禁（hv `kb-check-a10-win11arm-uninstall-final`）→ **1662 + 182 passed**（74 s / 峰值 0.89 GB / rc0；`final-gate.log` 为本目录 hv 日志副本）
