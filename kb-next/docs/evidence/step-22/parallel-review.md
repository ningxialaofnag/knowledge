# 22B A5/A6 并发盲审（已实施）

- 时间：2026-12-21 08:56
- 代码提交：`ba72ba5`（工作流升级到 `writing=v3`）。
- 用户范围纠偏：2026-12-21 08:26 用户明确“安装包不需要你弄”；安装包（FPK/macOS/DMG）从本 agent 待办与验收口径移除，本轮继续第二轮 22B。
- 范围：`kb-next` 写作 Workflow 与产品层操作；不改 8 角色数量、不改 A5/A6 盲审契约、不改门禁、不改两轮有界，不新增进程/端口，不重启生产。

## 实现

- Workflow v3 新增 `review_parallel`（第 1 轮）与 `review_parallel2`（第 2 轮）操作，操作 ID 为 `product.writing.review.parallel`。
- A5/A6 的 agent 节点 `review_initial`、`review_detailed`、`review_initial2`、`review_detailed2` 仍保留在图中作为**角色配置载体**，设置页仍可编辑提示词、模型、只读工具和超时；它们不再从主路径执行。
- 新的执行路径为：
  - 第 1 轮：`draft_short(ok) → review_parallel → gate_initial → gate_detailed → revise1`
  - 第 2 轮：`gate_draft2 → review_parallel2 → gate_initial2 → gate_detailed2 → review_final2`
- 并发操作运行时从当前已存 Workflow 读取 A5/A6 节点的角色配置，经 Execution API 的 `run_agent` 用 `asyncio.gather` 同时调用；两路输入分别只包含任务/文种、自检、起草门禁和待审稿，互不包含对方结论。两路都结束后，原有两个审查门禁仍分别解析并保存结果。
- 并发操作按角色超时配置包住每一路；两路都收尾后才返回/抛错，避免一路失败时另一路被丢下。
- 操作在开始/完成/失败时向 `runtime.step_listener` 发送 A5/A6 的角色进度事件，角色进度仍显示两路；操作节点本身会保留一条“并发双审”步骤进度。
- 升级：`ensure_workflow` 识别到 `writing=v2` 时，先写 `writing-workflow-v2-backup.json`，再原地迁移到 v3：补操作节点、改门禁引用、换固定边，**保留用户已改的角色提示词/模型/工具/超时**；`writing=v1` 走原有迁移；新安装直接建 v3。
- `builtin/workflows/writing.json` 已同步为 36 节点、34 边的 v3 图。

## 验证

- `pytest tests/product/test_writing.py -q`：**21 passed**。
- 新增用例：
  - `test_a5_a6_are_config_roles_and_run_through_parallel_operation`：图路径、配置节点保留、门禁引用、双审输入互斥。
  - `test_parallel_review_operation_is_registered`：`product.writing.review.parallel` 已注册。
  - `test_parallel_review_runs_both_roles_concurrently_without_sharing`：用屏障强制两路都先启动再返回，断言两路都在任一路完成前启动、各自拿到自己的输入、`deliver/use_history` 均为 False。
  - `test_ensure_workflow_migrates_v2_serial_reviews_to_parallel`：v2 图迁移到 v3，保留自定义 A5 提示词、模型、超时，并生成 v2 备份。
- 全量等价回归（0.0.111 干净运行环境，pytest-asyncio 临时加载）：`compileall`、`ruff`、`check_no_flask`、`check_no_cloud` 通过；`tests/product tests/native_agent` **767 passed**；`tests/kb_core tests/legacy` **62 passed**，EXIT=0（日志 `/tmp/kb-full-check-22b-final.log`）。
  - `./scripts/check.sh` 本身的 `uv sync` 仍受当前网络策略限制；以上是逐条执行脚本内命令的结果，与 22A 记录一致。
- 受控耗时：两路假 Agent 各 `sleep 0.25s`，`parallel_review_case` 实测 **0.256s**；串行基线按同条件约 0.50s。这是并发机制的受控验证，不代表真实模型耗时。

## 边界

- 工作流图验证对 4 个仅作角色配置的 A5/A6 节点报告 `unreachable`/`ref_not_upstream` **warning**，无 error；它们的配置仍被设置页和并发操作读取。
- 真实模型 A5+A6 段耗时、确认后总耗时对比、生产环境实测未做；生产未重启。
- 22C/22D/22F 继续暂停；安装包由发布环节负责，不由本 agent 制作。

## 2026-12-21 10:40 真实运行补充（S-422 / S-423 / 真实耗时）

- **运行时缺口 S-422**：真实触发并发双审时，`review_parallel` 拿不到 Workflow 的 runtime/message，抛出“并发双审缺少 Workflow 运行时”；仅靠假 runtime 的单测发现不了。已新增 `workflow_context.py` contextvar，在 `call_application_operation` 调用前后 set/reset，并由 `review_parallel` 传给 `parallel_review_case`；真实运行 A5/A6 均 completed。代码在快照 `33608fa`。
- **真实耗时**：2026-12-21 10:37–10:41 手动真实通知（case `b4b79f85e920406e999e3c63890afbcf`，最终审核未通过）：A5 结构审 `19544ms`、A6 事实审 `19248ms`（并发）；A4 起草 `14444ms`、A7 修订 `5004ms`、A8 终审 `27733ms`；整次确认 `run_end.elapsed_ms=179631`。原始数据 `docs/evidence/step-22/real-run/failed-review-20261221-1041/timing.json`。该次终审未通过，属于内容缺口（缺少报送方式、依据文件名等），不是并发机制失败；正好暴露 S-423（终审失败时流水线仍写 completed）。
- **真实交付样张**：`docs/evidence/step-22/real-run/notice-sample-20261221-1026/`，5 个交付物、终审通过；生成时间早于 A5/A6 `elapsed_ms` 字段接入，故该案的角色 elapsed 为空，A5/A6 真实数据以上一条为准。
- **结论**：并发机制与真实运行均可用；“真实模型 A5+A6 段耗时/确认总耗时”已补齐，生产直连的 5 份成稿与 22E 生产切换仍待完成。22C 其余 4 份受隔离实例模型请求间歇 500 阻断，见 `real-run/README.md`。

## 2026-12-21 12:16 生产 5 稿真实耗时

22C 生产 5 稿的 A5/A6 均并发完成：通知 15.51s/13.41s、请示 13.62s/10.53s、报告 15.14s/16.68s、工作方案 19.35s/18.87s、会议纪要 21.99s/8.29s；确认后总耗时 80.5–129.9s。5 份均 `final_all_pass=true`；详见 `production-22c/README.md`。此前 10:40 的 dev 失败终审案（A5/A6 19.544s/19.248s，确认 179.631s）保留为 S-423 与失败复盘证据。
