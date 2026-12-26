# S-619 查证：WorkBuddy 的本地会话与云端数据边界

查证时间：2026-12-26 15:20–15:22（本机只读检查；未改 WorkBuddy、NAS 或知识中枢配置）。

## 结论

1. **WorkBuddy 有两种任务位置，不按账号自动合并。**
   - 「这台电脑」的本地任务保存在执行任务的那台电脑上。本机 WorkBuddy 5.13.2 的会话正文在 `~/.workbuddy/projects/*/*.jsonl`，标题/状态等元数据在 `~/.workbuddy/workbuddy.db`。
   - 「云电脑（BETA）」的云端任务在腾讯云端沙箱执行，官方说明为「可跨设备共享」。
2. **本地任务不是自动云备份。** 官方 FAQ 的「换电脑」流程要求两台电脑都在线、登录同一账号，再在新电脑走「设置 → 数据与安全 → 电脑数据迁移」选旧电脑「全部导入」。FAQ 同时写明：**旧电脑已无法使用时，旧电脑上的本地任务无法找回，只能在新电脑登录旧账号查看云端任务和云端记忆。**
3. **云端确实可能有记录，但仅指云端任务及云端记忆，不等于所有历史聊天。** 手机端的「云端工作」也是云端沙箱；手机「连接电脑」模式或不连云的桌面端本地任务不会因此自动上云。默认模型调用会把输入/输出送到云端处理，不等于这些内容成为可换机恢复的云端历史。
4. **NAS 上的本地任务在云端通常没有完整副本。** 若 NAS 当初跑的是 WorkBuddy 本地任务，只有 NAS 本机数据、之前主动做过的迁移、或另存的导出才含这些正文；云电脑任务则随同一账号登录后可见（前提是 NAS 上确实创建过云端任务）。NAS 已坏且在海南、当前 SSH 连接超时，本次无法读取其本机目录，不能确认有没有旧导出；也未能验证它当初用的是本地还是云端模式。
5. **知识中枢 2.0.23 的 WorkBuddy 同步只覆盖这台 Mac 有本地正文的会话。**
   - `wb_conv_export.py` 扫 `wb_homes()` 下的 `projects/*/*.jsonl`，不读取 `transport='cloud'` 的云端会话正文。
   - 本机 `~/.workbuddy/workbuddy.db` 现有 **7 条 sessions：6 条 local、1 条 cloud**；`transport=cloud / conversation_origin=workbuddy-app` 的那条没有本机 `.jsonl`。
   - 5 条 local 会话有 `.jsonl`；另外 1 条 local 无正文文件。`~/.workbuddy-ai` 现有 0 条会话。
   - 当前导出状态（`data/wb_conv_state.json`，15:21:11）：**5 个文件 / 5 个会话 / 35 条消息**入库；不是账号级全量。

## 官方依据

- [云电脑](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Cloud-Computer)：WorkBuddy 提供「云电脑（BETA）」（云端运行、可跨设备共享）和「这台电脑」（本地运行）；云端产物没有本地文件夹。
- [常见问题 → 如何迁移 WorkBuddy 数据](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/FAQ#如何迁移-workbuddy-数据换电脑换账号)：同账号换电脑需旧电脑保持开机且 WorkBuddy 打开；旧电脑不可用时本地任务无法找回，只能查看云端任务和云端记忆。
- [移动端快速开始](https://www.workbuddy.cn/docs/workbuddyapp/Quickstart)：默认「云端工作」，或「连接电脑」；连接电脑要求桌面端运行且同一账号登录。
- [多端协同（连接电脑）](https://www.workbuddy.cn/docs/workbuddyapp/features/Multidevice)：手机连接电脑只是远程控制台，对话内容与任务记录用于在移动端展示桌面端执行状态与历史。
- [记忆](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Memory)：每晚从会话提取记忆；官方 FAQ 写明云端记忆随账号同步，登录即可用。
- 旁证（腾讯云开发者社区，非官方文档）：[装完电脑版发现任务 0？多端协同 5 个坑](https://cloud.tencent.com.cn/developer/article/2759800)：桌面端本地任务默认不上传云端，手机云端工作与电脑本地任务分处两地。

## 本机只读查询口径

- 查询 `~/.workbuddy/workbuddy.db` 和 `~/.workbuddy-ai/workbuddy.db` 的 `sessions` 表，仅输出 `transport`、`conversation_origin`、`status`、`source_mode` 聚合和正文文件存在性；未打印标题、正文、用户标识。
- 对照 `projects/*/*.jsonl` 的 UUID 与 sessions.id，统计有/无本地正文的会话数及 `"type":"message"` 行数。
- 查询 `cloud_sync_ledger`、`skill_cloud_sync_ledger` 均为 0 行；这只说明这两个账本目前没有记录，不能单独证明云端的全部能力。
- 只读尝试 SSH 访问 NAS，`port 22: Operation timed out`；未重试、未改 NAS，也未把 NAS 数据写成已确认。

## 能做的下一步

1. **现在能走的方向**：在 Mac 的 WorkBuddy 用同一账号查看「云电脑」任务；看得到的是云端任务，可能包含从手机/云端发起的历史。云端记忆也可随账号看到。它们不在本机 `projects/*.jsonl` 里，知识中枢当前读不到。
2. **NAS 本地聊天**：在 NAS 修好或磁盘可读前没有服务端通道可取；修复后只能从 NAS 本机数据或官方在线迁移取，不能靠重新登录云端恢复。
3. **知识中枢可补的边界提示**：在「对话记录」里明确显示「已同步本机 5 个会话；另有 1 个云端会话未同步（本机无正文）」，不把「WorkBuddy（这台电脑）」写成账号全量。若官方提供云端任务导出或正式接口，再接入；不抓私有接口、不尝试绕过授权。

