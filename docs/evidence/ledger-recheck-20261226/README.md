# 台账复核：S-424 早已由 A-47 修复，ISSUES 状态仍是「未修」

- 时间：2026-12-26 08:28（Asia/Shanghai）；分支 `sync-055`；基线 `0247c870`；版本 2.0.7。
- 动作：只读核验 + 更新 `docs/ISSUES.md` 的 S-424 行；**不改任何代码/测试/配置/数据/服务**。

## 核验结论

| 项 | 结果 |
|---|---|
| 修复提交 | `3dd92a20`（2026-12-22 18:47）「A-47 spec 规格细化经工作线程生效并清理未 await 协程」——`spec.parse_async`（`asyncio.to_thread`）使规格细化在 worker 线程生效，`model_bridge._submit()` 拒绝分支 `coroutine.close()` |
| 审计台账 | `docs/audit/2026-12-22-bug-ledger.md` 的 A-47 已标「已关闭」（用户 2026-12-22 19:45 统一验收），并注明 S-424 = A-47 |
| 回归（2.0.7 树） | `tests/kb_core/test_spec_async_refine.py` + `tests/product/test_model_bridge_cleanup.py` → **2 passed** |
| 同步调用点 | `kb-next/src` 无同步 `spec.parse(` 调用者；两个异步调用点（`writing.py:4116`、`writing_prep.py:2273`）均为 `await parse_async` |
| 生产日志 | 安装版 `logs/agent.log` 中 `never awaited` 唯一 1 次在 **2026-12-22 15:18:41**（早于 A-47 提交 18:47）；之后至当前 2.0.7 无再出现 |

- 证据：[S-424.txt](S-424.txt)。
- 结论：S-424 的 ISSUES 行「未修（计划外，只登记）」为历史遗留的过期状态；本次把该行修法/状态更新为「已修（A-47，3dd92a20）」。无代码改动，无需发布。
