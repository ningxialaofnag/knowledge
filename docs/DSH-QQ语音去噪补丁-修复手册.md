# DSH QQ 语音消息去噪补丁 · 修复手册

适用症状：DSH 对话窗口里收到 QQ 语音时，正文前出现 `[voice]` 前缀，正文末尾带
`<dsh_im_files>{...}</dsh_im_files>` 附件 JSON 清单。普通文字、图片、文件消息不应受影响。

> 这份手册是为了让以后任意一个对话窗口都能找到并重做同样的修复。
> 脚本、原文备份、安装说明的完整原件在：
> `~/Documents/DSH-QQ语音去噪补丁/`（换机时 Documents 会跟着迁移）。

## 根因（2026-12-26，`@xmanrui/dsh-im` 5.16.0）

插件有两处写死、没有开关：

1. `src/channels/qq/qq-bridge.mjs` 的 `qqInboundMessage()` 给语音转写加 `[voice] ` 前缀；
2. `qqAttachmentSources()` 只跳过「无下载地址且带转写」的语音。QQ 语音带下载地址，
   仍被当普通附件落盘，harness 随后在正文末尾追加 `<dsh_im_files>` 清单。

真正运行时加载的是打包产物 `lib/index.js`，所以源码和打包文件**两处都必须改**。
插件升级/重装会把 `node_modules/@xmanrui/dsh-im` 整包换回 npm 原文；这是补丁反复丢失的原因。

## 现在的修复方式

- 已装好的补丁与看护：`~/Documents/DSH-QQ语音去噪补丁/`
  - `im_voice_guard.py`：补丁 + 看护（`--check` 只看状态，默认 `--apply`）
  - `install.sh`：把脚本放到 Application Support、注册 LaunchAgent 并立即应用
  - `verify.mjs`：源码 7 项 + 运行时压缩包 7 项的本地函数验收
  - `README.md`：完整原因、时间线、验收记录
  - `backups/20261226-dsh-im-5.16.0-original/`：打补丁前的原文
- macOS 看护 `com.kevin.dsh-im-voice-guard` 每 15 秒检查一次，被还原自动重打；
  `needs_attention` 表示上游代码结构变了，**不乱改**，需要按新版代码更新匹配规则。
- 看护同时确认“源码保留跳过语音附件分支 + `lib/index.js` 语音区唯一无条件跳过”，
  不是只看 `[voice]` 消失。

## 出问题时的检查顺序

```bash
# 1) 看 latest 状态（macOS 路径）
cat "$HOME/Library/Application Support/dsh-guardian/im-voice-guard/status.json"

# 2) 看护 --check
/usr/bin/python3 \
  "$HOME/Library/Application Support/dsh-guardian/im-voice-guard/im_voice_guard.py" --check

# 3) 跑功能验证（应输出 ALL VOICE-CLEAN CHECKS PASSED）
ELECTRON_RUN_AS_NODE=1 "$DSH_NODE_EXECUTABLE" \
  "$HOME/Documents/DSH-QQ语音去噪补丁/verify.mjs"

# 4) 看 launchd 是否在岗
launchctl list | grep com.kevin.dsh-im-voice-guard
```

- 新机器、重装、`~/Library` 被清理后：执行 `bash "$HOME/Documents/DSH-QQ语音去噪补丁/install.sh"`。
- 插件升级后：看护会自动重打并请求 HMR 重新装配；若没生效，去 DSH 插件页把
  `@xmanrui/dsh-im` 停用再启用，或直接重启 DSH。**不要重新 npm 安装插件**（会再次覆盖）。
- 若 `state=needs_attention`：说明上游 `qq-bridge.mjs` 结构变了。先读新版源码和
  `im_voice_guard.py` 的匹配规则，改规则、补回归再应用；不要拿旧正则硬套。
- 若状态是 `ok`、但对话里仍见 `[voice]`：先确认当前 DSH 进程是否真的重新加载了模块
  （停用再启用插件/重启），再看插件目录里的 `src` 与 `lib/index.js` 是否都已改。

## 验证记录

真实 QQ 语音端到端验收（2026-12-26 23:43:54）：会话日志 `user/message` 只有 1 个 35 字
`text` 块，无 `[voice]` 前缀、无 `<dsh_im_files>` 清单，QQ 入站目录没有新增 `.amr`。
证据：`docs/evidence/qq-voice-clean-20261226/README.md` 与同目录 `realtime-e2e-20261226.txt`。
问题台账：`docs/ISSUES.md` 的 **S-636**。

## 2026-12-29 再次恢复记录

2026-12-29 18:50 用户反馈 `[voice]` 前缀和 `<dsh_im_files>` 清单又出现了。排查发现：

- 插件仍是 `@xmanrui/dsh-im` 5.16.0，但 `src/channels/qq/qq-bridge.mjs` 与 `lib/index.js`
  都已是 npm 原文（`[voice]` 前缀回来、带 URL 的语音重新被当附件落盘）。
- `~/Documents/DSH-QQ语音去噪补丁/` 目录还在但被清空（12-27 22:06）；
  `~/Library/Application Support/dsh-guardian/im-voice-guard/`、
  LaunchAgent `com.kevin.dsh-im-voice-guard` 都已不在 —— 看护也丢了，所以没人自动重打。
- 唯一残留是 `cordis.patch.yml` 末尾那次旧的 `# dsh-im-voice-guard reload:` 注释。

处理：按本手册原方案重新生成 `~/Documents/DSH-QQ语音去噪补丁/` 下的
`im_voice_guard.py`、`install.sh`、`verify.mjs`、`README.md`，执行 `install.sh`
（打补丁 + 改写 reload 注释触发插件热重载 + 重新注册 15 秒 LaunchAgent）。
结果：`state=ok, version=5.16.0`（18:54:09 看护已自动巡检一次仍 ok），
`verify.mjs` 源码 7/7 + 运行时 lib 7/7 全过（`ALL VOICE-CLEAN CHECKS PASSED`）。
证据：`docs/evidence/qq-voice-clean-20261229/README.md`。

> 教训：这个看护是装在 `~/Documents` 与 `~/Library` 里的，不在 git 仓库里；
> 任何「清理旧文件/临时文件」动作都不要动 `~/Documents/DSH-QQ语音去噪补丁/`、`~/Library/Application Support/dsh-guardian/` 和 `~/Library/LaunchAgents/com.kevin.dsh-im-voice-guard.plist`。

## 这次修法的可复用要点

1. 先找真正被运行时加载的产物（这里是 `lib/index.js`），不要只改源码；
2. 先做函数级正反例（语音、去重、语音+文字、audio/silk、语音+图片、普通文字、普通文件）；
3. 再加一个「被覆盖后自动回补」的看护，并让它拒绝改不认识的代码结构；
4. 最后必须用一条**真实 QQ 语音**核对会话日志，而不是只跑单元测试。
