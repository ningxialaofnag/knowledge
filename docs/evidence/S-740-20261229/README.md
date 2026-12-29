# S-740 工程记录（2026-12-29）：清理双壳，只留旧壳，合并 S-736~S-739 三处改动

## 背景

用户 2026-12-29 指出飞牛上看到的 2.0.93 是旧壳（含 Wiki知识 / 对话记录 / 运行环境），
而 S-736~S-739 全改在 `kb-next` 的 8 页新壳上；且 S-736~S-739 预览临时占用 18765，
让用户看到另一套界面。用户明确指令：

1. 两套清理掉，只留一套（用户在用的旧壳）；
2. 下午改的 3 个界面（上传文章进母菜单、语义检索并入知识图谱、知识图谱版式）保留并合并进来；
3. 清干净、弄成完整闭环，别再折腾；飞牛未确认前不动。

## 改了什么

- `kb-next/src/langbot/pkg/product/web_user/routes_shell.py`
  - 删除产品 `/` 路由（独立新壳入口）；保留 `/agent-settings`（旧壳内嵌组件）与 `/writing`（旧壳智能写作 iframe）。
- `kb-next/src/langbot/templates_user/main.html`
  - 删除 `<aside class="side">`、`<header class="topbar">`、移动端侧栏遮罩与遮罩样式；
  - 删除重复视图 `v-agent / v-dash / v-wiki / v-eval / v-nebula / v-unavailable`，只保留 `v-upload / v-docs / v-settings`；
  - `EMBED=true`、`PAGES` 收敛为 upload/docs/settings；`go()` 不再有独立壳 fallback；
  - 删除独立页死代码：`loadDash/fmtSize/runSearch/runAsk/loadKpages/selectKpage/readKpageSource/loadEval/scheduleKpageSearch/nebulaTab/toggleSide/health/setLive` 及对应 window 暴露与窗口监听；
  - 内嵌组件跨页动作交主壳：`openWikiById`→`parent.openWikiById`；`dirUploadHere`→`parent.kbOpenUpload`；`upGoto`→`parent.kbOpenDocsDir`；`wpsDocsSettings`→`parent.go('settings')+setSec('wps')`；上传页支持 `?target=` 预设目标。
- `templates/main.html`（旧壳，唯一保留界面）
  - 左侧母菜单「语义检索」→「上传文章」（`data-page="upload"`，复用 `#i-upload` 图标）；新增 `#v-upload` 内嵌 `uploadFrame`；
  - 知识图谱视图 `#v-nebula` 顶部新增「知识图谱 / 语义检索」二级页签；`#v-search` 顶部同样两个页签（`nbTab`），不再占母菜单；
  - 知识概览「语义检索」按钮、命令面板的检索项改走知识图谱检索页签，左侧高亮知识图谱；
  - 新增 `kbOpenUpload(path)`、`kbOpenDocsDir(dir)` 供组件调用主壳切页，`go('upload')` 支持 `KB_UPLOAD_TARGET` 预设目标。
- 测试
  - `kb-next/tests/product/test_step16_user_shell.py`：`/` 期望 404；断言组件页无侧栏/顶栏/重复视图；
  - `test_dev_core.py`、`test_step12_retirement.py`、`test_wps_sync.py`：不再请求产品 `/`，改 `/agent-settings?...`。
- 清理
  - `templates/` 下 18 个未入库 `*.bak*` 旧备份删除；
  - `dist/` 删除 2.0.72~2.0.92 共 72 个旧包（FPK/DMG/ZIP/SHA256），只保留 2.0.93 一套（FPK/DMG/Windows ZIP+SHA256）与《用户手册.pdf》；`dist/` 3.5G → 192M。
- 版本
  - `./scripts/kb_ver.sh` 统一升到 **2.0.99**（跨版本号只报这一版；2.0.94~2.0.98 只是历史提交）。

## 验证（本机）

```text
cd kb-next && .venv/bin/python -m pytest   tests/product/test_step16_user_shell.py tests/product/test_dev_core.py   tests/product/test_step12_retirement.py tests/product/test_wps_sync.py   tests/product/test_gateway.py -q
→ 49 passed, 10 warnings
```
- `kb-next/.venv/bin/ruff check kb-next/src/langbot/pkg/product/web_user/routes_shell.py` → All checks passed
- `git diff --check` → rc=0
- 两文件内联脚本 `node --check` → 0 bad
- `./scripts/kb_ver.sh --check` → 版本一致 2.0.99

## 追加（同一提交）

- 新增 `kb-next/tests/product/test_single_shell.py`：静态回归，锁住「旧壳是唯一壳」「9 个入口保留（上传文章替换语义检索）」「新壳独立侧栏/顶栏/重复视图已删除」「组件跨页导航交主壳」「产品 `/` 路由已删除」——合并进上述 5 个测试文件后 **53 passed**。
- 工具口径回到旧壳：`tools/ui/shell_check.py` 期望 9 项（智能写作/知识概览/上传文章/文档管理/Wiki知识/知识图谱/对话记录/评估优化/系统设置）；`audit.py`/`matrix.py`/`a11y_check.py`/`theme_check.py` PAGES 同步；`capture_release_screenshots.py` 检索页回到 `/?page=search`。
- 删除 `tools/ui/upload_nav_check.py`（S-737 新壳独立页专用，选择器已不存在；旧壳上传/检索验收待浏览器实测时改写到旧壳 DOM 上）。

## 追加验证（Round 2，同一 S-740）

- 旧壳接线核对：导航 10 项（9 个页面 + 运行环境 `/env`，由 `env_web.py` 的 `/env` 蓝图承接并在 `app.py` 注册）均有对应视图或路由；模板/组件引用的 79 个 API 路径全部能在旧站或产品路由声明中找到；旧壳内嵌的 8 个设置分节（`agent_model/agent_chat/agent_channels/agent_flow/agent_ext/agent_policy/wps/classify`）与组件 `data-set`/`SET_TITLES` 一一对应。
- `kb-next/tests/product/test_single_shell.py` 增加两条交叉一致性测试（导航→视图/运行环境路由；内嵌设置分节）；`test_step16_user_shell.py` 增加上传组件页 200 断言；修正 `tests/test_first_use.py` 的过期按钮文案断言（「配置资料目录」）。
- 清理：删除可再生的旧构建目录 `deploy/.build`（约 240MB，`deploy/build_fpk.sh` 每次构建开始会重建）与已登记为废弃备份的 `docs/tools/md2docx.py.bak`；`dist/` 保留 2.0.93 一套作为飞牛回退兜底（待 2.0.99 部署确认后替换/清理）。
- 验证：`pytest tests/product/{test_single_shell,test_step16_user_shell,test_dev_core,test_step12_retirement,test_wps_sync,test_gateway}.py` → **55 passed**；旧壳离线回归 `tests/test_first_use.py`、`test_ux_polish.py`、`test_visual_copy.py`、`test_api_stability.py` 全部通过，`test_conv_sync_simplify.py` 35 项 / 0 失败；`ruff`、`py_compile`、`git diff --check` 通过；`./scripts/kb_ver.sh --check` → 版本一致 2.0.99。
- 旧壳页面后端追加回归（Round 3）：`tests/test_search_relevance.py`、`test_libraries.py` 全部通过；`test_extlib_kpage.py` 67 项、`test_extlib_zh.py` 77 项全部通过（均为离线/临时目录，不写正式数据）。

## Round 4：用户验收 2.0.99、下达「永远只留最新版」铁律并授权全部替换

- **铁律**：用户 2026-12-29 明确「永远只保留最新版，一版一版往下迭代，所有旧版本全部替换/干掉」，已写入 `AGENTS.md` §0「2026-12-29 用户铁律（永远只留最新版）」并记入长期记忆。
- **浏览器 UI 审计（隔离实例 127.0.0.1:18875，2.0.99 旧壳，数据为 1.0G 知识根副本；本机 8765 与飞牛未参与）**：
  - `KB_WEB_BASE=http://127.0.0.1:18875 KB_CHROMIUM=<playwright chromium-1148> ./venv/bin/python tools/ui/audit.py`（经 `hv kb-audit-s740`，392s，峰值内存 1.20GB）→ **`== FAIL: 0 ==`**（两段：8 页 × 18 档位全过，日志 `~/Library/Logs/heavy/20261229-212009_kb-audit-s740.log`）。
  - 复核各保留页面 HTTP 200：`/`、`/env`、`/extlib`、`/?page=settings`、`/agent-settings?embed=1&page=upload|docs`、`/writing?embed=1`、`/nebula/universe/`；首页菜单 10 项（智能写作/知识概览/上传文章/文档管理/Wiki知识/知识图谱/对话记录/评估优化/系统设置/运行环境），无「语义检索」母菜单项，`v-upload` 与 `nbTab` 在模板中。
- **飞牛升级 2.0.93 → 2.0.99（2026-12-29 21:26–21:31，飞牛测试机 LFNAS / NAT 192.0.2.2，经端口转发 2222/18765）**：
  - 备份原程序目录 → `/tmp/kb-backup-2093.tgz`（192MB，`kb/` 整树）。
  - 本地仓库打代码载荷（38MB，排除 `.git/venv/data/logs/run/sources/models/dist/runtime/docs/evidence/kb-next/{tests,docs}` 等）→ `/tmp/kb-update-2099.tgz`，以 `kb-agent` 用户解包覆盖 `/vol1/@appcenter/kb-agent/kb`（原 2.0.93 到 2.0.99 无删除文件，新增 `routes_extlib.py` 等 10 个文件随包解出）。
  - `/vol1/@appconf/kb-agent/kb-agent.env` 中 `KB_VERSION` 2.0.93 → 2.0.99（旧站 `/api/version` 读它；不改会继续报 2.0.93，产品侧 `/api/version` 已由 `version.py` 报 2.0.99）。
  - `appcenter-cli stop kb-agent` → `start kb-agent`，21:31 起新进程；经 18765：`/api/version`=**2.0.99**、`/api/about` version=**2.0.99**；8 个页面均 200，首页菜单/`v-upload`/`nbTab` 与预览一致。
- **收口（2026-12-29 21:33–21:40，同一铁律）**：
  - 出包：2.0.99 FPK / DMG / Windows ZIP 三包；`mac/KBShell` 重建为内嵌 2.0.99（sha256 `417fde1a2b7ae8c3…`），DMG 打包壳一致性校验通过；最终三包 sha256：FPK `8f242aa6e7456eaa…`、DMG `3052c15045bce603…`、ZIP `76f8b43444494f5f…`；`dist/` 删除 2.0.93 全套包与 sha 文件，只剩 2.0.99 三包 + 用户手册.pdf；删除构建临时 `deploy/.build`、`mac/installer/.build`。
  - 本机桌面版 8765：经应用内自升级 `POST /api/update/check` → `POST /api/update/apply {confirm:true}`（Gitee v2.0.99 发行版），2.0.77 `069712b41` → **2.0.99 `0427d478d`**；升级后 `/api/health` status=ok；`/api/version`、`/api/about` 均 2.0.99；`/`、`/env`、`/extlib`、`/agent-settings?embed=1&page=upload|docs`、`/writing?embed=1`、`/nebula/universe/`、`/?page=settings` 均 200，菜单 10 项一致；证据 `macos-update-result.json`、`macos_update_2099.py`。
  - 镜像/发行版：Gitee `main` 与 `v2.0.99` 推送、GitHub `main`/tag 经 `kb_gh_push.sh` 同步；`kb_release.py` 上传 2.0.99 三包并清理旧发行版 v2.0.93（GitHub release 502440799 / Gitee release 1539497），两站只留 **v2.0.99**；`docs/下载.md` 自动重生为 2.0.99 且 `kb_download_page.py --check` 通过；README/README.en/安装文档同步为 2.0.99 单一旧壳口径（`kb_release.py --check-docs` 通过）。
  - 预览与备份清理：18875/18876/18880/18881 四进程停止、端口无监听；`/private/tmp/kb-preview-2099`（1.0G 数据副本）删除；飞牛 `/tmp` 的旧备份 `kb-backup-2093.tgz`、旧包 `kb-agent_2.0.93_all.fpk`、上传的 2.0.99 FPK 与 update tgz 删除。
  - 备注：飞牛应用中心“应用列表”的版本列仍显示初次安装时的元数据 **2.0.81**（`appcenter-cli install-fpk` 对已安装应用返回 installed 并跳过）；实际运行与代码版本均为 2.0.99（`/api/version`、`config.py`、`kb-agent.env`），该列表字段在升级前 2.0.93 时同样显示 2.0.81。
