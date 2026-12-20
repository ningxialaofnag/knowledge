# 第 20 步（G6）正式回退演练

- 执行时间：2026-12-20 15:42:51–15:43:23 CST（共 23 秒）
- 执行人：生产切换执行会话（lead）
- 目的：验证 G6 要求的「停新产品/新网关 → 恢复旧 `kb-app`/`kb-gw` → 再切回新产品」可执行；旧 worker 全程不停。
- 原始命令输出：`docs/evidence/step-20/rollback-drill.log`

## 步骤与结果

1. 回退前：`kb-next active`、`kb-next-gw active`、`kb-app/kb-api/kb-gw inactive/disabled`；旧 worker 心跳 `15:42:01`。
2. 停 `kb-next-gw`、`kb-next`，启动旧 `kb-api`、`kb-app`。
   - **11 秒**后旧 8765 `/health` 与 8766 `/health` 均 200。
   - 启动旧 `kb-gw`，**12 秒**经飞牛 socket `/app/trim.knowledgehub/` 返回 200；`/api/about` 显示旧版 `0.0.109`。
   - 旧 worker 心跳继续更新到 `15:43:01`（旧服务启动期间未停 worker）。
3. 停旧 `kb-gw/kb-app/kb-api`，恢复 `kb-next`、`kb-next-gw`。
   - **9 秒**后新 `/healthz` 200，socket `/writing` 200。
   - 最终 `kb-next`/`kb-next-gw` active、旧三单元 inactive；8765 仅 127.0.0.1；`/api/version` = `1.0.0-rc.1`（commit `a8a728c`）；知识索引 5818 文档 / 107716 分块未变。
   - 全流程 23 秒；回退后恢复了新产品。

## 备注

- 回退/恢复会丢弃内存中的微信扫码会话；本窗口内没有已登录的微信通道（`channels=[]`），旧 Node 桥未启动，用户需按切换后的新版本重新扫码。
- 旧数据/旧代码未删除、未原地修改；如正式回退，按手册第 14.2 节继续处理新系统已写入的知识数据副本。
- 另机经飞牛入口实测、真实微信收发仍待用户完成；本次演练不计为 G6 通过。
