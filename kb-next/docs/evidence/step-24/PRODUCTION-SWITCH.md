# 文档管理生产切换与远程入口（2026-12-21 23:35）

> 2026-12-21 23:55 按用户最新要求，上传文章已从文章管理拆出为第三个独立入口（文章管理 / 目录管理 / 上传文章）；本文是 23:35 的生产切换记录，最新布局与验收见同目录 `THREE-ENTRIES.md`。

## 用户批准

- 2026-12-21 23:05 左右：用户说「你先做完。做完的话，明天我到单位用手机登录传一下文件，对不对？传一下文件试一试就知道了。」这是对生产切换与远程手机上传验收的明确批准。
- 批准范围：备份 → 接入远程入口 → 生产切换 → 本地/远程验证 → 失败回退旧站；版本、FPK、镜像不动。
- 铁律复核：这次只做文档管理当前批准范围，不改旧站其他页面，不加新进程/端口，不换架构，不推镜像、不打正式包；保留旧站文档管理回退。

## 备份

- 目录：`backups/kb-next-docs-switch-20261221-2307/`
- 内容：
  - `files/kb_gateway.py`（切换前网关）
  - `files/new_main.html`、`files/new_docs.css`（切换前新壳文档页）
  - `files/legacy_main.html`（切换前旧站模板）
  - `systemd/`（四个服务单元）
  - `data/langbot.db`（SQLite backup，45 MB）、`data/unlisted.json`、`data/config/system.json`
  - `state-before.txt`（切换前服务/PID/监听/版本快照）

## 生产改动

1. 新壳 `main.html` 的 `api()` 与上传 XHR 加 `X-KB-Shell: 1` 头；`docs.css` 链接加版本号，避免旧 CSS 缓存。
2. `kb_gateway.py` 增加 `is_shell_docs_api(path, shell)`：只把带 `X-KB-Shell: 1` 的 `/api/fs/*`、`/api/docs/*`、`/api/agentroots*`、`/api/dirsync*`、`/api/ingest/progress`、`/api/reprocess` 交给新产品。旧站设置页上传、目录同步等不带标记，继续走旧站。
3. 网关静态入口补 `/static/ui-v2/docs.css`、`/static/ui-v2/agent-round2.css`；前者让新文档页拿到新样式，后者修复远程旧站智能写作页缺样式。
4. 旧站 `templates/main.html` 只改「文档管理」页：`#docsFrame` 用 `/agent-settings?embed=1&page=docs` 加载新壳页；旧文件管理器保留在 DOM 里并隐藏，其余菜单/页面不动。
5. 生产验证中修掉两个手机端 UI 问题：
   - 文章表在列隐藏后右侧留空：文章表改用自动列宽，平板宽度允许名称/路径换行；嵌入模式把省出的高度给列表。
   - 手机上传进度面板（z-index 999）盖住删除确认弹窗（z-index 200）：弹窗遮罩提到 1200（S-445）。
6. 重启：`kb-next`（含新接口）、`kb-next-gw`、`kb-app-legacy`；`kb-api` 未改。`kb-next`、`kb-next-gw`、`kb-app-legacy`、`kb-api` 均 active，App Center `running`。

## 生产验证

- 路由实测（LAN 网关，无内部地址写死）：
  - `/api/fs/all?limit=1`：带标记 200，无标记旧站 404；
  - `/api/agentroots`：带标记 200，无标记旧站 404；
  - `/api/fs/queue`：带标记返回新壳 `direct=true`，无标记返回旧站 `ingesting=false`；
  - 旧站 `?page=docs` 生成的 iframe 为 `/agent-settings?embed=1&page=docs`，旧 `.fs-wrap` 不可见。
- 新壳页面（生产 core，`KB_WEB_BASE=127.0.0.1:8765`）：`docs_check.py` **47 项 ok，DOCS: OK**；`audit.py --pages docs` **17 档全 ok，FAIL: 0**。见 `docs-check.txt`、`ui-audit-docs.txt`。
- 旧站其他页面（LAN，dash/settings/wiki/agent/eval）：均进入对应视图，控制台 0 错误。
- 远程真实手机视口（390×844，登录飞牛远程域名后）：旧站菜单 →「文档管理」；新壳页面加载 2 个分区、6,800+ 篇文章；新建唯一测试目录 → 设为上传目标 → 选择真实 `.md` 文件上传 → 文章行出现且磁盘文件存在 → 删除文章（文件移除）成功；清理后磁盘无测试文件/目录，`data/unlisted.json` 无测试条目。原始输出见 `remote-upload-e2e.txt`。
- 远程页面控制台偶尔出现一条来自飞牛桌面自身资源 `assets/index-ChoLSUiy.js` 的 `验签失败` 日志（位置已确认是飞牛脚本，不是知识中枢页面）；同一页面在另一次远程加载 0 条错误，文档上传/删除不受影响。
- 截图：`docs/screenshots/docs-prod-20261221-iframe-desktop.jpg`（生产旧站 for 文档管理菜单内嵌新壳页）、`docs/screenshots/docs-prod-20261221-remote-mobile.jpg`（远程手机视口）。

## 边界与回退

- 当前生产版本仍为 **1.1.0**；本步未升版、未打 FPK、未推镜像；等用户明天手机验收后再决定版本收口。
- 解析/OCR/向量入库/知识编译仍由旧维护 worker；文章管理只做添加/删除/重命名/下架恢复/来源查看，不编辑正文。
- 最小回退（旧站文档管理入口恢复旧文件管理器，新壳接口不再被旧站调用）：
    1. `cp -a backups/kb-next-docs-switch-20261221-2307/files/legacy_main.html templates/main.html`
    2. `cp -a backups/kb-next-docs-switch-20261221-2307/files/kb_gateway.py kb-next/gateway/kb_gateway.py`
    3. `sudo -n systemctl restart kb-next-gw kb-app-legacy`
  - 如果需要连新壳侧源码也回到切换前：再恢复 `files/new_main.html` 到 `kb-next/src/langbot/templates_user/main.html`、`files/new_docs.css` 到 `kb-next/src/langbot/static_user/ui-v2/docs.css`，然后重启 `kb-next`。
  - SQLite 备份在 `data/langbot.db`；本步没有改表结构，默认不动数据库。
