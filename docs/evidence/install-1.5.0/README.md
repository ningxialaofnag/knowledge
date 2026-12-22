# 知识中枢 1.5.0 本机安装与发布验收

- 时间：2026-12-22 20:00–20:21（Asia/Shanghai）
- 本机：macOS 27.0.1（arm64）
- 来源固定点：NAS `master` = `a6528e29d8859d7ce7b0dd00bb9d6bc805df05ed`（2026-12-22 20:01，已上线 1.5.0）
- 主线合并提交：`92014dc802d16cfb786c4bd7e76a47c80b2cf8e1`（`git merge --no-ff nas-import`，63 个提交）
- 公开发行标签：`v1.5.0` = `00ad5c6a4ab18c23bfafecc7b32d4d86684ff168`（含 1.5.0 文档/截图和 macOS 依赖闭环修复）
- 公开文档提交：`dd4a181c69cdf3517ad1fd86da5d642820472c25`

> 本轮从 NAS 取回的是已提交、已收口并已上线的 1.5.0。NAS HEAD 使用 `v1.5.0` 标签而非 `handoff-*`，所以 `kb_nas_check.sh` 的 `NAS_ROUND_DONE` 为 no；NAS `docs/HANDOFF.md` 已写明 20:00 收口上线，`v1.5.0` 标签与提交一致。主线只合并历史，不改 NAS 生产。

## 1. 合并、验证与 macOS 适配

- 合并：`git merge --no-ff nas-import`；冲突 3 文件：`docs/ISSUES.md`（旧 Mac Q-127/Q-127b 改号 Q-147/Q-148 避免与 NAS Q-127 重号）、`docs/自动升级-设计.md`（同时保留 macOS archive 自升级与 NAS 升级渠道边界）、`kb-next/src/langbot/templates/config.yaml`（采用 NAS 1.5.0：移除自带 RAG/向量库配置，恢复原生 MCP/marketplace/Space）。
- 脱敏：合并带入的 1 处文档内网 IP 改 RFC5737 保留地址；2 处上游配置样例密码改占位符。公开前 secret scan 阻断 0。
- 回归：`kb-next/scripts/check.sh` **882 passed + 99 passed，EXIT=0**；根测试 `test_update_engine / test_archive_update / test_self_update / test_requirements_closure / test_number_consistency / test_audit_1212` 合计 **18 tests OK**；`tests/test_requirements_closure.py` **95 通过 / 0 失败**；`tools/pycheck.py` **OK 225 文件**；`deploy/check_release_integrity.sh "$PWD" source` OK。
- 主线适配：
  - macOS 的 `/var` 是指向 `/private/var` 的符号链接，插件的传输根安全绑定测试改用 `realpath(tempdir)`，产品逻辑不变；
  - 内置扩展与 `kb-next/docs/UPSTREAM.md` 的当前产品版本从 1.3.0 补到 1.5.0（版本记录测试要求）；
  - `tools/build_manual_pdf.py` 通过同目录临时 HTML 加载相对截图路径，重新生成的用户手册 PDF 内嵌 17 张截图（不再把相对路径当破图）；
  - **发布依赖闭环**：合并后的 `kb-next/uv.lock` 新增 beautifulsoup4、pynacl 及 35 个渠道适配器运行库，但安装器旧的 `deploy/requirements-agent.txt` 未重导出；已从锁文件重新导出为 **638 行**，并在 `mac/install.sh` 的依赖探针增加 10 个关键模块。旧 1.3.0 运行时实测会报缺 10 项，经安装器「一键全部安装」安装后全部可导入。
- 发布用截图：`tools/ui/capture_release_screenshots.py` 在隔离的 1.5.0 演示实例（5 篇测试文档、20 条演示对话，未用生产数据）重截 32 张页面图，`desktop page errors: []`。三张 macOS 安装器/首屏图来自本次 DMG 实装与安装后的空库首屏。共 35 张，图册 `docs/界面一览-1.5.0.md`。
- 文档重建：README / README.en / 文档中心 / 用户手册 / 产品说明书 / 技术架构 / FAQ / macOS 与飞牛安装说明 / 下载说明同步 1.5.0；重建 `docs/知识中枢-用户手册.pdf`（18 页、17 张图、约 2.8MB）、`docs/说明书-知识中枢.pdf`（7 页）、`docs/知识中枢技术架构说明文档.pdf`（3 页）、三份 DOCX 与 `dist/用户手册.pdf`。

## 2. 最终安装包（来自 tag v1.5.0 = 00ad5c6a）

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| `dist/kb-agent_1.5.0_all.fpk` | 97,588,971 | `17f8cec51615f9ad8738f00cda783d497084e2ba094d91b10724bdbdea09b530` |
| `dist/知识中枢-1.5.0-macOS.dmg` | 63,986,518 | `eaefca2733f5a4276c9718456fba48ccd880709a2f42e63e647498c662ff5fe7` |

- FPK：`./deploy/build_fpk.sh` rc=0；manifest version=1.5.0、service_port=8765；载荷 3,353 文件（约 96MB），含 `app.tgz` 下的 `run.sh`、`VERSION`、`mcp_http.py`、`deploy/requirements-agent.txt`；包自带 1.5.0 用户手册。
- DMG：`./mac/installer/build.sh` rc=0；`hdiutil verify` CRC 有效；安装器 x86_64+arm64 通用 Mach-O，ad-hoc 签名自检通过；payload 含 35 张当前截图、1.5.0 用户手册、说明书 PDF 与图册。
- 两个包均由 tag `v1.5.0` 指向的 `00ad5c6a…` 构建；本机最终安装后的 `.kb-release.json` 与 `/api/version` 均为该提交。

## 3. 最终 DMG 原生安装、依赖与运行

- 挂载最终 DMG（校验通过）→ 打开「知识中枢 安装器」→ 程序文件自动展开；检测到旧 1.3.0 运行时缺 10 项智能体依赖 → 点「一键全部安装」从清华 PyPI 镜像安装成功 → 六项全部「已就绪」→「下一步：配置」→「启动知识中枢」。
- 安装后实际写入：
  - `~/Applications/知识中枢.app` Info.plist `CFBundleShortVersionString=1.5.0`；
  - `~/Library/Application Support/知识中枢/.kb-release.json`：`version=1.5.0`、`tag=v1.5.0`、`commit=00ad5c6a4ab18c23bfafecc7b32d4d86684ff168`。
- 四组件在本机监听：旧站 8767、旧 API 8766、kb-next 智能体 8768、网关 8765；`8765 /api/version` 1.5.0 + commit `00ad5c6a…`，`8767 /health` status=ok/version 1.5.0，`8768 /api/product/status` ok=true/version 1.5.0，`8768 /healthz` code=0，`8766 /health` status=ok。
- 安装后的 `runtime/agent-venv` 实测可导入：bs4、nacl、lark_oapi、dingtalk_stream、discord、nio、linebot、Crypto、telegram、slack_sdk；对应版本 beautifulsoup4 4.15.0、pynacl 1.6.2、lark-oapi 1.9.0、dingtalk-stream 0.24.3、discord-py 2.7.1、matrix-nio 0.26.0、line-bot-sdk 3.28.0、pycryptodome 4.8.0、python-telegram-bot 22.8、slack-sdk 3.53.0。
- 1.5.0 功能入口实测：`/api/v1` 200、`/llms.txt` 200、`/admin` 302 到 `/?page=settings`、`/mcp` 无 key 401；`/api/v1/system/info` deployment_mode=oss、enable_marketplace=true、cloud_service_url=https://space.langbot.app、version=v1.5.0；`/api/wps/status` readable_extensions 不含 `.docm` / `.rtf`。
- 真实 Chromium（1440×1000）检查 `/?page=dash`、`/writing`、`/agent-settings?embed=1&only=agent`、`/nebula/universe/?embed=1`、`/?page=docs`、`/?page=settings`：全部 HTTP 200，console error 0、pageerror 0、HTTP 4xx/5xx 0；见 `browser-smoke.json`、`verify.txt`、首屏 `dashboard.jpg`。
- 边界：本机复用了已有的 Python/虚拟环境/模型，不是空白 Mac 从零下载；本地为空库且未启用真实外部渠道/WPS 授权，不把空库或受控测试当真实模型成稿、真实 WPS 同步或外部渠道验收。没有修改 NAS 生产；1.5.0 为其已上线状态。
