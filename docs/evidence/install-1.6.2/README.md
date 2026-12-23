# 知识中枢 1.6.2 本机安装与发布验收

- 时间：2026-12-23（Asia/Shanghai）
- 本机：macOS 27.0.1（arm64）
- 来源固定点：NAS `master` = `aba8cf7dce6ea07d8b76db62816ed5840b97dafd`（1.6.2，已收口并上线）
- 主线合并提交：`e615a654`（`git merge --no-ff nas-import`，合入 60 个提交）
- 公开发行标签：`v1.6.2` = `0a82d57a82cdd303c7fa0997ba962c9aa6a8cdbc`（含 1.6.2 最终文档、下载页、36 张截图与安装器截图）
- 文档/截图提交：`c728dca0`、`c739dd78`、`0a82d57a`

## 1. 合并、验证与 macOS 适配

- 合并：`git merge --no-ff nas-import`；4 个冲突文件：`docs/README.md` 保留主线完整导航并更新到 1.6.2；`kb-next/builtin/extensions.json`、`kb-next/docs/UPSTREAM.md` 当前产品版本取 1.6.2；`kb-next/tests/product/test_gateway.py` 保留 X-KB-Shell 写接口守卫测试。
- 脱敏：合并带入的 4 处内网 IP 改为 RFC5737 保留地址；`secret_scan --staged` 阻断 0、提示 2（NAS 数据路径与私有应用标识，属已接受的公开源码提示）。
- 回归：`kb-next/scripts/check.sh` **908 passed + 99 passed，EXIT=0**；根仓 `test_update_engine` 9、`test_archive_update` 6、`test_self_update` 3、`test_requirements_closure` 95/0、`test_number_consistency`、`test_audit_1212` 全部通过（18 tests OK）；`tools/pycheck.py` **225 文件 OK**；`deploy/check_release_integrity.sh "$PWD" source` OK；版本源统一 **1.6.2**。
- 本轮不需要改产品代码：NAS 1.6.2 的同步/分类/界面对接已在源码内；主线只做版本合并、公开文档、截图、打包与本机替换。`kb-next/src/knowledgehub.egg-info` 通过 `uv sync --frozen --offline` 刷新到 1.6.2。
- 发布用页面截图：`tools/ui/capture_release_screenshots.py` 在隔离的 1.6.2 演示实例（5 篇测试文档、20 条演示对话，未使用生产数据，端口 18765/18766/18770/18771）重截 **33 张**；新增 WPS文档入口截图，脚本 `desktop page errors: []`。示例机未安装 `kdocs-cli`，因此 WPS 页面如实显示「组件未安装」、无同步文档，不伪造已连接。
- 另 3 张 1.6.2 安装器/首屏图：09、10 来自 1.6.2 DMG 原生安装器，11 来自安装后的本机服务空库首屏。图册 `docs/界面一览-1.6.2.md` 共 **36 张**；README / README.en / 文档中心 / 用户手册 / 产品说明书 / 技术架构 / FAQ / 安装说明已同步，并重建用户手册/说明书/技术架构 PDF 与 DOCX。

## 2. 最终安装包（来自 tag v1.6.2 = c739dd78）

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| `dist/kb-agent_1.6.2_all.fpk` | 98,291,869 | `a8848ba26a8b5d52cf150ae8ee3363f335e3758f43f93dc11763b3a7bcf32940` |
| `dist/知识中枢-1.6.2-macOS.dmg` | 66,870,360 | `9c53a7708cbca98bfbf6f21f53bda20101b921e32fe2d216d17f37b18d65a8d5` |

- FPK：`./deploy/build_fpk.sh` rc=0；manifest version=1.6.2、service_port=8765、载荷 3,403 文件；`app.tgz` 内含 `kb/run.sh`、`kb/VERSION`(1.6.2)、`kb/mcp_http.py`、`kb/deploy/requirements-agent.txt`。
- DMG：`./mac/installer/build.sh` rc=0；`hdiutil verify` CRC 有效；安装器 x86_64+arm64 通用、ad-hoc 签名自检通过；payload 含 1.6.2 用户手册、说明书与 36 张公开截图（含 37-docs-wps.jpg）。
- 两个包均由 tag `v1.6.2` 指向的 `0a82d57a…` 构建（含最终下载页与发行说明）；本机最终安装后的 `.kb-release.json` 与 `/api/version` 均为该提交。

## 3. 最终 DMG 原生安装与运行

- 挂载最终 DMG（校验通过）→ 打开「知识中枢 安装器」→ 程序文件替换 → 六项全部「已就绪」→「下一步：配置」→「启动知识中枢」。
- 安装后实际写入：
  - `~/Applications/知识中枢.app` Info.plist `CFBundleShortVersionString=1.6.2`；
  - `~/Library/Application Support/知识中枢/.kb-release.json`：`version=1.6.2`、`tag=v1.6.2`、`commit=0a82d57a82cdd303c7fa0997ba962c9aa6a8cdbc`。
- 四组件在本机监听：旧站 8767、旧 API 8766、kb-next 智能体 8768、网关 8765；`8765 /api/version` 1.6.2 + commit `0a82d57a…`，`8767 /health` status=ok/version 1.6.2，`8768 /api/product/status` ok=true/version 1.6.2，`8768 /healthz` code=0，`8766 /health` status=ok。
- 1.6.2 功能入口实测：`/api/v1` 200、`/llms.txt` 200、`/admin` 302 到 `/?page=settings`、`/mcp` 无 key 401；`/api/v1/system/info` deployment_mode=oss、enable_marketplace=true、cloud_service_url=https://space.langbot.app、version=v1.6.2；`/api/classify/status` 200、`/api/classify/health` 200；`/api/wps/status` 200，readable_extensions 不含 `.docm` / `.rtf` 且目标为 WPSDCS。
- 真实 Chromium（1440×1000）检查 `/?page=dash`、`/writing`、`/agent-settings?embed=1&only=agent`、`/nebula/universe/?embed=1`、`/?page=docs`、`/?page=settings`、`/agent-settings?page=settings#classify`：全部 HTTP 200，console error 0、pageerror 0、HTTP 4xx/5xx 0；见 `browser-smoke.json`、`verify.txt`、首屏 `dashboard.jpg`。
- 本机复用已有的 Python/虚拟环境/模型，不是空白 Mac 从零下载；本地为空库且未启用真实外部渠道/WPS 授权，不把空库或受控测试当真实模型成稿、真实 WPS 同步或外部渠道验收。未改 NAS 生产；1.6.2 为其已上线状态。

## 4. 已知边界

- WPS 云文档同步依赖本机 `kdocs-cli` 与用户授权；本机未安装该组件，只验证了接口、WPS文档入口、同步健壮性回归与失败时的如实提示，未做真实 WPS 账号同步。
- 分类设置为手动一键分类；自动目录/规则机制、关系层与夜批自动重分类未在本版实现。演示机未应用分类，页面显示空状态。
- 真实外部渠道（QQ/企业微信/钉钉/飞书/Slack/Discord/Telegram 等）需要平台凭据、权限与回调地址，未用真实账号验收。
- LangBot 原生 Space/市场/遥测是可选外部能力，未做真实云端交易验收；当前为空库本机演示，不代表生产数据规模。

## 5. 公开发行与镜像核对

- `scripts/kb_release.py` rc=0（最终重建包重新发布）：GitHub `v1.6.2` id=`493761084`，两附件均 `uploaded`，大小 `98,291,869` / `66,870,360`、digest 分别为本地 SHA-256 前缀 `a8848ba26a8b` / `9c53a7708cbc`；Gitee `v1.6.2` id=`1497632`，两附件大小一致。两站旧 `v1.5.0` 发行版已清理（GitHub id=`492795858`、Gitee id=`1495892`），Git 标签与源码历史保留。
- 发布时两站 `main` = `2e7604b12d9d2bb10de20fbfa84756e8bc55d3bd`（收尾证据文档再补推），`v1.6.2` tag = `0a82d57a82cdd303c7fa0997ba962c9aa6a8cdbc`；GitHub 用 `scripts/kb_gh_push.sh`（SSH over 443）推送，Gitee `sync-055:main` 与 tag 已推。
- 4 个公开安装包 URL 已核验可下载且大小与本地一致（GitHub 两包 ranged GET 206 Content-Range：`98,291,869` 与 `66,870,360`；Gitee 同名中文 DMG 与 FPK HTTP 200 Content-Length：`66,870,360` 与 `98,291,869`）。`docs/下载.md` 已由 `scripts/kb_download_page.py` 重建为只显示 1.6.2；`kb_download_page.py --check`、`kb_release.py --check-docs` 均通过。本机 `dist/` 旧 1.5.0 包已删除，只留 1.6.2 FPK/DMG 与用户手册。
