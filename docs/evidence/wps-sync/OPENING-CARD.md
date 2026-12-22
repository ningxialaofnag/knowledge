# WPS 云文档同步 — 开工卡（2026-12-22）

## 1. 当前步骤 / 门禁

WPS 云文档同步：把一次性授权变成知识中枢里一条可持续的同步关系。
用户 2026-12-22 明确要求：在「系统设置」里增加 **WPS同步** 设置项，包含授权入口、
开关、检查间隔、立即同步、上次结果；设置后无需每次人工点，后台自动检查并拉取更新。

## 2. 依据

- 用户 2026-12-22 纠偏：WPS同步 = 系统设置里的固定设置项，不是每次弹授权；授权一次后自动拉取更新。
- 前序 WPS 云文档范围：个人云文档同步到 `sources/workdocs/WPSDCS`，保留目录层级；不做会议纪要、录音转写、语音专项。
- `kb-next/AGENTS.md` 与根 `AGENTS.md` 铁律：同一软件内完成，不另起进程/服务/端口，计划外不做。

## 3. 本步允许范围

1. `kb-next/src/langbot/pkg/product/wps_sync.py`：WPS 授权状态、递归列文件、`drive read-file`
   正文读取、增量清单、后台定时轮询、WPSDCS 落地与同步状态；授权过期/限流时收口并保留进度。
2. `kb-next/src/langbot/pkg/product/web_user/routes_wps.py`：`/api/wps/*` 产品接口，并在
   `register_user_shell` 注册；只有生产 profile 启动进程内守护线程，测试/开发不拉真实个人云盘。
3. `kb-next/src/langbot/templates_user/main.html`：系统设置增加「WPS同步」分节；
   `static_user/ui-v2/settings-wps.js`：状态、授权、开关、间隔、立即同步。
4. `templates/main.html`（生产旧壳）：系统设置增加 WPS同步分节，以现有设置 iframe 方式嵌入新壳
   WPS 面板；`tools/ui/settings_check.py`、`tools/ui/shell_check.py` 的分节数同步更新。
5. `kb-next/gateway/kb_gateway.py`：把 `/api/wps/` 与新设置 JS 路由到产品核心。
6. 测试与证据：`kb-next/tests/product/test_wps_sync.py`、接口/HTML 断言、真实 CLI 只读验证。

## 4. 本步不做

- 不做会议纪要、录音转写、语音专项。
- 不下载 WPS 原始二进制文件（现有 token 下 download-file 需网页登录态）；正文以 Markdown 形式落地。
- 不同步图片、压缩包等不能读取正文的项；在结果中计数，不反复失败刷日志。
- 不改其他设置页签、不做第二个后台、不新增端口/服务。
- 不在生产数据上做破坏性测试。

## 5. 验收方法

- `python -m compileall` / `ruff` 相关文件；新增 pytest（管理器 + 路由 + HTML）。
- 只读真实验证：`kdocs-cli drive list-my-files`、`drive read-file`（docx/xlsx 样本）、`auth status`。
- 用临时数据根做一次小范围同步（WPSDCS 层级、清单、二次运行增量跳过）。
- 界面：`kb-next/scripts/check.sh`、`tools/ui/matrix.py`（设置分节逐项）、
  `tools/ui/audit.py`、旧壳 `tools/ui/settings_check.py`；末行 `FAIL: 0` / 0 问题。
- 生产切换前后核对 `kb-next`、`kb-next-gw`、`kb-app-legacy` health 与版本。

## 6. 计划外 / 待确认

- WPS 授权有效期约一年，到期/被撤销后必须重新在设置页授权一次；没有查到自动续期协议。
- 用户 2026-12-22 明确要求“设置需你自己去设置，设置完自动拉”；生产已切换：kb-next、kb-next-gw、kb-app-legacy；首轮同步在后台进行。
