# S-688 / S-689：Windows 11 ARM64 官方升级、桌面壳与空库 GUI 实测

日期：2026-12-27 08:26–08:54（Asia/Shanghai）。VM：Parallels `Windows 11`，
Windows 11 10.0.22000；`Win32_OperatingSystem.OSArchitecture=ARM 64 位`，CPU
Apple Silicon ARMv8；该模拟层不提供 AVX（S-685/S-686 已记录）。用户
`kevinfang4787\kevin`，当前交互会话；不是真正 x86-64 Windows。

## 1. 干净基线与 2.0.60 首装

开机后 `C:\kb60`、`C:\kb-root60`、`%APPDATA%\知识中枢` 均不存在（先前的
2.0.61 overlay 测试目录已经清理），属于干净状态。2.0.60 基线包由发布提交
`281427d7c` 的 `windows/build_zip.py --ref` 临时重建，zip 大小 94,173,807 B、
SHA-256 `f7155ed8555f4b944417e6017aa2db68be024766b664c87512d217f1662c8dbe`，
与 2.0.60 发布记录一致；没有从网络找旧发行版。

- 解压到 `C:\kb60\知识中枢-2.0.60`；`py -3.12 windows\setup.py --yes
  --root C:\kb-root60 --no-start --no-autostart` 退出 0（`s688-install-2060.log`，
  耗时 583s / 0.03GB hv 账单）；日志末 `KB_ENCODER_OK 2 512`、
  `KB_AGENT_IMPORT_OK`、`安装完成`。
- 启动 2.0.60 桌面壳后四服务健康（api 8767 / app 8770 / agent 8771 /
  gateway 8766），`/api/about`=2.0.60；`main` 窗口标题「知识中枢」。
  截图 `s688-2060-before-update.png` 仍可见 S-687 的四个 python.exe 黑窗
  （2.0.60 尚未含 S-687），属该基线的已知现象。
- 2.0.60 的 `setup.py --check` 退出 0，但检查项没有「扫描件 OCR」（旧
  `find_spec` 逻辑；对应 S-686 旧缺陷），Windows 当前用户首次安装本身正常。

## 2. 2.0.60 → 2.0.61 官方升级

使用运行中 2.0.60 的正式更新接口（`POST /api/update/apply`，`X-Requested-With:
kb-update`，`{"confirm":true}`）；`check` 已由运行实例自动得出
`latest_tag=v2.0.61`、`can_apply=true`。状态依次经过 fetching → checking →
updating → restarting（期间连接短暂断开，正常）→ **done**，`s688-official-update.log`
（hv `20261227-082842_kb-win2060-to-2061-update.log`，204s）。

- 升级后 `/api/about` = **2.0.61 / `ba008a6744ce0cd5c62a79939b9d5be1fab88af6`**。
- `setup.py --check` 退出 1，且只报「扫描件 OCR ✗」+ 无 AVX 原因；
  Python / 知识根 / 两个 venv / 旧站依赖 / 新智能体依赖 / 向量模型均 ✓
  （`s688-post-update-check.txt`）。
- `windows/kbctl.py status` 退出 0；四服务正常。**所有 python.exe 的
  `MainWindowHandle=0`**，桌面只有一个主窗口（S-687 在真实升级后生效）。
- 关闭窗口后 `kbctl status` 退出 1、8766/8767/8770/8771 全部不再监听；
  再次双击 `windows\启动知识中枢.cmd` 后四服务恢复、窗口出现
  （`s688-close-after-update.txt`、`s688-after-update-window.png`）。
- 该轮同时证明：升级后的 app 由 2.0.60 的 `self_update` 拉起 `windows/kbctl.py
  restart`，不需要手工覆盖文件；之后为了验证尚未发布的新修，才临时把 2.0.62
  候选的三个文件覆盖到已升级目录（见 §4）。

## 3. 2.0.61 真实桌面壳 GUI（修复前）

用 `pythonw windows/kbshell.py` 启动 2.0.61（测试时通过 WebView2 环境变量
`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222` 接入 CDP，
仅为测试夹具，不改产品代码/配置）。在同一个 WebView2 窗口里调用界面自己的
`go(...)` 切换真实页面并读取 DOM / 截图（`s688-s689-gui-report-after.json`、
`gui2-01…08` 在临时目录，关键三张存入本目录）：

- 访问 **知识概览 / 语义检索 / 文档管理 / Wiki知识 / 评估优化 / 系统设置**：
  页面均切换成功、无加载失败；设置页 17 个分节；Wiki 初始 7 个库 0 页。
- **文档管理**是旧壳 `templates/main.html` 内的 `docsFrame`
  （`/agent-settings?embed=1&page=docs`，新模板主页面没有 `docsFrame`——第一版
  检测脚本误判过，以 DOM 实测指出的新文档页为准）。嵌入页有四个标签
  文章管理/目录管理/WPS文档/上传文章，初始 0 篇。
- **真实上传**：通过文档页的 `#fsFileInput` 选入
  `C:\kb-win-test\Windows验收-测试资料.txt`（384 B，UTF-8 中文文件名/正文），
  前端 XHR 走自己的 `/api/fs/upload`（带 `X-KB-Shell: 1`）；界面显示
  「上传完成 / 1 / 1 个文件 / 384 B / 1 个已上传，等待后台入库」，
  `s688-gui-docs-upload.png`。随后 `/api/fs/all?limit=200`（同样带
  `X-KB-Shell: 1`）返回这篇文章，`status=pending / progress=0 / 等待入库`。
  此时 VM 未配置模型且 08:48 在夜间编译窗口之外，`.compile_kick` 已写入
  `C:\kb-root60\系统数据` 等待 18:00 后由既有维护 worker 处理；因此没有实际
  生成知识页，语义检索「蓝鲸计划」返回 0 条（页面正常显示「没有找到相关内容」）。
  **这不是 Windows 上传失败；本 VM 未配置模型，不出具搜索/编译通过结论。**
- **S-688 复现**：空库 `GET /api/nebula/meta` 返回 `total_nodes=0,total_edges=0`，
  但关系图谱（`go('nebula')` 默认 L1）左侧摘要显示
  「图中 0 个节点 / 0 条关系；全库 31,612 个节点 / 163,122 条关系」；
  见 `s688-gui-before-fix.log` 中的 nebula 步骤输出，以及 S-688 台账。
- **S-689 复现**：`/env` 异步体检结束后显示「体检发现异常 / 依赖库 缺 1 个 /
  缺：paddle」；`env_web._native_check` 把无 AVX 导致的 import 失败混入依赖缺失，
  见同一日志 env 步骤。

## 4. 修复文件的实机覆盖验证（2.0.62 候选）

关闭壳与四服务后，将本机工作树中 S-688/S-689 的四个程序文件覆盖到已升级的
2.0.61 目录（`env_web.py`、`templates/env.html`、两份 `universe.js`），
再启动同一 WebView2 壳并清缓存重跑同一 GUI 流程（88s，`s688-s689-gui-after-fix.log`、
`s688-s689-gui-report-after.json`）：

- 全流程 **0 个 console/pageerror**，页面/设置/文档 iframe/上传均通过。
- 图谱 L1 摘要：`全库 0 个节点 / 0 条关系`（`s688-nebula-after.png`），与
  `/api/nebula/meta` 的 0/0 一致。
- `/env`：`依赖库 26 / 26 就绪`，新增卡片「扫描件 OCR / 不可用 + 当前 Windows
  环境（ARM64）不提供 AVX，PaddlePaddle/PaddleOCR 无法加载…」
  （`s689-env-after.png`）。
- 新回归：`test_nebula_empty_totals_s688.py` 1 条（旧码 1 failed → 修后 passed）、
  `test_windows_env_ocr_s689.py` 3 条、既有 S-666 3 条；完整门禁
  `kb-next/scripts/check.sh`（hv `kb-check-2062`）**1624 passed + 180 passed**
  （64.01s + 1.95s；hv 70s / 0.73GB / 99% 单核；`full-check-2062-raw.log`）。

## 仍不做 / 不验收

真正 x86-64 Windows、Windows 10、原生 ARM64/32 位、普通用户完整安装/卸载向导、
真实 x64 上的 PaddleOCR 与真实 OCR 模型下载、完整日常 GUI（含配模型、编译、
知识页、语义检索、聊天）仍未验收；**A-10 不关闭**。本目录的 Windows 11 ARM64
+x64 模拟层结果只覆盖 2.0.60 首装、2.0.60→2.0.61 官方升级、2.0.61 桌面壳、
S-688/S-689 候选覆盖和空库上传；NAS/Hnas 未动。

## 5. 最终 2.0.62 正式官方升级（S-690 重建后）

S-690 私有目录排除并重建三包、发布两站后，同一 VM 上运行中的 2.0.61 通过正式
`/api/update/check` → `/api/update/apply` 再次官方升级：下载 → 预检 → 替换 →
pycheck → 重启 → **done**，耗时 118s（`s690-final-update-2061-2062.log`）。

- `/api/about` = **2.0.62 / `c63866104e1be5738b810c97140db857976a17a7`**；
  `/api/nebula/meta` = total_nodes 0 / total_edges 0。
- 安装目录的 `config.py`、`env_web.py`、`templates/env.html`、kb-next 与旧站
  `universe.js` 的 SHA-256 与 2.0.62 主线逐字节一致（`s690-final-post-update-check.txt`）。
- `windows/kbctl.py status` 退出 0（api 8767 / app 8770 / agent 8771 / gateway 8766）；
  所有 python.exe `MainWindowHandle=0`，只有一个 pythonw 主窗口「知识中枢」。
- 本 VM 的 2.0.62 zip 下载自公网发行版 `c63866104`（不是候选 overlay）；最终源文件
  哈希与 §4 已验证的 S-688/S-689 候选完全一致，故沿用 §4 的截图与 GUI 读回。
