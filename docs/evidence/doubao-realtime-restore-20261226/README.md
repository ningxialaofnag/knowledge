# 豆包实时同步恢复与来源修正（2026-12-26 12:20）

## 先纠正上一轮的错误说法

上一轮说「豆包只能导出 Markdown、不能实时同步」是错的。本机原本就有一套已经在跑的实时同步，
只是它把上传地址写死成旧 NAS，且没有接进当前知识中枢的设置和状态里。

## 现场查到的既有链路

- launchd 任务 `com.kevin.doubaosync` 常驻运行：
  `~/.local/bin/node ~/Downloads/doubao/tools/sync.mjs --daemon --interval 60`。
- 它用豆包电脑端登录后的 Cookie（`~/Downloads/doubao/state/cookie.txt`，0600；本证据不复制 Cookie）
  调用 `https://www.doubao.com/im/...` 的会话列表、批量会话、单会话消息接口，每 60 秒增量拉取。
  不是读取本机聊天数据库，也不是等用户导出。
- 会话与消息缓存在 `state/msgs/`（18 个会话、约 143 MB），按会话渲染为 Markdown 放在
  `out/豆包记录/老方（抖音）/`（61 个文件）。
- 旧链路每 60 秒把变化的 Markdown POST 到 `旧 NAS 的 8765 端口（私网地址不写入仓库）/api/upload`，
  `folder=对话/豆包`。旧 NAS 离线后，`logs/sync.log` 连续出现「补传失败」，
  `state.json` 里 `pending_upload` 有 3 个；但拉取本身仍在继续。

## 本轮改动

1. 把同步守护的上传地址改为可覆盖，默认本机：
   `const NAS = (process.env.KB_HUB || 'http://127.0.0.1:8765').replace(/\/$/, '');`
   （原值 `旧 NAS 的 8765 端口（私网地址不写入仓库）`）。重启 launchd 任务。
2. 12:19:35 守护日志显示 3 个欠传文件补传成功、错误 0，并拉起本机入库。
3. 其余 58 个历史实时导出文件用同一个 `/api/upload`（`folder=对话/豆包`）补传到本机，
   61 个文件全部到本机；`state.pending_upload` 清零。
4. 修 `conv_import_doubao.find_files()`：实时守护按会话标题命名，61 个文件里只有 44 个
   名字含「豆包」，旧逻辑漏 17 个。现在文件名不含「豆包」的 md，只要开头含
   `会话 ID: 数字` 也识别；`conv_sync._count_doubao()` 同步改为统计真正可解析的对话文件。
   回归 `tests/test_conv_sources.py` ALL PASS；`tests/test_conv_sync_simplify.py` 19/0。
5. 在 `data/conv_sync.json` 将 `doubao.dir` 指到 `/Users/kevin/知识库文档/对话/豆包`
   （本机数据目录，不在 git 中）。
6. 12:23 已通过 `/api/conv/sync/run` 对已到工作目录的 21 个文件做一次归档导入：
   新增 **7,136 条消息、覆盖 281 天**（后续文件到齐还需再导入；总规模 12,998 条）。

## 真实数据规模（实测）

61 个实时导出 md 全部可解析：**18 个会话、12,998 条消息、64 天**。
旧规则只扫到 7 个文件（尚未搬完时）/ 最终也只能扫到 44 个命名含豆包的，
因此「已同步」≠「全进对话记录」。

## 尚未完成 / 不写成已验收

- 61 个文件已上传到本机，后台入库正在处理；本轮结束时仍有 30 个在收件箱，
  不能写「已全部入库」。后续需等索引稳定后再核对文档数与检索。
- 对话归档已先导入 7,136 条（21 个文件）；余下文件到工作目录后需再跑一次
  `conv_import_doubao.py` 才能全部写进「对话记录」页；此时还不能声称 12,998 条全部已刷新。
- 豆包登录态：`cookie-meta.json` 显示 sessionid 约到 2027-01-04，守护会在不足 7 天时尝试
  从本机 CDP（9222/9333）刷新；CDP 不在时需按 `tools/reauth.sh` 扫码。失效时会通知并停止上传。
- 实时链路目前仍依赖 `~/Downloads/doubao` 这套既有目录和 launchd 任务，尚未搬进知识中枢源码/安装包；
  正式收口前不能把它当成安装包自带能力。

## WorkBuddy 的核查进度

- 当前知识中枢的「WorkBuddy / 巴比」来源读的是旧本机目录 `~/.workbuddy/projects/*.jsonl`
  （已有 4 个会话文件、33 条消息），不登录、不访问云端。
- 这台 Mac 新装的 **WorkBuddy AI 5.13.4** 使用 `~/.workbuddy-ai`；其 `workbuddy.db` 的
  `sessions` 表目前 0 行、`projects/` 为空，未发现可读会话文件。
- 因此**不能**说新版 WorkBuddy 已实时同步，也**不能**说它只在本机；它是否走云端、要从哪个接口或
  本地缓存取会话，还需继续查。旧目录同步与新版本能力分开写，不能简单合并。
