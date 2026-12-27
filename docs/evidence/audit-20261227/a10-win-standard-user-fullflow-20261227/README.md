# Windows 标准非管理员用户全流程验收与 S-710（2.0.71）

时间：2026-12-27 16:00–16:27（Asia/Shanghai）。环境仍是 Windows 11 专业版
10.0.22000 **ARM64 + x64 模拟层**（无 AVX，Python 3.12.10 AMD64），安装目录
`C:\kb60\知识中枢-2.0.60`，主用户 `KEVINFANG4787\kevin`（会话 1）的四服务在跑。
这不是真正的 x86-64 / Windows 10 / 真实 PaddleOCR 验收。

本轮把「标准非管理员用户」从 2.0.69/S-709 的上传+检索，继续推进到独立知识根上的
**上传 → 自动入库 → 编译 → 知识页 → Wiki → 智能写作带工具问答** 全链路，发现并
修复 **S-710（高）**：同机第二个实例的 Plugin Runtime 仍使用固定 5401，运行时子
进程退出，Host 工具全部不可用，智能写作把模型输出的工具调用标记原样显示。

**已随 2.0.71 发布**：`fae5f094d`；GitHub release **499336163**、Gitee
**1524173**。发布、三平台包、双端升级与清理见
[`../../release-2.0.71-20261227/README.md`](../../release-2.0.71-20261227/README.md)。

## 一、账号、会话与隔离知识根

- 临时本地用户 `kbqa` 只加入 `Users`（`GROUPS=Users`），`ELEVATED=False`。
  `prlctl exec --user kbqa` 只在会话 0、`USER_INTERACTIVE=False`；实际桌面验收
  通过会话 1 的受限启动器，以 `Start-Process -Credential ... -LoadUserProfile`
  启动，得到 `SESSION=1`、`USER_INTERACTIVE=True`、`USERPROFILE=C:\Users\kbqa`
  （`01-create-user.txt`、`02-standard-session.txt`）。
- 知识根 `C:\Users\kbqa\kb-root-fullflow` 是该账号自己的空目录，指针写在
  `C:\Users\kbqa\AppData\Roaming\知识中枢\知识存储位置.txt`（`03-root-prepare.txt`）；
  没有复用 `C:\kb-root60` 的文档、向量、图谱或对话。
- 为了让同一台 Windows 上的本地测试模型可用，把本机测试根的
  `系统数据\config` 三个文件（`models.json`、`.models_secret`、`system.json`）
  复制到该隔离根；这是测试配置，只在本机、验收后全部删除。
- 新建的知识根产品库没有服务商/模型（`13-agent-model-before.txt`）；通过本机产品
  模型 API 写入 `DeepSeek / deepseek-chat-completions / https://api.deepseek.com`
  与 `deepseek-flash`、`deepseek-v4-pro`，将 `deepseek-flash` 设为默认并补上
  `context_length=1048576`，与主用户产品库一致（`14`、`15`）。密钥在进程内从
  本机旧配置读取，未打印、未写入证据。**本次不是标准用户全新安装**；安装器在
  无 AVX 的模拟层按设计拒绝真实 OCR 预检。
- 主用户窗口仍开着，`kbqa` 的 `kbshell.py` 自动避开 kevin 占用的端口，选到
  **http=8768 / legacy=8772 / api=8769 / agent=8773**，WebView2 CDP 9223；
  四个服务进程 owner 都是 `kbqa`（`04-launch-shell.txt`、`05-ports-health.txt`）。

## 二、连续业务链路（2.0.70 既有修复仍有效）

1. **空根基线与上传**：`/api/about`=2.0.70 / `dec077375f4af…`，docs=0 / chunks=0 /
   nodes=0 / kpages=0，10 个导航项存在，页面错误 `[]`（`06-baseline.txt`）。
   经真实 WebView2 的文档管理 iframe 上传自建 `kbqa-fullflow-2070.txt`（1,438 B，
   演练标识 `WIN2070-USR-FLOW`，唯一口令「松风八号」，另有 22:30、二号楼三层
   值班室、分机 603 等事实）。T+16s `pending`，T+46s `completed`、`ingested=true`、
   1 篇（`07-upload.txt`、`02-after-upload.png`）。
2. **检索**：`/api/search` 对「松风八号」命中 1 条、`exact=true`、`kw_score=-0.55`；
   「WIN2070-USR-FLOW」也 exact；长句「夜间值守交接时间和地点」命中同一块；
   主用户专属词「蓝鲸七号」0 条、没有 `win2068-night-drill.docx`（`09-search-ui-after-s710.json`）。
   最终网页搜索 `ERRORS=[]`，截图 `07-search-after-s710.png`。
3. **编译**：在设置页真实点击「编译文档 30」，T+28s 该篇 `compiled=true`；
   `/api/stats` 为 1 篇、1 块、**19 节点 / 30 边**、`compiled=1`（`10-compile.txt`、
   `03-after-compile.png`）。
4. **知识页**：设置页真实点击「生成知识页 50」，生成
   `kbqa-fullflow-2070-f113c72e`，质量 **100/100**，6 条要点和原文证据齐全，
   包含松风八号、22:30、二号楼三层值班室、603（`11-kpages.txt`、`04-after-kpages.png`）。
5. **Wiki**：进入私有文档库后，左栏/正文出现《标准用户全流程演练》，`Q100`、
   6 条原文证据、来源 `kbqa-fullflow-2070.txt`，页面错误 `[]`（`12-wiki.txt`、`05-wiki.png`）。

### 测试脚本自身的一处时序

`07-upload.txt` 的 `ERRORS` 有一条 `Uncaught`：脚本在 iframe 的 `readyState` 还是
`loading` 时就点了 `docsTabUpload`，当时 `docsTab` 还没定义。`08-docs-ready.txt`
在同一上传后重新进入文档页，等待 `readyState=complete` 且 `typeof docsTab=='function'`
再点，返回 `OK:docsTabUpload`、`ERRORS_N=0`。这是验收脚本等待条件不够，不是产品缺陷，
原始错误保留不删。

## 三、S-710：第二个实例的 Plugin Runtime 固定 5401

### 现象与根因

在补上模型后，标准用户智能写作仍出现：

`No available model for local-agent: …`

模型加入后，再问同一问题，页面返回的是原始文本：

`智能写作 <｜｜DSML｜｜ calls> <｜｜DSML｜｜ invoke name="kb_search">…`

而主用户同版本智能写作是正常回答。检查 `18-plugin-port-before.txt`：

- **5401** 由 `kevin` 的 Plugin Runtime `python.exe` pid 1456 监听
  （命令为 `… langbot_plugin.cli.__init__ rt -s --ws-debug-port 5401`）；
- kbqa 的智能体日志反复出现 `标准输出流意外关闭`、`Plugin runtime is reconnecting`；
- `17-tools-log-compare.txt` 显示 kbqa 当时 `count_tokens … tools=0` 且
  `Failed to resolve visible Host tools: Plugin runtime is reconnecting; not ready after 30 seconds`；
  主用户早先的日志为 `tools=33`。

根因：Windows 服务层已经为第二个实例选了不同 876x 端口，但
`kb-next/src/langbot/pkg/plugin/connector.py::_managed_runtime_debug_port()` 仍按
`plugin.display_plugin_debug_url` 的默认值启动 `--ws-debug-port 5401`，没有检查
同机另一实例已占着 `0.0.0.0:5401`。Runtime 子进程绑定失败退出，Host 工具
（`kb_search` 等）不可见；模型只能把工具调用写成正文，界面原样展示。

Windows 上还有一个细节：当 `0.0.0.0:5401` 已被监听时，`bind(('127.0.0.1', 5401))`
仍可能成功，所以端口可用性必须按 Runtime 实际绑定的 `0.0.0.0` 探测。

### 修复

`_managed_runtime_debug_port()` 现在用 `_runtime_debug_port_available(port)`
按 `0.0.0.0` 绑定探测首选端口；被占时从首选值向上找下一个空闲端口（到 65535
后回绕查 5401..首选值），同时把内存中的 `plugin.display_plugin_debug_url`
改成实际端口并记录一条 warning。只影响 Core 托管的 stdio Runtime 启动路径；
不改持久化配置、不改服务端口、不另起服务。新增 4 条回归
`kb-next/tests/product/test_plugin_runtime_debug_port_s710.py`。

### 真机覆盖与复核

- 把候选 `connector.py`（SHA-256 `999abdd5…`）覆盖到标准用户安装副本，保留原文件
  `connector_s710_installed_before.py` 的哈希 `0b312653…`（`19-s710-overlay.txt`）。
  只重启 `kbqa` 自己的四服务（`20-restart-kbqa.txt`，`kbctl.py restart` exit 0），
  没有重启或改动 `kevin` 的服务。
- 新日志：`Plugin runtime debug port 5401 is already in use; using 5402 for this process`
  → `Connected to instance-scoped plugin runtime` → `plugin_runtime_ready`
  （`21-plugin-port-after.txt`、`22-agent-log-after-s710.txt`）。
- 端口对照：5401 仍归 `kevin` pid 1456；**5402 归 kbqa** pid 10816，命令行为
  `rt -s --ws-debug-port 5402`（同一日志）。`count_tokens` 从 `tools=0` 变为
  **`tools=33`**。
- 重新建立新对话并提问「WIN2070-USR-FLOW 演练的唯一口令是什么？夜间值守每天几点
  交接、在哪里交接？值班分机是多少？请逐条回答并说明来源。」：
  回答正确列出 **松风八号 / 每天 22:30 / 二号楼三层值班室 / 603**，来源为
  `kbqa-fullflow-2070.txt`，并引用原文条款；页面错误 `[]`（`23-agent-answer-after-s710.txt`、
  `06-agent-answer-after-s710.png`）。
- 最终 `/api/stats`：docs=1 / chunks=1 / nodes=19 / edges=30 / compiled=1 /
  kpages=1 / index_sources=1；网页四项检索（两个精确词、语义问句、跨用户否定词）
  全部符合预期，`ERRORS=0`（`09-search-ui-after-s710.json`）。
- 回归：把新测试放到修复前 HEAD `aea6230f2` 的临时 worktree 运行，**4 failed**；
  当前代码 **4 passed**（`25-s710-old-head-red.txt`、`26-s710-new-tests-passed.txt`）。
- 完整门禁 `kb-next/scripts/check.sh`：**1649 + 182 passed**
  （hv `kb-check-2071-s710`，85s / 0.90GB / rc0，`28-full-check-2071-raw.txt`）；
  `kb_ver.sh --check` ✓ 2.0.71。

## 四、清理与主实例恢复

`27-cleanup.txt`：先 `kbctl.py stop`（exit 0，四服务停止），再只杀 owner 为 `kbqa`
的 `python/pythonw/msedgewebview2` 进程（8 个），移除临时计划任务 `A10KbqaLaunch`、
本地用户 `kbqa`、两个同路径 `C:\Users\kbqa` 的 Win32_UserProfile 记录、profile 目录
和 `C:\Users\Public\kbqa_*` 文件；本机临时口令文件也删除。复查：
`USER_EXISTS=False`、`PROFILE_FOLDER_EXISTS=False`、`PUBLIC_LEFT=` 空、无 kbqa 监听。
主用户 5401 仍在，Windows 8766/8767/8770/8771 `/health` 全部 **200**；
`24-final-context.txt` 记录清理前主用户 `/api/about`=2.0.70 /
`dec077375f4af…`。

## 五、边界

- 仍是 **Windows 11 ARM64 的 x64 模拟层、无 AVX**；不是实际 x86-64 / Windows 10。
- 标准用户流程是在**已安装程序**上用独立知识根并复制测试配置完成；不是标准
  非管理员用户全新安装，也未实际跑 PaddleOCR 或第三方杀毒。
- 只修 S-710 这一项；S-698（旧 `doctor.py` 的 Unix `ps`）仍只登记，未扩成 Windows
  doctor CLI。NAS/Hnas 未动；A-10 Windows 专项不关闭。
- 原始复现脚本在 `scripts/`（含临时账号启动器，但不含口令、密钥或真实 API Key）。
