# QQ 语音去噪补丁恢复并加看护（2026-12-26 23:16–23:18）

## 用户反馈

2026-12-26 23:04 用户用 QQ 语音再次反馈：DSH 对话窗口里仍然出现 `[voice]` 前缀，
以及正文后面的 `<dsh_im_files>{...}</dsh_im_files>` 附件 JSON 清单；要求彻底去掉，
并说明此前已经去掉过一次，换机后又出现，希望这次能永久保留、换机也能带走。

（这一条是 DSH 窗口内用户消息的显示问题，与 QQ 投递内容 `replyContents` 三个开关无关；
后者已在 23:00 的文档提交里关掉。）

## 根因

- 插件 `@xmanrui/dsh-im` 5.16.0 里写死了两处，没有开关：
  - `src/channels/qq/qq-bridge.mjs::qqInboundMessage()` 给语音转写拼上 `[voice] ` 前缀；
  - `qqAttachmentSources()` 只跳过「无下载地址且带转写」的语音；QQ 语音带下载地址，
    仍被当成普通文件落盘，harness 随后在正文末尾追加 `<dsh_im_files>` 附件清单。
    真正运行时加载的是打包产物 `lib/index.js`，两处都必须同步改。
- 2026-12-24 曾在 5.14.1 上打过同样的补丁（记录在 `~/wenya/.qq-wenyan/patches/20261224-qq-voice-clean.md`），
  当时只改文件、没有看护。2026-12-26 21:14 插件管理器把插件升到 5.16.0，npm 整包替换文件，
  补丁被覆盖。
- 更早那台机器安装过旧 QQ 插件的 launchd 看护，但这次换机 `~/restore.sh` 用了
  `--exclude=Library`，看护和 LaunchAgent 都没迁过来，所以没有自动补回。

## 修法

1. 按 5.16.0 重新打补丁（`src/channels/qq/qq-bridge.mjs` 与 `lib/index.js` 同步）：
   带转写的语音不再当附件落盘；转写正文不再加 `[voice] `。
2. 新增 launchd 看护 `com.kevin.dsh-im-voice-guard`（每 15 秒 `--apply` 一次，`RunAtLoad`）：
   发现 `[voice]` 被还原就自动重打；代码结构变样时不乱改，状态置 `needs_attention` 并记日志。
   看护不绑版本号，只看当前代码结构是否还能识别。
3. 补丁与看护安装包放在 `~/Documents/DSH-QQ语音去噪补丁/`（Documents 会随换机迁移）：
   `im_voice_guard.py`（补丁+看护）、`install.sh`（装 launchd）、`verify.mjs`（功能验证）、
   `README.md`、`backups/20261226-dsh-im-5.16.0-original/`（原文备份）。
4. 重新加载：停用再启用 `@xmanrui/dsh-im`（或重启 DSH），让运行中的进程加载补丁后的模块。

## 证据

- `verify-output.txt`：2026-12-26 23:18:46 重新运行 `verify.mjs`，输出
  `ALL VOICE-CLEAN CHECKS PASSED`，覆盖 7 类：纯语音（content=转写、images=[]、files=[]）、
  转写与 content 重复去重、语音+文字、audio/silk、语音+图片（图片保留、files=0）、
  普通文字不变、普通文件仍落盘。随后 `im_voice_guard.py --check`：`state=ok`、
  `version=5.16.0`、`at=2026-12-26 23:18:31`、源码与 lib 均无 `[voice]`。
- `guard-log.txt`：`2026-12-26 23:16:23 / 23:16:55 / 23:16:57 patched dsh-im 5.16.0 -> patched`，
  证明看护确实触发过并在文件被还原后重新打上。
- `status-20261226-2318.json`：看护最近一次写盘的状态快照。
- launchd 任务 `com.kevin.dsh-im-voice-guard`：plist 在
  `~/Library/LaunchAgents/com.kevin.dsh-im-voice-guard.plist`，
  `ProgramArguments = [/usr/bin/python3, .../im_voice_guard.py, --apply]`，
  `StartInterval = 15`，`RunAtLoad = true`；运行副本与状态目录在
  `~/Library/Application Support/dsh-guardian/im-voice-guard/`。
- 2026-12-26 23:18 前最近一条 QQ 语音入站在 23:09:16（`/Users/kevin/知识中枢/.dsh-im/inbound/20261226-230916-7Nv2vR/`）。
  本地验证覆盖的是插件 `qqInboundMessage()` 的实际导出函数与 `lib/index.js` 的补丁标记。

## 真实 QQ 语音端到端验收（2026-12-26 23:43:54，通过）

用户 23:43:54 发来真实 QQ 语音：
「好，我现在发一条语音信息。现在就是语音发过去的，应该它自己会转成文字。」

- 23:43:54.505 QQ 机器人状态里该发送者的作者时间更新；23:43:54.510 DSH 入站事件时间；
  这条消息在 23:45:13 作为下一轮用户输入进入当前会话。
- 会话日志的 `user/message` 只有 1 个 `text` 块，共 35 个字符，内容就是上面的纯转写；
  没有 `[voice]` 前缀，没有 `<dsh_im_files>` 附件清单，也没有其它附件内容。
- `.dsh-im/inbound/` 仍只有补丁前那 3 个 `.amr` 目录，没有新增语音落盘；符合预期：
  带转写的语音附件不再当普通文件保存。
- 23:46:37 看护状态 `state=ok / version=5.16.0`；`guard.log` 在 23:38:29 自动重载后无新 patch 记录，
  说明不是靠临时重打补丁才生效。

结论：真实 QQ 语音在 DSH 对话中已经只显示转写文字，去前缀和去附件清单两项均在实际消息上通过。
原始记录见同目录 `realtime-e2e-20261226.txt`。

## 边界与仍待

- 本轮未改知识中枢产品代码、未升版本、未发版、未动生产 8765–8768 服务；只改
  `@xmanrui/dsh-im` 5.16.0 的 node_modules 文件（2 个）并安装用户级 launchd 看护。
- 仓库内只补 `.gitignore` 忽略 `.dsh-im/`（QQ 入站附件运行目录，不入库）、本证据目录和
  交接/台账记录。
- 换电脑后 `~/Library` 不会随迁移过来：Documents 里这个补丁文件夹在，执行
  `bash "$HOME/Documents/DSH-QQ语音去噪补丁/install.sh"` 即可恢复看护。
- 插件今后升级若被看护自动补回，需要把 `@xmanrui/dsh-im` 停用再启用（或重启 DSH）
  让进程加载新模块；若状态是 `needs_attention`，需按新版本代码更新匹配规则。
- `.dsh` 目录受 DSH `dsh-permission-rules` 保护，本轮没有通过 shell 直接访问该目录做校验；
  所有校验通过 `verify.mjs` 调用插件导出函数和看护 `--check` 完成。
