# 知识中枢 1.3.0 本机安装与发布验收

- 时间：2026-12-22 14:00–14:16（Asia/Shanghai）
- 本机：macOS 27.0.1（arm64）
- 来源固定点：NAS `master` = `257f544ee8415c36e2610683092cba7c7853c0d9`（2026-12-22 13:42），较 1.0.0 基线带入 98 个提交；主线合并提交 `272f1ae3`
- 公开发行标签：`v1.3.0` = `c2542116ef1569dafcc162c9111364155ab39189`

> 本版固定为 1.3.0 及该时刻已提交的改动。NAS 随后继续审计修复、计划全部收口再升 1.5.0；那些提交没有混入本次 1.3.0 包。

## 1. 验证与修复

- 合并：`git merge nas-import`，保守解决 12 个冲突文件，保留 Mac 1.0.1 的浅色窗口与网关样式修复；Mac 1.0.1 两条台账改号 S-459/S-460 避开 NAS 同号条目。
- 回归：`kb-next/scripts/check.sh` 在修复 macOS socket 路径后 **845 passed + 76 passed，EXIT=0**；`tools/pycheck.py` **OK：208 文件**；根仓 update_engine 9、archive_update 6、self_update 3、requirements_closure 75/0、number_consistency、audit_1212 全通过；`deploy/check_release_integrity.sh "$PWD" source` OK。
- 构建修复：
  - `fc2703df`：新合入的 WebSocket 网关测试在 macOS 上因 pytest 临时路径超过 AF_UNIX 104 字节失败；把 socket 放到 `/tmp` 短目录并在 finally 清理。
  - `4fa9ad59`：本机宿主注入 `SDKROOT=/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk`，缺 SwiftUI 宏插件；DMG 构建前 `unset SDKROOT`，沿用当前 Xcode 平台 SDK。
- 文档与截图：`dee5833f` + `ab1991c7` + `c2542116`；另见「3. 截图」。

## 2. 安装包（最终构建，来自 tag v1.3.0）

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| `dist/kb-agent_1.3.0_all.fpk` | 95,139,119 | `4234bb2a999b0e87549a21a4dc8de03989d6c91f90185ca80fd63e40e6e116bb` |
| `dist/知识中枢-1.3.0-macOS.dmg` | 61,830,954 | `fc81b065fe0ef681cbb40fd06cd724dc4a25b419c149a6c758b8966a24b128a3` |

- FPK：`./deploy/build_fpk.sh` rc=0；载荷 2,932 文件（约 95.1 MB），含 1.3.0 用户手册 PDF / 界面一览 / 说明书；manifest 版本 1.3.0、描述已改当前入口、license=MIT。
- DMG：`./mac/installer/build.sh` rc=0；`hdiutil verify` CRC 有效；`file` 验安装器为 x86_64+arm64 通用 Mach-O，ad-hoc 签名自检通过；payload 含当前 35 张截图、用户手册 PDF、说明书 PDF 与 `界面一览-1.3.0.md`。
- 两个包均从最终 tag 指向的提交 `c2542116…` 重建；本机安装在最后这次重建之后复测。

## 3. 截图重做

- 脚本：`tools/ui/capture_release_screenshots.py`，运行于 1.3.0 本机演示库实例（5 篇测试文档、20 条演示对话），未使用生产库数据。
- 35 张（2026-12-22 重新截取）：10 个主页面、文档管理三个入口、Wiki 详情、图谱四视图、关键设置分节（含 WPS/渠道/流程角色/插件 Skill/权限/模型等）、运行环境、Mac 安装器 3 张、手机视图 3 张。
- `desktop page errors: []`；35 张均落盘（见 `docs/界面一览-1.3.0.md` 与 `docs/screenshots/`）；旧 `12-mac-steps.jpg` 删除，相关引用已清理。
- 重生成：`docs/知识中枢-用户手册.pdf`（18 页，1.7 MB）、`docs/说明书-知识中枢.pdf`（7 页）、`docs/说明书-知识中枢.docx`、`docs/知识中枢技术架构说明文档.docx/.pdf`、`docs/用户手册.docx`。

## 4. 最终 DMG 原生安装与本机运行

- 挂载最终 DMG（校验通过），从挂载卷的「知识中枢 安装器.app」打开；安装器六项检查全部「已就绪」，点「下一步：配置」→「启动知识中枢」。安装完成后实际写入：
  - `~/Applications/知识中枢.app` Info.plist `CFBundleShortVersionString=1.3.0`；
  - `~/Library/Application Support/知识中枢/.kb-release.json`：`version=1.3.0`、`tag=v1.3.0`、`commit=c2542116ef1569dafcc162c9111364155ab39189`。
- 启动后四组件在本机分别监听：旧站 8767、API 8766、kb-next 智能体 8768、网关 8765；`mac/kbctl status` 四项正常；安装后的 agent.log 有 `Connected to instance-scoped plugin runtime.`。
- 版本/健康：8767 `/api/about` 200、version=1.3.0、commit=c2542116…；8768 `/api/about` 200、edition=kb-next、version=1.3.0；8768 `/api/product/status` 200、ok=true、version=1.3.0；8766 `/health` 200。
- 真实 Chromium（1440×1000）打开 `/?page=dash`、`/writing`、`/agent-settings?embed=1&only=agent`、`/nebula/universe/?embed=1`、`/?page=docs`、`/?page=settings`：全部 HTTP 200，**console error 0、pageerror 0、HTTP 4xx/5xx 0**；明细见 `browser-smoke.json`。整窗/首屏证据 `dashboard.jpg`，同时更新 `docs/screenshots/11-mac-app.jpg`。
- 边界：本机复用了既有 Python/虚拟环境/模型（不是空白 Mac 从零下载）；本地演示库为空，页面如实显示“模型未配置/不可用”和 0 文档；真实外部渠道与 WPS 授权没有配置，不把受控/空库测试当真实模型成稿或外部平台验收。未改 NAS 生产。
