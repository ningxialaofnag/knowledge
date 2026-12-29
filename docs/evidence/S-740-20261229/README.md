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

## 未做 / 边界

- **飞牛仍为 2.0.93，未覆盖、未重启、未删数据**；等用户明确同意后再部署。
- 未启动本机预览实例、未跑浏览器 `tools/ui/audit.py` / `shell_check.py` UI 审计（上一条命令被用户取消；等用户同意后在隔离端口用旧壳跑）。
- 未推送 Gitee/GitHub，未打安装包。
