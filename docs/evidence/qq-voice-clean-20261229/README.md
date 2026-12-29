# QQ 语音去噪补丁再次恢复（2026-12-29 18:50–18:55）

## 用户反馈

QQ 语音消息在 DSH 对话窗口又显示成 `[voice] 转写文字`，正文后还带
`<dsh_im_files>{...}</dsh_im_files>` 英文附件清单；用户记得上次修的时候往系统里写过文件，
要求再修掉，只显示「我说啥出来啥」的纯文字。

## 排查发现

- 插件版本仍是 `@xmanrui/dsh-im` 5.16.0，但：
  - `src/channels/qq/qq-bridge.mjs` 第 277 行回到 `if (!url && voiceTranscript(attachment)) continue;`，
    第 349 行回到 `[voice] ` 前缀拼接；
  - `lib/index.js` 第 602 行回到 `if(!i&&Pj(e))continue;`，第 603 行回到 `A.map(s=>`[voice] ${s}`)`。
  → npm 整包重装/还原覆盖了 12-26 的补丁。
- 12-26 建立的看护全部丢失：`~/Documents/DSH-QQ语音去噪补丁/` 为空目录（mtime 12-27 22:06），
  `~/Library/Application Support/dsh-guardian/` 不存在，`launchctl list` 里没有
  `com.kevin.dsh-im-voice-guard`，`~/Library/LaunchAgents/` 也没有对应 plist。
  唯一残留是 `~/.dsh/profiles/desktop/cordis.patch.yml` 末尾的旧 reload 注释
  （`1798299509422239000`，对应 12-27 凌晨那次运行）。
- 因为看护也丢了，补丁被还原后没有任何东西把它打回去，所以症状重新出现。

## 处理

按 `docs/DSH-QQ语音去噪补丁-修复手册.md` 原方案重新生成文件并安装：

- `~/Documents/DSH-QQ语音去噪补丁/im_voice_guard.py`：补丁 + 看护（源码与 lib 各两条替换规则；
  打补丁前备份到 `~/Library/Application Support/dsh-guardian/im-voice-guard/backups/`；
  写后 `node --check`，失败回滚；成功后改写 `cordis.patch.yml` 的 reload 注释触发热重载；
  代码结构认不出时记 `needs_attention` 不乱改）。
- `install.sh`：先 `--apply`，再注册 LaunchAgent `com.kevin.dsh-im-voice-guard`
  （`/usr/bin/python3 … --apply`，`StartInterval=15`，`RunAtLoad=true`）。
- `verify.mjs`：直接调源码导出的 `qqInboundMessage()` 跑 7 类用例；同时从 `lib/index.js`
  提取压缩后的 `Mde`/`Mj` 两个函数、用同样的桩跑对照 7 类用例，并检查两份文件都不含 `[voice]`。
- `README.md`：根因、补丁位置、安装/恢复步骤、历史。

## 实测结果（18:53–18:54）

- `install.sh` 输出：`state=ok, version=5.16.0, source_patched=true, lib_patched=true,
  detail="patched qq-bridge.mjs,index.js; reload comment updated"`。
- `launchctl list | grep voice-guard`：`65075  0  com.kevin.dsh-im-voice-guard`。
- `im_voice_guard.py --check`：`state=ok, source=patched, lib=patched`。
- `verify.mjs`：源码 7/7、lib 7/7，`ALL VOICE-CLEAN CHECKS PASSED`；其中语音+图片保留图片、
  无转写 audio 与普通文件仍落盘、纯文字不变。
- 看护定时器复查：`status.json` 在 18:54:09 被自动刷新为 `state=ok`（`guard.log` 仅 18:53
  两条打补丁记录，之后无新 patch），说明 15 秒巡检在岗且幂等，没有重复改文件。
- 配置末尾 reload 注释更新为 `# dsh-im-voice-guard reload: 1798541618943738000`。

## 待确认

- 热重载后需要一条新的真实 QQ 语音做端到端确认（消息只含转写纯文本、无 `[voice]`、
  无 `<dsh_im_files>`、`.dsh-im/inbound/` 不再新增 `.amr`）。若下一条语音仍有标签，
  在 DSH 插件页把 `@xmanrui/dsh-im` 停用再启用，或重启 DSH 桌面 App 即可加载已改好的模块。
- 本轮不改知识中枢产品代码、不升版本；只改本机 DSH 插件文件与用户级看护。
