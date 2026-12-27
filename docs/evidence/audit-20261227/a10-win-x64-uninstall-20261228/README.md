# A-10 · 真 x86-64 Windows（Windows Server 2022 x64）：2.0.72 官方卸载器（管理员与标准非管理员用户）

时间：2026-12-28 02:57–03:09（北京时间；运行 18:57:51Z–19:09:24Z）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动、不安装产品到生产、不动生产与 NAS**。

结论：在 GitHub 托管的 **`windows-2022`（Windows Server 2022 Datacenter x64，10.0.20348 / 21H2，
原生 AMD64，AVX/AVX2，x64 Python 3.12.10 `win-amd64`）** 上，两个独立作业分别用 2.0.72 正式 ZIP
在各自独立的空知识根全新安装并运行官方卸载器：
**管理员 `runneradmin`（`is_admin=true`）与临时标准非管理员用户 `kbci`（只属 `Users`，`is_admin=false`、
`expected_standard_user=true`）下，`windows\卸载知识中枢.cmd --yes --remove-program` 均 rc=0（0.4 s），
四服务全部停止，HKCU Run 登录启动项被移除，约 8.4 s（管理员）/ 31.4 s（标准用户）后整个程序目录被删除；
知识根（前后 12 项完全一致，含标记文件与嵌套文件）与知识根指针都保持不变，四端口全关**。
**真 x86-64（非模拟）Windows 上的官方卸载补验通过**。A-10 仍剩 Windows 10 客户端桌面、Windows 11 x64
原生客户端桌面、商业杀毒实时防护与 SmartScreen 下载信誉未验收，**A-10 不关闭**。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52156044093](https://github.com/ningxialaofnag/knowledge/actions/runs/52156044093)（`run_number=1`，`conclusion=success`，18:57:51Z–19:09:24Z），临时分支 `a10-win-x64-uninstall-2072`（head `f867a73f0`，运行后已删除） |
| 作业 | `uninstall`（`161277854450`，success，18:57:54Z–19:04:15Z，测试 `elapsed_s=366.2`、`errors=[]`）；`standard-user-uninstall`（`161277854819`，success，18:57:53Z–19:09:24Z，测试 `elapsed_s=618.8`、`errors=[]`，驱动 `elapsed_s=674.8`） |
| 运行器 | GitHub 托管 `windows-2022`：`Windows-2022Server-10.0.20348-SP0`，`machine=AMD64`、`processor_architecture=AMD64`、`OSArchitecture=64-bit`、`ProductType=3`、`InstallationType=Server`；管理员侧 `AMD EPYC 9V45` / 2 核、`runneradmin`、`is_admin=true`、`runner_name=GitHub Actions 1000000529`；标准用户侧 `AMD EPYC 9V74` / 2 核、`user=kbci`、`is_admin=false`、`expected_standard_user=true`、`runner_name=GitHub Actions 1000000530` |
| 解释器 / 运行时 | CPython 3.12.10 x64（`python_platform=win-amd64`、64 位、AVX/AVX2 均 true）；标准用户使用管理员复制到 `C:\kbci-a10\python` 的同一 Python（不是以标准用户运行安装器） |
| 安装 | 管理员 `D:\a\_temp\kb-a10-x64-uninstall-2.0.72\{app,kb-root}`；标准用户 `C:\kbci-a10\work\{app,kb-root}`；`setup.py --root <空知识根> --yes --no-start` 成功；两侧 `postcheck` **ok=true**、`steps` 七项（root/venv/agent_venv/base_deps/ocr/agent_deps/models）全 true，`python_platform=win-amd64`、三个 problem 字段均为空（`precheck` 对应七项全 false，为空的测试区） |
| 隔离 | 管理员用 runner 自己的 `%APPDATA%` 指针；标准用户用 `C:\Users\kbci\AppData\Roaming\知识中枢\知识存储位置.txt`（安装前不存在、安装后存在并指向自己的空根）；两者互不复用数据/运行目录 |

## 卸载验收（`admin/result.json` 与 `standard-user/result.json`）

| 断言 | 管理员 `runneradmin` | 标准用户 `kbci` |
|---|---|---|
| 卸载入口 | 发布包原样 `windows\卸载知识中枢.cmd --yes --remove-program` | 同左（在 `kbci` 身份下执行） |
| `uninstall_rc` / `uninstall_elapsed_s` | 0 / 0.4 | 0 / 0.4 |
| `uninstall.log` | 停止 gateway pid=4384 / agent pid=3872 / app pid=4360 / api pid=5624，「已安排退出后删除程序目录（不会删除知识根）」「卸载完成。知识根保持不动」 | 停止 gateway pid=4712 / agent pid=3892 / app pid=1844 / api pid=4616，同样输出「卸载完成。知识根保持不动」 |
| 程序目录 | `app_dir_removed=true`、`app_dir_removed_s=8.4`（无 leftover） | `app_dir_removed=true`、`app_dir_removed_s=31.4`（无 leftover） |
| 知识根保留 | `root_dir_exists_after=true`；前后 12 项完全一致；`root_marker_preserved=true`、`root_nested_file_preserved=true` | 同左，前后 12 项完全一致；标记与嵌套文件保留 |
| 知识根指针 | `pointer_exists_after=true`、`pointer_still_points_to_root=true` | 同左（安装后存在并指向该根；卸载后仍在） |
| 登录启动项 | `autostart.py --on` rc=0，HKCU Run 值 = `…pythonw.exe … windows\kbctl.py start`、`--status`「已开启」；卸载后 `autostart_run_value_after=""` | 同左（`kbci` 自己的 HKCU Run），卸载后为空 |
| 服务与端口 | `start_services_rc=0`、`about_version=2.0.72`、`about_ok=true`；`ports_open_before` 8765/8766/8770/8771 全 true、`ports_open_after` 全 false | 同左（`api_health` status=ok） |

`root_entries_before/after` 均为：`.knowledgehub-root.json`、`卸载保留标记.txt`、`原件库`、`外部采集`、
`对话记录`、`导出`、`收件箱`、`整理库`、`日志`、`知识库位置.txt`、`系统数据`、`证据保留目录`。

## 清理与测试侧说明

- 标准用户侧清理：`REMOVED_USER=True`、`REMOVED_PROFILE=True`、`CLEANUP_RC=0`、`REMOVE_DIR_RC=0`。
- 两个驱动在断言完成后都会自行删掉本次测试的知识根与 `%APPDATA%` 指针（`pointer_cleanup_done=true`）；
  最后一步 `rmtree(WORK)` 因服务刚退出时文件仍被占用而报告 `work_dir_removed=false`
  （测试侧清理，不是产品行为；runner 为一次性环境，随作业结束销毁）。
- 真 x64 验证复用上一轮真 x64 全新安装/OCR 的核心（[`a10-windows-x64-ci-20261227/`](../a10-windows-x64-ci-20261227/README.md)）
  与 25H2 卸载测试驱动；`scripts/` 为最终提交 `f867a73f0` 的提取。
- 本轮是 **Windows Server 2022 Datacenter x64 原生 AMD64**，**不是** Windows 10 客户端桌面、**不是**
  Windows 11 x64 原生客户端桌面；**商业杀毒实时防护、SmartScreen 下载信誉拦截**仍未验收；A-10 不关闭。
- 未改产品代码/版本/配置/服务；未动 NAS/Hnas；主线只提交证据与文档。

## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh --staged` → 阻断 0 项
- 完整门禁（hv `kb-check-a10-x64-uninstall-final`）→ **1662 + 182 passed**（80 s / 峰值 1.03 GB / rc0；`final-gate.log` 为本目录 hv 日志副本）
