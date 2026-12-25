# W-37 / S-547 开工卡

- 分支 `sync-055`，开工 HEAD `b51170b8`（W-36 / S-546），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-37 / S-547：生成中点“新对话”要清空附件、流临时态（curBubble/_raw/_tools/_roles）、重置 busy/按钮并中止旧流；旧 SSE 事件/失败/恢复/finally 不能改新会话 SID/文本或把 busy 改回去；正常流式回归通过（不改协议/后端）。
- 拟改：`writing.html` 增加 `streamEpoch` 与 `activeStreamController`；send/confirm 每次取 epoch/AbortController，fetch 带 signal、事件/failure/recover/finally 均校验 epoch；newBtn click 递增 epoch、abort 旧流、busy=false、清 attachments/renderAttachments 与临时态；新增静态回归并更新 W-35 测试 async 签名断言。不改其它业务/接口。
- 明确不做：不改后端生成任务/SSE 协议、不新增 run_id 字段；不改 W-35 label 语义（只加 epoch 参数）、不改历史会话/其它按钮行为；不新增依赖/服务。
- 验收：先红后绿；静态回归 + node --check；ruff；全量 `kb-next/scripts/check.sh`。
