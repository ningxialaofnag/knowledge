# W-23 / S-529 证据说明：检索异常汇总、正常无命中区分、产品/清单可见

范围：仅 **W-23 / S-529**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型/真实检索后端（全部 monkeypatch 异常替身）。

- 开工 HEAD：`eabb3570`（W-22 / S-525，`sync-055`），工作区干净。
- 根因：`router._internal` 每个 query 的异常仅 warning 后 `continue`；`_external` 的 store.search 异常只 warning 返回 `([], False)`；`route` 返回无错误字段；对话定向取料异常也只清零变量；产品 `prepare_case` 仅在外层 route 抛异常时写 `retrieval_error`，内层失败被当成“无命中/无素材”。

## 修法

- `router.py`：
  - 新增 `_add_retrieval_error`（记录 `lib`/`query`/`error`，error 带异常类型+消息、截断）与 `_retrieval_error_text`。
  - `_internal`/`_external` 接收可选 `errors` 收集器；内部 query 异常、外部 store.search 异常记录后仍返回已获得的素材/继续别的库（不阻断无关路线）。
  - 对话定向取料异常记录；`route` 所有返回路径均带 `retrieval_errors`（列表）与 `retrieval_error`（兼容字符串，汇总消息）。
  - 正常空结果不产生错误：`retrieval_errors=[]`、`retrieval_error=''`，与后端失败明确区分；错误日志保留 lib/query/异常。
- `pack._materials_md`：素材索引增加“检索异常：N 条（后端检索失败，不等同于正常无命中）”与逐条 lib/query/error（兼容旧 `retrieval_error` 字段），超过10条注明其余见日志；`pack` 运行记录带 `retrieval_errors`。
- `langbot/pkg/product/writing.py`：
  - `route_result` 保存 `retrieval_errors`/`retrieval_error`；复制 `router.route` 的结构化错误并派生 legacy 文本；外层 route 异常也写入结构化列表，日志 warning。
  - `prepare_case` 返回 `retrieval_errors`、`retrieval_error`、`has_retrieval_errors`，case.route 持久化；`summary` 明确加“检索异常 N 条（后端失败，不等同于无命中，已保留可用素材）：<首条错误>”。`has_materials` 仍按真实素材，不把后端异常伪装成“正常无素材/要求补资料”。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新测试 → **5 failed**，exit 1；内部失败被吞、外部失败被吞、正常空无错误字段、清单不披露、产品 prepare 不可见五项先红。
- `targeted-green.txt`：`tests/kb_core/test_retrieval_errors.py tests/product/test_writing_retrieval_errors.py` → **5 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **311 passed, 14 warnings**，exit 0。
- `ruff.txt`：变更的 3 个源文件 + 2 个测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1350 passed + 154 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1349+150，本项新增 5 个用例即 1350+154）。

## 行为边界

- 检索异常不会自动阻断写作：已有素材/用户提供资料仍可继续，但产品准备摘要、case.route、素材索引清单、运行记录均可见错误，不能把后端失败当正常无命中。
- 内部 3 条 query 可能产生多条错误，逐条保留；未新增去重/重试/降级服务；未改搜索质量或后端。
- 未改 W-04 并发 meta、W-24 占比、W-16 时间窗、W-18/19 依据数字、W-20/21 门禁。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/router.py`、`pack.py`、`kb-next/src/langbot/pkg/product/writing.py` 及 2 个新测试文件、本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
