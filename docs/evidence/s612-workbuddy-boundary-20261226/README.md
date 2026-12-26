# S-612 · WorkBuddy 跨电脑/手机同步机制查证与边界修正

日期：2026-12-26（Asia/Shanghai）

## 用户问题

用户问：WorkBuddy 可能有很多客户端、很多服务端，手机端只有一个，聊天记录该怎么同步？
不能只在知识中枢里找本机文件。

## 官方资料查证结论

- WorkBuddy 是腾讯的 AI 工作台，有 Windows、macOS、Linux 桌面端和 iOS/Android/小程序。
  官方把任务分为**云电脑任务**（云端运行、可跨设备共享）和**这台电脑任务**（本地运行，
  记录留在本机）。手机可以查看云电脑任务，也可以连接某台已授权的电脑查看/继续它的任务，
  但不是所有电脑的完整档案库。
  - <https://www.workbuddy.cn/docs/workbuddyapp/features/Multidevice>
  - <https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Cloud-Computer>
- 官方 FAQ「如何迁移 WorkBuddy 数据」：同账号换电脑走「设置 → 数据与安全 →
  电脑数据迁移 → 选择旧电脑 → 全部导入」；前提是两台电脑同账号、旧电脑开机且 WorkBuddy
  打开，并允许移动设备远程连接。旧电脑已不可用时，旧电脑上的本地任务**无法找回**，
  只能查看云端任务和云端记忆。
  <https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/FAQ>
- 官方开放平台有 OAuth 2.1 / Open API，但第三方应用需审核；公开 Scope 里
  `user.task.readable` 是云端任务，`user.localassistant.readable` 是本地助理（远程任务）
  的统一会话，并没有“读取所有电脑普通本地任务”的接口。
  <https://open.workbuddy.cn/docs/third-party-app>、<https://open.workbuddy.cn/docs/openapi>
- 社区实践指出当前桌面端正文主要在 `projects/<工作区>/<uuid>.jsonl`，SQLite 主要是会话
  标题/列表等元数据；社区资料只作本地实现参考，不当作腾讯官方 schema 承诺。
  <https://github.com/iroha3/backup-workbuddy>

## 本机核对

- 当前 `~/.workbuddy/projects` 有 **4** 个 `.jsonl`，`~/.workbuddy-ai` 没有 `.jsonl`。
- 知识中枢的 WorkBuddy 来源实际读取 `.workbuddy/projects/*/*.jsonl` 正文，不是只读
  `workbuddy.db`；旧 md 导出仍在旧目录时也会兼容读取。
- 干跑 `wb_conv_export.py --dry`：4 个会话文件、4 个有消息的会话、**33 条消息**、
  已入库/新增 0 条（证明当前本机内容已导入）。
- 结论：当前实现是“**这台电脑的 WorkBuddy 记录**”，不是账号级全量同步。

## 本轮修法（2.0.19）

- `templates/main.html`：
  - 对话记录同步页把卡片标题改为「WorkBuddy（这台电脑）」；
  - 文案明确只找到“这台电脑上”的会话，其他电脑和手机云端的记录不会自动出现；
  - 加官方迁移指引：「设置 → 数据与安全 → 电脑数据迁移」导入这台电脑后，再回来点
    「立即同步全部」；手机上的云电脑任务不在这份本机记录里。
- `conv_sync.py`：WorkBuddy 来源的 `desc/steps/help` 同步上述边界，不再笼统宣称
  “WorkBuddy 会自动同步”。
- `tests/test_conv_sync_simplify.py`：新增 5 条断言，共 **31/0**。

## 未做 / 不能承诺

- 未新增 WorkBuddy 登录、抓私有接口、复制 `.workbuddy` 登录态或浏览器自动化。
- 官方 Open API 只覆盖云电脑任务/本地助理，且需要平台审核；未把它包装成“登录即同步全部”。
- 其他电脑的旧本地记录需要那台电脑仍可用时用官方迁移搬到本机；旧电脑已不可用则无法保证找回。

## 验证

见 [verification.txt](verification.txt)：本机 JSONL 计数、干跑结果、`test_conv_sync_simplify.py`
31/0。
