# W-39 / S-549 开工卡

- 分支 `sync-055`，开工 HEAD `e30babaf`（W-38 / S-548），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-39 / S-549：`openSession` 先取历史成功后才切 SID/UI；失败保留原 SID/原消息/标题/PREP/pipeline 并显示错误；网络异常不吞；并发双击用序号只应用最后一次成功响应，旧响应不串会话。
- 拟改：`writing.html` 增 `openSessionSeq`，重写 `openSession`（seq、fetch/json、状态成功后才 set，错误 catch+addMsg）；新增静态回归并保留 W-35/37 静态回归。不改后端历史 API、不改列表/重命名/流状态。
- 明确不做：不改 history 接口/会话排序/历史消息格式、不改 W-37 流 epoch、不改 W-38 prep 事件；不新增依赖/服务。
- 验收：先红后绿；静态回归 + node --check；ruff；全量 `kb-next/scripts/check.sh`。
