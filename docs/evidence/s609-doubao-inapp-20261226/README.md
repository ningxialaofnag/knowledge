# S-609 · 应用内豆包登录与同步（实现与隔离验证）

日期：2026-12-26（Asia/Shanghai）
范围：本机主线 `sync-055`；**本证据只证明实现与隔离验证**，生产升级与真实手机扫码确认见后续发布/现场验证。

## 用户纠偏

用户 2026-12-26 明确否定了「电脑装豆包客户端 + Downloads 外部守护」的方案，要求：

- 用户在知识中枢里登录豆包后同步；
- 同步到哪儿由用户选（知识中枢「对话记录」或指定本机文件夹）；
- 什么时候同步由用户设（仅手动 / 每隔 N 分钟 / 每天固定时间）；
- 软件自己完成，不依赖电脑豆包、不依赖外部守护或 Downloads。

## 本次实现

- 新增 `doubao_sync.py`：
  - 豆包网页登录流程：`/passport/safe/csrf_token` → `/passport/web/get_qrcode` → 轮询 `check_qrconnect` → 确认后收集登录 Cookie；扫码用手机抖音确认（豆包账号通用），不要求电脑装豆包；登录 Cookie 只存在本机 `data/doubao_session.json`（0600），状态/日志/接口都不返回 Cookie。
  - 应用内会话同步：会话列表翻页、批量元数据、单会话消息翻页；首次全量、之后增量；每个会话消息缓存为纯文本，避免把豆包原始结构和大的 `content_block` 写入数据目录。
  - 两个同步目标：`kb`（写入知识中枢对话归档，`data/conversations/`，可在「对话记录」页查看）或 `folder`（写 Markdown 到用户指定的本机文件夹，包括移动硬盘/U盘）；不会把文件夹导出偷偷写进知识库对话记录。
  - 分块：小会话一份 Markdown；大会话历史按月、每月超过 4000 条再按 3000 条分块，首次同步之后的新消息按天分块；切换目标时不会拿旧目录文件清单删新目录里的文件；写入使用同目录临时文件 + `os.replace`。
  - 目标不可用（拔盘、未挂载、无权限、磁盘满）时直接失败并保留已导出文件和每会话缓存，记录失败原因；重试从已有缓存继续。
  - 定时：应用进程内轻量线程，仅当知识中枢运行且已登录时按「仅手动 / 每 N 分钟 / 每天 HH:MM」判断；不新增端口/进程。间隔第一次先记锚点，之后从上次同步时间起算。
  - 路由：`/api/conv/sync/doubao/{status,config,login/start,login/status,login/cancel,logout,now}`；`/api/conv/sync/status` 附带 `doubao_app` 状态供设置页使用；旧 `/api/conv/sync/now` 在已登录时也会在后台顺手启动豆包同步。
- `templates/main.html`：设置 → 对话记录改成应用内登录；显示登录状态、同步目标、同步时间、上次结果和失败原因；「同步设置」弹窗可选知识中枢对话记录 / 本机文件夹（可逐级浏览目录并通过 `/api/dirsync/browse` 选择）以及手动/间隔/每天；移除「选择豆包导出的文件…」旧主入口；旧 `csUploadDoubao` 前端函数已删。
- `conv_import_doubao.py`：`run(..., root=None)` 允许应用内同步直接指定目录；消息时间解析支持 `HH:MM:SS`，之前只到分钟会把同一分钟相同内容的不同消息当重复（13005 条中 77 条被折叠，修后 13005/13005 全部保留）。
- `conv_sync.py`：注册豆包蓝图；状态接口附带 `doubao_app`；一键同步时后台启动豆包同步。
- `app.py`：`__main__` 启动时调用 `doubao_sync.start_scheduler()`（应用内线程）。

## 验证结果

| 项目 | 结果 | 证据 |
|---|---|---|
| 新增 `tests/test_doubao_sync.py` | **67 项全过**：扫码状态机（含在飞请求取消竞态）、Cookie 0600、不泄漏、首次/增量幂等、两种目标、拔盘失败、分块/秒级时间、调度判断、配置校验、路由与界面入口 | `root-tests.txt` |
| 根工程相关回归 | `test_workdir` 43/0、`test_upload_dir_safety_1212` 全过、`test_conv_sync_simplify` 23/0、`test_dirsync` 29/0、`test_conv_auto`/`test_conv_sync_lock`/`test_conv_sources`/`test_conv_dedupe`/`test_paths_env_1212` 全过 | `root-tests.txt` |
| kb-next 全量门禁 | **1476 passed + 180 passed，rc=0**；hv 70s、峰值内存 0.78GB、峰值 CPU 99% | `full-check.txt` |
| 真实登录态隔离实跑（不碰生产） | 18 个会话、首次 **104.7s / 13005 条消息 / 40 个 Markdown / 16,789,779 字节**；第二次 **3.0s / 新增 0 / 更新 0**；峰值内存 0.19GB；归档 18 日文件、**13005 条**（秒级时间戳修复后） | `live-sync-isolated.txt`、`regen-seconds-check.txt` |
| 扫码接口实网探测 | `start_login()` 拿到 `data:image/png` 二维码（长度 3550），轮询状态 `waiting_scan`，取消后 `idle`；**未代替用户用手机确认** | `qr-endpoint-live.txt` |
| 隔离实例界面巡检 | 旧壳设置页 1440x900 / 390x844 / 768x1024 均 **FAIL:0**（仅加载隔离临时数据，无生产改动） | `ui-audit-settings-1440.txt`、`ui-audit-settings-mobile.txt` |

`tests/test_doubao_sync.py` 里的登录用本地假 passport 服务验证状态机（含取消竞态：取消后在飞请求回来仍保持 idle），同步用假豆包 API 验证增量/失败/文件夹等分支；真实 API 的读取用现有本机豆包登录态在 `/tmp` 隔离目录实跑。**真实手机扫码确认**仍是现场验证项，不把它写成已完成。

## 边界

- 本证据采集时未动生产数据/服务/NAS；未删旧 Downloads 守护（用户尚未在应用内完成首次扫码登录，待登录成功后再停旧守护，避免中断）。
- 不提供豆包官方开放 API（个人历史会话并无官方开放 API）；走豆包网页自己的登录态和会话接口，所以浏览器登录态过期时需要重新扫码；此点已在界面与说明中写明。
- 未做真实外部账号以外的验收；未改 Windows 安装包。
