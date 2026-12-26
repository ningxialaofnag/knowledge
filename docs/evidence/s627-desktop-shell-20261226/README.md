# S-627 桌面壳自升级不更新二进制 + A-05 真实冷启动复测

日期：2026-12-26 18:18（Asia/Shanghai）

## 发现

按 A-05 做真实桌面壳冷启动时，先核对运行中的壳二进制：

- `~/Applications/知识中枢.app` 的 `Info.plist` 已是 2.0.32，但 `Contents/MacOS/知识中枢` 和 `Support/知识中枢/mac/KBShell` 仍是 **2.0.21 编译出的旧二进制**：374,368 B，SHA-256 `7dee88608ef6678148e45aa704c47e0b840728d17b13742632c4a51dcbb420cd`，mtime 14:13:12。
- 2.0.24 改过 `AppShell.swift`（统一知识存储根目录、根不可用拦截、启动日志搬到根内）。归档自升级只更新程序代码和 `~/Applications/知识中枢.app/Contents/Info.plist` 的版本号/图标；`_refresh_launcher()` 不替换壳二进制，源码归档也没有预先编译好的 `mac/KBShell`。
- 实际退出旧壳（`osascript ... quit`）后，4 个服务仍在监听、继续运行（`old-shell-quit-left-services.txt`）；因为旧壳只去 `Support/知识中枢/logs/*.pid` 找 pid，而 2.0.24 后的 pid 在新知识根 `知识中枢资料/日志/`。这证实不是“版本文字过期”，而是真实行为差异。
- 另：用独立 `mac/kbctl stop` 时默认端口是 8770/8771，而当前由桌面壳拉起的实际端口是 8767/8768；必须带 `KB_LEGACY_PORT/RAG_PORT/KB_AGENT_PORT`，否则会漏停旧站/新智能体并导致重复实例。该问题已现场清理（终止旧 PID 35003/35081 并删除旧 pid 文件），与旧壳退出后残留是两个独立问题。

## 已做的本机修复（只升级本机安装，不改代码/版本）

- 先备份旧壳、`mac/KBShell`、Info.plist、`.kb-release.json` 到
  `~/Library/Application Support/知识中枢-backup-pre-shell-refresh-20261226/`。
- 退出旧壳并停掉全部服务（包括 8767/8768 上的旧实例），确认 8765–8771 无监听。
- 挂载本机已发布的 `dist/知识中枢-2.0.32-macOS.dmg`，校验 payload 的 `config.py` 版本是 2.0.32、`mac/KBShell` SHA-256 是
  `9e797917de6760a4a58a3793e91cc995c6003a14f5fd2c987ab1928bd8d3ae05`（410,336 B，mtime 18:00:37）。
- 确认 payload 不含 `data/sources/logs/exports/runtime/models/venv/知识存储位置.txt` 后，用 `ditto` 铺回 `~/Library/Application Support/知识中枢`，把新 `KBShell`/AppIcon 放进 `~/Applications/知识中枢.app`，plist 版本置为 2.0.32。
- 刷新后 `~/Applications/知识中枢.app/Contents/MacOS/知识中枢` 与 `Support/知识中枢/mac/KBShell` 的 SHA-256 都是
  `9e797917de6760a4a58a3793e91cc995c6003a14f5fd2c987ab1928bd8d3ae05`；知识根指针仍是 `/Users/kevin/知识中枢资料`，原数据/索引/运行时不搬、不删。
- 使用中实际端口恢复为 8765（网关）/8766（API）/8767（旧站）/8768（新智能体）。

## A-05 真实桌面壳冷启动复测（刷新壳后，全停启动）

用 `open -na ~/Applications/知识中枢.app` 后轮询 `/api/health` 与 `app.log` 的首屏请求；两次均在服务全停、无监听的状态开始（完整输出 `cold-start-2runs.txt`）：

| 轮次 | 壳进程出现 | 网关健康（`/api/health`） | 首个 `GET /` | 首个 `/api/stats` |
|---|---:|---:|---:|---:|
| 第 1 次（新壳刷新后首启） | +0.076s | **+10.908s** | +11.425s | +11.579s |
| 第 2 次（再次全停后冷启） | +0.056s | **+7.617s** | +8.084s | +8.191s |

- 启动后四进程监听为 8765/8766/8767/8768；`/api/about` = 2.0.32 / `d05fd96171e5edc2fb92585805ba9fd8dde3e2f5`；`/api/workdir` 的知识根为 `/Users/kevin/知识中枢资料` 且 `pending=false`、`writable=true`。
- 第 2 轮新智能体日志：`BuildAppStage took 3.32s (t+3.5s)`，`plugin_runtime_ready at t+4.0s`，之后网关就绪；本轮只测时，未改启动实现、未做进一步压缩。
- 刷新后退出：壳进程 +0.200s 消失，4 个服务监听 +0.392s 全部消失（刚退出瞬间还见过一眼旧 agent 进程，随后退出，最终无残留）。
- 之前一次（刷新前、旧壳带两个遗留端口）测到 8.711s/9.234s，因不是全停、不能作数，保留在 `/tmp` 未收入本证据。

## 交接/暂停状态

- 用户要求暂停搬家，2026-12-26 18:18 时生产本机：桌面壳 PID 67042、网关 PID 67307、API PID 67150、旧站 PID 67149、新智能体 PID 67172；版本 2.0.32 / d05fd961，界面在 8765 正常。
- **未改产品代码、测试、依赖、版本号，未重新发版/推送**；本轮只生成本证据、更新 HANDOFF/ISSUES/审计说明书。
- **未解决（已登记 S-627，待后续决定/排期）**：`deploy/self_update.py::_refresh_launcher()` 只更新 Info.plist/图标，不替换壳二进制；源码归档不含编译好的 `mac/KBShell`。当前本机已用官方 DMG 手动刷新，其他从 2.0.24 之前自升级上来的机器可能仍是旧壳；若继续修，需要把新壳随发布包分发并在归档自升级中原子替换 `~/Applications/知识中枢.app/Contents/MacOS/知识中枢`，同时补回归。
- **A-14** 截图仍是 2.0.0 时期，未开始重截。**A-05** 真实冷启动已有数字，待后续收口文档。旧入口去留等需用户决定事项不变。
