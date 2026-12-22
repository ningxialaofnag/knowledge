# macOS DMG 本机安装验收（1.0.0 → 1.0.1）

时间：2026-12-21 13:27–13:36（Asia/Shanghai）
机器：本机 Mac（macOS 27.0.1，arm64）
用户指令：DMG 安装包要在苹果电脑上实际安装、跑起来看；顶部栏仍为黑色，与浅色界面不一致，要修复后重新安装。

## 1.0.0 首次实装与暴露的问题

- 挂载 `dist/知识中枢-1.0.0-macOS.dmg`，`hdiutil verify` 通过；SHA-256 与公开发行一致：`215dd83773fb88baf30e640656a24809349f6b4e7d38317de9722efa97680132`。
- 从 DMG 打开原生安装器：6 项检查全部“已就绪”（沿用本机已有 Python/依赖/向量模型），点“下一步：配置”→“启动知识中枢”。
- 实际写入：`~/Applications/知识中枢.app`（Info 1.0.0）；`~/Library/Application Support/知识中枢/.kb-release.json` 为 `version=1.0.0 / commit=efeb2040 / tag=v1.0.0`。原配置与数据保留。
- 启动后旧站 8767、API 8766、新智能体 8768、网关 8765 均监听，`/api/about` 为 1.0.0，主站和 `/writing` 返回 200。
- **S-459**：`GET http://127.0.0.1:8765/static/ui-v2/agent-round2.css?v=20261221a` 返回 404，而直连 8768 返回 200。真实 Chromium 打开 `/`、`/writing` 均报严格 MIME 错误并退回第二轮旧样式。根因是网关白名单漏了 `agent-round2.css`。
- **S-460**：用户查看实际安装后的原生窗口，顶部标题栏仍为旧版黑色。源码 `mac/installer/AppShell.swift` 仍硬编码 `.darkAqua` 与 `#0f1419`；三张壳内提示页也沿用深色。

## 修复

- S-459：`kb-next/gateway/kb_gateway.py` 的 `is_agent_path()` 白名单补 `static/ui-v2/agent-round2.css`；`test_gateway.py` 新增路由回归断言。
- S-460：`mac/installer/AppShell.swift` 改为 `.aqua` 浅色外观、透明标题栏、暖白底 `#F8F6F2`、无标题栏分隔线；启动/权限/错误提示页同步浅色。`deploy/check_release_integrity.sh` 增加门禁，源码若回退到 `.darkAqua` 或不再设置透明标题栏则拒绝打包。
- 版本升 **1.0.1**；构建源与标签 `v1.0.1` = `83750b47a38837a9997ce66f3bbcb77d379d9175`。

## 1.0.1 重新安装与实测

- 最终 DMG：`知识中枢-1.0.1-macOS.dmg`，61,655,155 字节，SHA-256 `f4454ac9c78891e394361864793b3e3b742c93858451e43701f170f15a26c37c`；`hdiutil verify` 通过。
- 最终 FPK：`kb-agent_1.0.1_all.fpk`，90,322,322 字节，SHA-256 `e91d5e44a45c209ab6f93e8f0e639a5ca6cefc29895ee5ab882f2a419c51b458`（构建/完整性门禁通过；本轮未在 NAS 重装）。
- 挂载 1.0.1 DMG，从原生安装器完成安装：各步骤“已就绪”，点“下一步：配置”→“启动知识中枢”。实际写入的 `.kb-release.json` 为 `version=1.0.1 / tag=v1.0.1 / commit=83750b47…`；`~/Applications/知识中枢.app` Info 版本为 1.0.1。
- 四个本机组件均正常：旧站 8767、API 8766、智能体 8768、网关 8765；`kbctl status` 四项正常。8765/8767 的 `/api/about` 为 1.0.1、commit `83750b47…`；8768 的 `/api/version` 为 1.0.1。
- `GET /static/ui-v2/agent-round2.css?v=20261221a` 经 8765 与直连 8768 均 **200 / text/css / 6926 字节**。
- 真实 Chromium（1440×1000）打开 `/`（内嵌 `/agent?embed=1`）、`/writing`、`/agent-settings?embed=1&only=agent`：全部 200；各页 console error 0、pageerror 0、HTTP 4xx/5xx 0。`/` 的内嵌页与 `/writing` 的 `agent-round2.css` 均已成功解析，**45 条规则**生效。明细见 `browser-api-smoke.json`。
- 原生窗口整窗截图：`native-window.jpg`（2560×1698 原截转 JPEG）。标题栏为暖白浅色，和页面顶部衔接，无黑色条；页面显示 v1.0.1 且已是第二轮紧凑写作界面。标题栏中央区域像素均值约 `(248,246,242)` = `#F8F6F2`，非黑色。

## 范围与边界

- 本机原已安装 0.0.112 的运行时/配置/数据；两次 DMG 安装均保留这些内容，安装器检测后复用已就绪环境。不是空白机器上从零下载 350MB 依赖的全新安装，也不是 NAS 真机升级。
- 本机测试模型端点 `http://127.0.0.1:18999/v1` 当前未运行，页面如实显示“模型未配置/不可用”；本轮验证安装、启动、浅色原生壳、样式与核心入口，不把真实模型成稿计入本次验收。
- 本轮不改 NAS 生产；FPK 只重新构建并纳入同一版本，不执行 NAS 安装/重启。
