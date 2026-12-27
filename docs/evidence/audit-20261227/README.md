# 2026-12-27 新一轮审计证据

对应审计：`docs/审计-20261227-跨平台与可用性.md`；计划：`docs/PLAN-20261227-审计修复.md`；
台账：`docs/ISSUES.md` S-639–S-647。

## 基线

- 基线 HEAD：`8394a03e4`（2.0.43 / `2cda659169fd`，2026-12-26 23:59 生产 8765）。
- 上一轮全量门禁 1495+180 passed；quick UI 48 项 FAIL:0（见 `docs/evidence/ui-audit-20261226/`）。

## 本轮证据

| 文件 | 内容 |
|---|---|
| `compile-progress-before.json` | 生产 2.0.43 旧 `/api/ingest/progress`：compile compiled=7/backlog=0/total=7/percent=100 |
| `compile-candidates-before.txt` | 同一时刻 `fast_compile.candidates`=222；`night_state.json` 无 backlog 键 |
| `pending-docs-before.json` | 生产旧 `/api/docs?status=pending` 2 篇 |
| `stats-before.json` | 旧 `/api/stats`：docs=239、compiled=7、pending=2 |
| `fcntl-import-before.txt` | 旧代码临时 worktree 屏蔽 fcntl：rag_utils / organizer / bm25_build 全部 ModuleNotFoundError |
| `fcntl-import-after.txt` | 修复后同法：根 3 模块 + kb-next 4 模块全部 OK |
| `after-readonly-probe.txt` | 修复后只读复算：compile 7/229=3.06%、backlog=222；pending 2→0、completed 239；两条 duplicate_of |
| 下方 | 全量门禁与测试结果 |

## 复现与验证命令

```bash
# 旧代码（最后一次提交 8394a03e4）复现
git worktree add --detach /tmp/kb-audit-before-check 8394a03e4
# 在 /tmp/kb-audit-before-check 用 venv/bin/python 运行屏蔽 fcntl 的 import 探针
# 输出见 fcntl-import-before.txt

# 生产只读复算（不写数据）
KB_KNOWLEDGE_ROOT="/Users/kevin/知识中枢资料" ./venv/bin/python - <<'PY'
import ingest_progress as ip, insights
print(ip.snapshot(force=True)["compile"])
print(insights.inventory(force=True)["counts"])
PY

# 新回归
cd kb-next && .venv/bin/python -m pytest \
  tests/product/test_cross_platform_s639_s640.py \
  tests/product/test_compile_progress_s641.py \
  tests/product/test_duplicate_pending_s642.py \
  tests/product/test_ocr_signal_s645.py \
  tests/product/test_task_pid_alive_zombie.py -q
```

## 安全与边界

- 只改本机主线；未动 NAS；未批量编译剩余 222 篇；未改用户数据（只读复算）。
- 本段原记录的 Windows 仅是「代码层 + 模拟验证」；后续 2026-12-27 的 Windows 11
  ARM64 + x64 模拟层验收见 [`windows-vm-test-20261227/`](windows-vm-test-20261227/)、
  [`a10-win-defender-20261227/README.md`](a10-win-defender-20261227/README.md) 与
  [`a10-win-standard-user-20261227/README.md`](a10-win-standard-user-20261227/README.md)，
  该批 ARM64 模拟层验收仍不等于真正 x64/Windows 10/真实 PaddleOCR 验收（真 x64 与真实 OCR 的后续补验见下一条）。
- 标准非管理员用户独立空根首用发现 **S-709**（单块知识库精确关键词被负 BM25 过滤）；
  修复与回归见 [`s709-standard-user-single-chunk-exact/`](s709-standard-user-single-chunk-exact/)，
  2.0.70 发布与双端升级见 [`../release-2.0.70-20261227/README.md`](../release-2.0.70-20261227/README.md)。
- 续验完整流程（上传→自动入库→编译→知识页→Wiki→带工具问答）发现 **S-710**
  （同机多实例 Plugin Runtime 调试端口 5401 冲突，Host 工具不可见）；证据与
  2.0.71 修复见 [`a10-win-standard-user-fullflow-20261227/`](a10-win-standard-user-fullflow-20261227/)
  和 [`../release-2.0.71-20261227/README.md`](../release-2.0.71-20261227/README.md)。
- A-10 原生 ARM64 Python 预检发现 **S-711**（2.0.71 把 64 位 ARM64 Python 误判为
  可用的 win_amd64 解释器，安装器应只接受 `sysconfig.get_platform()=win-amd64`）；
  复现、修复与验证见 [`s711-windows-arm64-python-arch/`](s711-windows-arm64-python-arch/)，
  2.0.72 发布与双端升级见 [`../release-2.0.72-20261227/README.md`](../release-2.0.72-20261227/README.md)。
- **历史注记**：本条上面的 after 结果是审计当时直接调用新代码对生产数据只读复算；当时生产 8765 仍是旧 2.0.43，其后 2.0.69–2.0.72 均已发布并升级，当前版本以 `/api/about` 为准。
- **A-10 真 x64 / 真实 OCR / 标准用户全新安装补验（2026-12-27）**：在 GitHub 托管
  **Windows Server 2022 x64**（`AMD64`、AVX/AVX2、Python 3.12.10 `win-amd64`）用
  2.0.72 正式 Windows ZIP，管理员 `runneradmin` 与临时标准非管理员用户 `kbci`
  （`is_admin=false`）各自从空知识根完成全新安装；七项自检全绿，真实 PaddleOCR
  把文本层 0 字、仅 1 张图片的 PDF 识别为 1 块并经网关精确检索命中，四服务
  `/health` 全 200、版本 2.0.72。标准用户测试后有 `REMOVED_USER=True` /
  `REMOVED_PROFILE=True` / 测试根删除成功。当时尚未验收的 x64 GUI 桌面壳已在下一轮补验（见下一条）；
  Windows 10/11 客户端桌面版、第三方杀毒与原生 ARM64/32 位仍未验收，A-10 不关闭。证据与脚本见
  [`a10-windows-x64-ci-20261227/README.md`](a10-windows-x64-ci-20261227/README.md)。
- **A-10 x64 WebView2 桌面壳补验（2026-12-27 19:24–19:39）**：同一 GitHub 托管
  **Windows Server 2022 x64**（`windows-2022`，console 交互会话、1024×768、WebView2
  131.0.2903.86）用正式 2.0.72 ZIP 全新安装后，真实 `pythonw.exe windows\kbshell.py`
  窗口打开并可见（`EnumWindows` 顶层窗口「知识中枢」、`WindowsForms10…`），10 个导航
  逐项点击无异常、0 条控制台错误；窗口打开时四服务全 200、`/api/about`=2.0.72；第二
  实例退出 0 且仍 1 个窗口；`WM_CLOSE` 后 shell 退出 0、四端口 8 s 内全关、无
  msedgewebview2 残留。最终运行 **52101267296**，`success=true`。运行器 1024×768 屏
  把窗口约束到 1028×749，应用进入设计中的 901–1180 平板布局（76px 图标栏、body 文本
  53 字），不是缺陷（`width-diagnostic/`）；4 次失败全为验收脚本断言/窗口归属/整页
  跳转上下文问题。**仍是 Windows Server 2022 x64 不是 Windows 10/11 客户端桌面版**，
  第三方杀毒、原生 ARM64/32 位未验收，**A-10 不关闭**。证据与脚本见
  [`a10-windows-x64-gui-20261227/README.md`](a10-windows-x64-gui-20261227/README.md)。
- **A-10 第三方引擎 ClamAV 扫描（2026-12-27 19:53–19:57）**：GitHub 托管
  **windows-2022**（Windows Server 2022 x64）经 Chocolatey 装 ClamAV 1.5.5，`freshclam`
  更新签名（main.cvd v63 / 3,287,027 条等，`Known viruses: 3,628,216`）后扫描官方
  2.0.72 Windows ZIP 与解压目录：ZIP 单包 95.6 s、176.46 MiB、感染 **0**；解压目录
  （3990 文件 / 488 目录）55.5 s、3869 个被扫描文件、121.38 MiB、感染 **0**、无 FOUND。
  最终运行 **52104554993**，`success=true`、`errors=[]`。3 次失败（缺 freshclam.conf、
  sample 的 Example 指令、clamscan 缺 --database）均为验收脚本问题。只覆盖这一家第三方
  开源引擎的静默扫描；**商业杀毒/SmartScreen 实时防护与信誉、Windows 10/11 客户端桌面、
  原生 ARM64/32 位仍未验收，A-10 不关闭**。证据见
  [`a10-windows-x64-clamav-20261227/README.md`](a10-windows-x64-clamav-20261227/README.md)。
- **A-10 Windows 11 ARM64 客户端桌面 2.0.72 全新安装与真实 PaddleOCR（2026-12-27）**：在 GitHub
  托管 `windows-11-arm`（Windows 11 Enterprise 25H2 10.0.26200.10251、ARM64 客户端桌面、
  InstallationType=Client、Cobalt 100 4 核、交互会话 2）上用官方 x64 Python 3.12.10
  （`win-amd64`，Prism x64 模拟并暴露 AVX/AVX2）对 2.0.72 正式 Windows ZIP 全新安装：
  `--check` 七项全 true，真实 PaddleOCR 把只有一张图、文本层 0 字的 PDF 识别为 1 块，
  81.8 s 入库并经网关精确检索命中，四服务 200、`/api/about`=2.0.72。最终运行 **52106800474**
  （`run_number=1`，job `161120350411`，success）；先导探针 **52106647679** 确认该镜像零配置的
  arm64 Python 不会被安装器接受（S-711），x64 Python 在 Prism 下 `AVX=True AVX2=True`。
  **仍是 ARM64 主机上的 x64 模拟，不是 Windows 10/11 x64 原生客户端桌面，也不是原生 ARM64 支持**；
  商业杀毒/SmartScreen 与 Windows 10 客户端桌面仍未验收，**A-10 不关闭**。证据见
  [`a10-windows-11-arm-client-20261227/README.md`](a10-windows-11-arm-client-20261227/README.md)。
- **A-10 Windows 11 ARM64 客户端桌面补验：MOTW 安全警告与 32 位 Python 拒装（2026-12-28）**：在 GitHub
  托管 `windows-11-arm`（Windows 11 Enterprise 25H2 10.0.26200、ARM64 客户端桌面、交互会话 2）上对
  2.0.72 正式 ZIP 的两个 `.cmd` 入口写入 `ZoneId=3` 下载标记后经 ShellExecute 打开：均弹
  `Open File - Security Warning`（Publisher: Unknown Publisher / Type: Windows Command Script；
  取消/关闭后 `WinError 1223`，无进程启动、安装未开始）；无标记对照不弹并执行，有标记对照弹窗且取消后不执行。
  官方 32 位 embeddable Python 3.12.10 在 ARM64 上以 32 位运行，`windows\setup.py --check --json`
  返回 rc=1、ok=false、`python_bits=32`、`python_platform=win32`，提示需要 64 位 Python 3.12。运行
  **52135782244**（success，head `d5fe103fa`；第一次 52134148169 因 ShellExecute 在安全警告弹窗上阻塞已取消）。
  **仍是 ARM64 主机上的 x64 模拟，不是 Windows 10 / Windows 11 x64 原生客户端桌面**；商业杀毒实时防护与
  SmartScreen 下载信誉未验收，**A-10 不关闭**。证据见
  [`a10-windows-11-arm-smartscreen-20261228/README.md`](a10-windows-11-arm-smartscreen-20261228/README.md)。

- **A-10 Windows 11 ARM64 客户端桌面上的 2.0.72 WebView2 桌面壳（2026-12-28）**：在 GitHub
  托管 `windows-11-arm`（Windows 11 Enterprise 25H2 10.0.26200、ARM64 客户端桌面、交互会话 2、
  Prism x64 模拟、WebView2 Runtime 159.0.4402.55）上用 2.0.72 正式 ZIP 全新安装后，以与
  `启动知识中枢.cmd` 相同的 `pythonw` 入口启动 `windows\kbshell.py`：真实窗口可见（标题
  「知识中枢」），10 个导航页逐项点击无报错，控制台 0 异常，四服务 200、`/api/about`=2.0.72，
  第二次启动退出 0 且仍只有 1 个窗口，`WM_CLOSE` 后 shell 退出 0、四端口全部释放。运行
  **52139834523**（success，head `76e7ca3e6`，731.0 s，`errors=[]`）；第一次运行 52136966038
  因测试侧 CDP 端口未监听失败（页面已加载，非产品缺陷；证据在 `first-attempt/`）。
  **仍是 ARM64 主机上的 x64 模拟，不是 Windows 10 / Windows 11 x64 原生客户端桌面**；
  商业杀毒实时防护与 SmartScreen 下载信誉未验收，**A-10 不关闭**。证据见
  [`a10-win11-arm-gui-20261228/README.md`](a10-win11-arm-gui-20261228/README.md)。

- **A-10 Windows 11 ARM64 客户端桌面标准非管理员用户 2.0.72 全新安装、真实 PaddleOCR 与四服务（2026-12-28）**：
  在 GitHub 托管 `windows-11-arm`（Windows 11 Enterprise 25H2 10.0.26200、ARM64 客户端桌面、
  Cobalt 200 4 核、Prism x64 模拟、AVX/AVX2）上，管理员侧创建临时本地用户 `kbci`（只属 Users），
  以 `Start-Process -Credential -LoadUserProfile` 启动子流程；ZIP 下载/解压、两个 venv、依赖与模型、
  全部自检、启停四服务、真实 PaddleOCR 与检索都在 `kbci` 身份下执行：`is_admin=false`、
  `expected_standard_user=true`；`--check --json` 七项全 true；纯图像 PDF（0 字 1 图）OCR 识别为
  1 块（97.7 s 入库），检索 `20261227` 命中 1 条 `exact=true`；四服务 200、`/api/about`=2.0.72。
  运行 **52142383429**（`run_number=1`，job `161234110402`，success，head `03980022a`）；清理
  `REMOVED_USER=True`、`REMOVED_PROFILE=True`、`CLEANUP_RC=0`、`REMOVE_DIR_RC=0`。测试把 runner 的
  x64 CPython 3.12.10 复制到用户可写目录使用（不是运行 Python 安装器）；未验标准用户下的 GUI 壳。
  **仍是 ARM64 主机上的 x64 模拟，不是 Windows 10 / Windows 11 x64 原生客户端桌面**；
  商业杀毒实时防护与 SmartScreen 下载信誉未验收，**A-10 不关闭**。证据见
  [`a10-win11-arm-stduser-20261228/README.md`](a10-win11-arm-stduser-20261228/README.md)。

- **A-10 本机 Parallels Windows 11 ARM64 VM（21H2）实地核对（2026-12-28 01:27–01:45）**：开机实查确认该 VM 是旧的
  Windows 11 专业版 10.0.22000（21H2）ARM64 客户端桌面（InstallDate 2022-04-01、kevin 个人环境），
  全盘未见知识中枢安装/ZIP/Python；在 `C:\kb-test\python` 装好官方 x64 Python 3.12.10 后实测 **AVX=False、AVX2=False**。
  Gitee 正式 2.0.72 ZIP（54,223,182 B、SHA-256 `a26118…9f2`）解压后：`setup.py --check --json` rc=1、ok=false；
  安装尝试 rc=1，安装器明确报「当前 Windows 环境的处理器（ARM64）不提供 AVX…扫描件 OCR 不可用」，
  未建 venv/知识根、未起服务。**本次不是通过验收**（21H2 无 AVX，按设计拒绝）；完整通过证据仍靠 GitHub 托管
  **25H2**（Prism AVX）四轮。A-10 不关闭。证据见
  [`a10-win11-local-vm-21h2-20261228/README.md`](a10-win11-local-vm-21h2-20261228/README.md)。

- **A-10 Windows 11 ARM64 客户端桌面标准非管理员用户 WebView2 桌面壳（2026-12-28）**：在 GitHub
  托管 `windows-11-arm`（Windows 11 Enterprise 25H2 10.0.26200、ARM64 客户端桌面、交互会话 2、
  Prism x64 模拟）上，管理员侧建临时本地用户 `kbci`（只属 Users）；以 `kbci` 身份全新安装
  2.0.72 正式 ZIP（postcheck 七项全 true）并启动 `windows\kbshell.py`：`user=kbci`、
  `is_admin=false`、`expected_standard_user=true`；CDP target 49.3 s 出现、原生窗口可见
  （title=知识中枢）、10 个导航页逐项点击无报错、控制台 0 异常、四服务全 200、`/api/about`=2.0.72、
  二次启动退出 0 且仍 1 个窗口、`WM_CLOSE` 后 1.9 s 退出 0、四端口 8.0 s 内释放、清理
  `REMOVED_USER=True`/`REMOVED_PROFILE=True`/rc=0。运行 **52147896714**（success，head
  `667055594`，测试 elapsed 790.4 s，errors=[]）。**仍是 ARM64 客户端 + Prism x64 模拟，
  不是 Windows 10、不是 Windows 11 x64 原生客户端桌面**；商业杀毒实时防护与 SmartScreen 信誉
  仍未验收，A-10 不关闭。证据见
  [`a10-win11-arm-stduser-gui-20261228/README.md`](a10-win11-arm-stduser-gui-20261228/README.md)。

- **A-10 Windows 11 ARM64 客户端桌面 25H2 官方卸载补验（2026-12-28）**：在 GitHub 托管
  `windows-11-arm`（Windows 11 Enterprise 25H2 10.0.26200、ARM64 客户端桌面、交互会话 2、
  `runneradmin` 管理员、Prism x64 模拟、AVX/AVX2）上用 2.0.72 正式 ZIP 空知识根全新安装
  （postcheck ok=true、七项全 true），启四服务（全 200、`/api/about`=2.0.72）、开登录启动
  （HKCU Run 项写入），向知识根写入标记文件与嵌套文件后运行官方
  `windows\卸载知识中枢.cmd --yes --remove-program`：rc=0（1.0 s），四服务全停、HKCU Run
  值移除、约 11 s 后程序目录删除，知识根（前后 12 项一致）与根指针保留、四端口全关。运行
  **52150844217**（success，head `07b94bfc7`，测试 elapsed 764.9 s，errors=[]）。仍是 ARM64
  客户端 + Prism x64 模拟，本轮为管理员 `runneradmin`，不是 Windows 10、不是 Windows 11
  x64 原生客户端桌面；商业杀毒实时防护与 SmartScreen 信誉仍未验收，A-10 不关闭。证据见
  [`a10-win11-arm-uninstall-20261228/README.md`](a10-win11-arm-uninstall-20261228/README.md)。

- **A-10 Windows 11 ARM64 客户端桌面标准非管理员用户官方卸载（2026-12-28）**：在 GitHub 托管
  `windows-11-arm`（Windows 11 Enterprise 25H2 10.0.26200、ARM64 客户端桌面、交互会话 2、Prism x64 模拟、
  AVX/AVX2）上，管理员建临时本地标准用户 `kbci`（只属 Users，`is_admin=false`）并以受限启动器进入会话 2，
  `kbci` 用自己的空知识根 `C:\kbci-a10\work\kb-root` 以 2.0.72 正式 ZIP 全新安装（postcheck ok=true、
  七项全 true），`kbctl start` 四服务全 200 / `/api/about`=2.0.72、`autostart.py --on` 写该用户 HKCU Run；
  放入标记与嵌套文件后以 `kbci` 运行官方 `windows\\卸载知识中枢.cmd --yes --remove-program`：rc=0（1.0 s），
  四服务全停、HKCU Run 值移除、约 38.0 s 后程序目录删除，知识根（前后 12 项一致，含标记与嵌套文件）与根指针
  保留、四端口全关；清理 `REMOVED_USER=True`/`REMOVED_PROFILE=True`/`REMOVE_DIR_RC=0`。运行 **52153185979**
  （success，head `32c90c7eb`，测试 elapsed 913.8 s，errors=[]）。仍是 ARM64 客户端 + Prism x64 模拟，
  不是 Windows 10、不是 Windows 11 x64 原生客户端桌面；商业杀毒实时防护与 SmartScreen 下载信誉仍未验收，
  **A-10 不关闭**。证据见
  [`a10-win11-arm-stduser-uninstall-20261228/README.md`](a10-win11-arm-stduser-uninstall-20261228/README.md)。

- **A-10 真 x86-64 Windows Server 2022 x64 官方卸载（2026-12-28）**：在 GitHub 托管
  `windows-2022`（Windows Server 2022 Datacenter x64 10.0.20348/21H2、原生 AMD64、AVX/AVX2、
  Python 3.12.10 win-amd64）上两个独立作业：管理员 `runneradmin`（`is_admin=true`）与临时标准
  非管理员用户 `kbci`（只属 Users，`is_admin=false`、`expected_standard_user=true`）各自在自己的
  空知识根用 2.0.72 正式 ZIP 全新安装（postcheck ok=true、七项全 true），`kbctl start` 四服务全 200 /
  `/api/about`=2.0.72、`autostart.py --on` 写各自 HKCU Run；放入标记与嵌套文件后运行官方
  `windows\\卸载知识中枢.cmd --yes --remove-program`：均 rc=0（0.4 s），四服务全停、HKCU Run 值移除、
  约 8.4 s（管理员）/ 31.4 s（标准用户）后程序目录删除，知识根（前后 12 项一致，含标记与嵌套文件）
  与根指针保留、四端口全关；标准用户清理 `REMOVED_USER=True`/`REMOVED_PROFILE=True`/`REMOVE_DIR_RC=0`。
  运行 **52156044093**（success，head `f867a73f0`；管理员 366.2 s、标准用户 618.8 s，errors=[]）。
  **真 AMD64 原生**，不是 Windows 10/11 客户端桌面；商业杀毒实时防护与 SmartScreen 下载信誉仍未验收，
  **A-10 不关闭**。证据见
  [`a10-win-x64-uninstall-20261228/README.md`](a10-win-x64-uninstall-20261228/README.md)。

- **A-10 Windows 11 ARM64 客户端桌面 25H2 官方 `.cmd` 安装/启动入口端到端（2026-12-28）**：在 GitHub 托管
  `windows-11-arm`（Windows 11 Enterprise 25H2 10.0.26200、ARM64 客户端桌面、交互会话 2、`runneradmin`、
  `is_admin=true`、Prism x64 模拟、AVX/AVX2）上，官方 x64 Python 3.12.10 按 python.org 默认安装（含 `py`
  启动器，不加 PATH），实测 `py -3.12` → 3.12.10 `win-amd64`；用用户入口
  `windows\\安装知识中枢.cmd --root <空知识根> --yes --no-start` 完成全新安装：rc=0（538.2 s），输出
  「安装完成。下次启动可双击：windows\\启动知识中枢.cmd」，postcheck ok=true、七项全 true；
  再运行 `windows\\启动知识中枢.cmd`：rc=0，`start "" pythonw windows\\kbshell.py` 拉起 kbshell
  （pid 2324/4844），出现 1 个可见原生窗口（标题 `知识中枢`、可见、`WindowsForms10…`、rect `[78,78,1122,866]`），
  四服务全 200、`/api/about`=2.0.72；对窗口发 WM_CLOSE 后 10.8 s 内核与四服务全退出、四端口全关。
  运行 **52164510241**（success，head `6c1d5dab0`，测试 elapsed 644.3 s，errors=[]；前两次运行 52158129155/52158192960
  为测试侧工作流 YAML 与管道继承问题，已修正并记录）。只走 `py -3.12` 分支；标准非管理员用户的 `.cmd`
  安装入口未验；仍是 ARM64 客户端 + Prism x64 模拟，不是 Windows 10、不是 Windows 11 x64 原生客户端桌面；
  商业杀毒实时防护与 SmartScreen 下载信誉仍未验收，**A-10 不关闭**。证据见
  [`a10-win11-arm-cmd-entry-20261228/README.md`](a10-win11-arm-cmd-entry-20261228/README.md)。

- [Windows 11 ARM64 客户端桌面 25H2 官方 `.cmd` 入口补验（PATH `python` 回退分支 + 标准非管理员用户）](a10-win11-arm-cmd-entry2-20261228/README.md)：运行 **52166687067**（success，head `fc072c1c4`）；管理员 `runneradmin` 与临时标准非管理员用户 `kbci`（`is_admin=false`）各在空知识根经官方 `安装知识中枢.cmd` 全新安装（rc=0，626.4 s / 765.9 s；postcheck 七项全 true），`启动知识中枢.cmd` 拉起真实 1 个窗口与四服务（about=2.0.72），WM_CLOSE 后 10.5 s / 10.2 s 全停；两作业 PATH `python` 回退分支均 `py -3.12` 探针 rc=1 → `python` → 3.12.10 win-amd64（`py.exe` 失败为测试垫片模拟，非镜像真实缺失）。仍是 ARM64 客户端 + Prism x64 模拟；商业杀毒与 SmartScreen 未验收，A-10 不关闭。
