# 知识中枢 1.6.6 本机安装与发布验收

- 时间：2026-12-23（Asia/Shanghai）
- 本机：macOS 27.0.1（arm64）
- 来源：NAS `master` = `090e8116c098c4c692dc6295b665a94bba58f750`（1.6.6，已收口并上线）
- 合并提交：`28a3b58bb5260fc6c3a16a3f8f790ef88a3f676f`（合入 NAS 1.6.3~1.6.6 的提交）
- 公开发行标签：`v1.6.6` = `adb895ce76bdc1aedeb7032771342d04fc055d2e`
- 文档提交：`3ee600a4`；发行说明/下载页：`be9657d3`；发布前大小修正：`adb895ce`

## 1. 同步、验证与文档

- 1.6.6 合并无产品代码冲突；主线将内置扩展、`UPSTREAM.md` 与全部版本源同步为 1.6.6，未修改 NAS 生产。
- `kb-next/scripts/check.sh`：**908 passed + 99 passed**（日志 `kb-next-check.txt`）；根仓 unittest 18 项、`requirements_closure` 95/0、`number_consistency`、`audit_1212`、`pycheck`、`deploy/check_release_integrity.sh "$PWD" source`、`kb_ver.sh --check` 全部通过（`root-checks.txt`，版本源统一 1.6.6）。
- 截图：隔离 1.6.6 演示实例（5 篇测试文档、20 条演示对话，未用生产数据，端口 18765/18766/18770/18771）重截 **33 张页面图**，`desktop page errors: []`（`screenshot-capture.txt`）；另更新 09/10（1.6.6 原生安装器六项就绪、首次配置）与 11（安装后空库首屏）共 3 张；图册 `docs/界面一览-1.6.6.md` 共 **36 张**。旧 1.3.0/1.5.0/1.6.2 图册保留为历史链接。
- 文档：README / README.en / 文档中心 / FAQ / 安装说明 / 用户手册 / 说明书 / 技术架构全部更新为 1.6.6，并重建用户手册、说明书、技术架构 PDF（18/7/3 页）与 DOCX；`docs/下载.md` 下载表由 `scripts/kb_download_page.py` 从两站发行版生成，最新只显示 1.6.6。
- 界面回归证据：`docs-embed-check.txt` **FAIL:0**（四分区嵌入页实际 iframe 尺寸与贴底检查）、`audit-docs.txt` **FAIL:0**（17 档视口）、`matrix-docs.txt` **0 问题**（最终安装实例 8 档视口）。

## 2. 最终安装包（来自 tag v1.6.6 = adb895ce）

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| `dist/kb-agent_1.6.6_all.fpk` | 98,300,560 | `3fa070f59f34ba466a7f13ec178e872496c080e36598b7d750288591e34128f3` |
| `dist/知识中枢-1.6.6-macOS.dmg` | 67,975,930 | `37a904d70b74d55aa24dae33c00fa15c1520d90f44a808c08909c9fdf2e019c3` |

- FPK：`./deploy/build_fpk.sh` rc=0；`manifest` version=1.6.6、service_port=8765；载荷 3,427 文件（`fpk-build.txt`）。
- DMG：`./mac/installer/build.sh` rc=0；`hdiutil verify` checksum VALID；x86_64+arm64 通用安装器 ad-hoc 签名自检通过；payload 包含最终手册、说明书、DOCX 与 36 张公开截图（`dmg-build.txt`）。
- 两包均由 tag `v1.6.6` 指向的 `adb895ce76bdc1aedeb7032771342d04fc055d2e` 构建，大小与 SHA-256 见 `sha256.txt`。

## 3. 最终 DMG 原生安装与运行

- 挂载最终 DMG → 打开「知识中枢 安装器」→ 六项全部「已就绪」→「下一步：配置」→「启动知识中枢」。安装完成后 `~/Applications/知识中枢.app` Info=1.6.6，`.kb-release.json`=`version 1.6.6 / tag v1.6.6 / commit adb895ce…`。
- 本机四组件：8765 网关、8766 旧 API、8767 旧站、8768 kb-next；四者 `/health` 均 200，8765/8767 `/api/version` 与 8768 `/api/product/status` 均报 1.6.6；关闭安装器、卸载 DMG 后四组件仍在线（`verify.txt`）。
- 功能入口实测：`/api/v1` 200、`/llms.txt` 200（含 v1.6.6）、`/admin` 302 到 `/?page=settings`、`/mcp` 无 key 401、`/api/classify/status` 与 `/api/wps/status` 200；`/api/v1/system/info` 为 oss + marketplace=true + version v1.6.6；安装后 `agent-venv` 的 bs4/nacl/lark_oapi/dingtalk_stream/discord/nio/linebot/Crypto/telegram/slack_sdk 十个关键模块均可导入。
- 真实 Chromium（1440×1000）检查 `/?page=dash`、`/writing`、`/agent-settings?embed=1&only=agent`、`/nebula/universe/?embed=1`、`/?page=docs`、`/?page=settings`、`/agent-settings?page=settings#classify`：全部 HTTP 200，console error 0、pageerror 0、4xx/5xx 0（`browser-smoke.json`、首屏 `dashboard.jpg`）。
- 本机非空白 Mac 全新安装：复用既有 Python、虚拟环境和模型；本机为空库、未授权 WPS，真实 WPS 云同步、真实模型成稿和外部渠道入站未作为本机验收项。NAS 生产未改未重启。

## 4. 公开发行

- 已推送 Gitee 与 GitHub 镜像：`main` 与 `v1.6.6` 均为 `adb895ce76bdc1aedeb7032771342d04fc055d2e`（镜像推送脚本 rc=0）。
- `python3 scripts/kb_release.py` rc=0：GitHub `v1.6.6` id=`494064134`（两个附件 uploaded；FPK 98,300,560 / DMG 67,975,930 字节，digest 与本地一致）；Gitee `v1.6.6` id=`1499182`（两个附件大小一致）。两站旧 `v1.6.2` 发行版已清理（GitHub id=`493761084`、Gitee id=`1497632`），Git 标签和历史保留。
- 发布后两站都只列出 `v1.6.6`；4 个公开安装包链接实测返回正确总字节数（`remote-url-check.txt`、`release.txt`）。`docs/下载.md` 已由脚本刷新为 1.6.6（65 MB），`kb_download_page.py --check`、`kb_release.py --check-docs` 通过。
