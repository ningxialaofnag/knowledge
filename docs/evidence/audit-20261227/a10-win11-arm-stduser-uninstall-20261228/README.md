# A-10 · Windows 11 ARM64 客户端桌面：标准非管理员用户下的 2.0.72 官方卸载器

时间：2026-12-28 02:33–02:53（北京时间；运行 18:33:57Z–18:53:39Z）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动、不安装产品到生产、不动生产与 NAS**。

结论：在 GitHub 托管的 **Windows 11 Enterprise ARM64 客户端桌面**（25H2，10.0.26200，
`InstallationType=Client`，ProductType=1，Cobalt 100 4 核，交互会话 2，Prism x64 模拟，AVX/AVX2）
上，管理员建临时本地**标准非管理员用户 `kbci`**（只属 `Users`，`is_admin=false`，
`A10_EXPECT_STANDARD_USER=1` 断言通过），在 `kbci` 自己的空知识根 `C:\kbci-a10\work\kb-root`
用官方 ZIP 全新安装 2.0.72，`kbctl.py start` 拉起四服务（全 200、`/api/about`=2.0.72 / ok=true），
`autostart.py --on` 写入该用户的 HKCU Run 登录启动项；向知识根放入标记文件与嵌套文件后，
以 `kbci` 身份经官方入口 `windows\卸载知识中枢.cmd --yes --remove-program` 卸载：
**rc=0（1.0 s），四服务全部停止，该用户 HKCU Run 值被移除，约 38.0 s 后整个程序目录被删除；
知识根（前后 12 项完全一致，含标记文件与嵌套文件）与该用户的知识根指针都保持不变，四端口全关**。
**Windows 11 ARM64 客户端桌面 25H2 上的标准非管理员用户官方卸载补验通过**。
A-10 仍剩 Windows 10 客户端桌面、Windows 11 x64 原生客户端桌面、商业杀毒实时防护与
SmartScreen 下载信誉未验收，**A-10 不关闭**。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52153185979](https://github.com/ningxialaofnag/knowledge/actions/runs/52153185979)（`run_number=1`，job `161268668769`，`conclusion=success`，18:33:57Z–18:53:39Z，测试 `elapsed_s=913.8`、`errors=[]`），临时分支 `a10-win11-arm-stduser-uninstall-2072`（head `32c90c7eb`，运行后已删除） |
| 运行器 | GitHub 托管 `windows-11-arm`：Windows 11 Enterprise **25H2** 10.0.26200，ARM64 客户端桌面，Cobalt 100 4 核，交互会话 2 |
| 账号 | 管理员驱动用 `New-LocalUser` 建临时本地用户 `kbci`，只加入 `Users`（`Members` 检查不含 Administrators），`Start-Process -Credential -LoadUserProfile` 启动；子进程实测 `user=kbci`、`is_admin=false`、`expected_standard_user=true`、`session_id=2` |
| 解释器 / 运行时 | 官方 `python-3.12.10-amd64.exe` 装的 x64 Python 3.12.10（`win-amd64`、64 位，Prism x64 模拟，AVX/AVX2）；管理员把该 Python 复制到 `C:\kbci-a10\python` 供 `kbci` 使用（不是以标准用户运行安装器） |
| 安装 | ZIP 解压到 `C:\kbci-a10\work\app`；`setup.py --root C:\kbci-a10\work\kb-root --yes --no-start` 成功；`postcheck` **ok=true**，`steps` 七项（root/venv/agent_venv/base_deps/ocr/agent_deps/models）全 true，`python_platform=win-amd64`、`python_problem`/`onnxruntime_problem`/`ocr_problem` 均为空（`precheck` 对应七项全 false，为空的 `kbci` 测试区） |
| 隔离 | 标准用户自己的空知识根 `C:\kbci-a10\work\kb-root` 与自己的 `%APPDATA%` 指针 `C:\Users\kbci\AppData\Roaming\知识中枢\知识存储位置.txt`（安装前不存在、安装后存在并指向该根）；未借用管理员或 runner 用户的数据/运行目录 |

## 卸载验收（`runner/result.json`）

| 断言 | 实测 |
|---|---|
| 卸载入口 | 发布包原样 `windows\卸载知识中枢.cmd --yes --remove-program`（`cmd.exe /d /c`），`uninstall_rc=0`、`uninstall_elapsed_s=1.0` |
| 卸载输出 | `uninstall.log`：打印卸载计划（程序目录 `C:\kbci-a10\work\app\知识中枢-2.0.72`、知识根、指针），`[kbctl] 停止 gateway pid=6780 / agent pid=6392 / app pid=5524 / api pid=7384`，`已安排退出后删除程序目录（不会删除知识根）`，`卸载完成。知识根保持不动` |
| 程序目录 | `app_dir_removed=true`、`app_dir_removed_s=38.0`（退出后清理脚本删除整个程序目录，`app_dir_leftovers` 无） |
| 知识根保留 | `root_dir_exists_after=true`；`root_entries_before` 与 `root_entries_after` 完全一致（`.knowledgehub-root.json`、`卸载保留标记.txt`、`原件库`、`外部采集`、`对话记录`、`导出`、`收件箱`、`整理库`、`日志`、`知识库位置.txt`、`系统数据`、`证据保留目录`）；`root_marker_preserved=true`、`root_nested_file_preserved=true` |
| 知识根指针 | `pointer_exists_after=true`、`pointer_still_points_to_root=true` |
| 登录启动项 | 卸载前 `autostart.py --on` rc=0，`kbci` 的 HKCU Run 值 = `"C:\kbci-a10\work\app\知识中枢-2.0.72\runtime\venv\Scripts\pythonw.exe" "…\windows\kbctl.py" start`，`--status` 显示「已开启」；卸载后 `autostart_run_value_after=""` |
| 服务与端口 | 启停前后：`about_version=2.0.72`、`about_ok=true`、`api_health` 200、`start_services_rc=0`；`ports_open_before` 8765/8766/8770/8771 全 true，`ports_open_after` 全 false |

## 测试侧说明与边界

- `kbci` 由管理员驱动创建，并通过 `Start-Process -Credential -LoadUserProfile` 放进运行器的
  交互会话 2（非独立控制台登录）；`A10_EXPECT_STANDARD_USER=1` 已在标准用户子进程中断言
  `is_admin=false`。管理员驱动在作业末尾清理：`REMOVED_USER=True`、`REMOVED_PROFILE=True`、
  `CLEANUP_RC=0`、`REMOVE_DIR_RC=0`。
- 驱动在断言完成后会自行删掉本次测试的知识根与 `kbci` 的 `%APPDATA%` 指针
  （`pointer_cleanup_done=true`）；其最后一步 `rmtree(WORK)` 因服务刚退出时文件仍被占用而
  报告 `work_dir_removed=false`（测试侧清理，不是产品行为）；外层管理员驱动随后
  `Remove-Item C:\kbci-a10 -Recurse -Force` 成功（`REMOVE_DIR_RC=0`），runner 为一次性环境。
- 测试脚本是临时分支 `.github/ci/` 的 CI 代码，**不改产品源码**；驱动/核心取自上一轮管理员卸载
  验收（[`a10-win11-arm-uninstall-20261228/`](../a10-win11-arm-uninstall-20261228/README.md)）与
  标准用户 GUI 驱动（[`a10-win11-arm-stduser-gui-20261228/`](../a10-win11-arm-stduser-gui-20261228/README.md)），
  本目录 `scripts/` 为最终提交 `32c90c7eb` 的提取。
- 本轮是 **Windows 11 Enterprise ARM64 客户端桌面 25H2 + Prism x64 模拟**（x64 Python），
  **不是** Windows 10 客户端桌面、**不是** Windows 11 x64 原生客户端桌面，也不是原生 ARM64 /
  32 位支持；**商业杀毒实时防护、SmartScreen 下载信誉拦截**仍未验收。
- 未改产品代码/版本/配置/服务；未动 NAS/Hnas；主线只提交证据与文档。

## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh --staged` → 阻断 0 项
- 完整门禁（hv `kb-check-a10-win11arm-stduser-uninstall-final`）→ **1662 + 182 passed**（77 s / 峰值 1.11 GB / rc0；`final-gate.log` 为本目录 hv 日志副本）
