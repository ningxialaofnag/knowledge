# W-36 / S-546 证据说明：写作设置入口 target 统一 _parent，留在嵌入壳内

范围：仅 **W-36 / S-546**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`4cbcc694`（W-35 / S-545，`sync-055`），工作区干净。
- 根因：`writing_readiness._action` 与 `writing_route` missing.install 均返回 `target='_top'`；`writing.html` readiness 动作链接与确认卡“去安装技能”入口也写死 `target="_top"`。在 fnOS 嵌入壳点击会冲出顶层替换整个应用桌面（S-399 回归），现有 shell 测试只查已有 `_parent`。

## 修法

- 服务端 `writing_readiness._action` 目标改 `_parent`（覆盖缺工具/插件/权限/技能缺包/停用等所有动作）。
- 服务端 `writing_route` 的 user missing skill `install.target` 改 `_parent`。
- `writing.html` 两处入口（readiness action、confirmation install row）改 `target="_parent"`；URL/文案/标签不变。普通外链/其它设置入口未改。
- 更新既有 readiness/webchat 测试期望为 `_parent`；新增 `test_writing_links_target.py` 静态回归：模板无 `_top`、至少两处 `_parent` 且保留对应 label 逻辑。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行更新后的 readiness + 新 links 用例 → **11 failed, 6 passed**，exit 1；旧代码仍返回/渲染 `_top`。
- `targeted-green.txt`：`tests/product/test_writing_readiness.py tests/product/test_writing_links_target.py tests/product/test_webchat.py -k 'readiness or links or writing'` → **36 passed**，exit 0。
- `ruff.txt`：变更的 2 个源文件 + 3 个测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1386 passed + 168 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1385+168，本项新增 1 个用例即 1386+168）。

## 行为边界

- 写作 readiness/缺包安装入口点击留在 fnOS 当前 iframe/父壳内，不再替换 `_top` 的整个桌面；链接文案/URL 保留，普通外链行为未改。
- readiness 判定/工具提示/技能路由逻辑不变；仅 target 与断言更新；未改 W-35 断流恢复。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/writing_readiness.py`、`kb-next/src/langbot/pkg/product/writing_route.py`、`kb-next/src/langbot/templates_user/writing.html`、`kb-next/tests/product/test_writing_readiness.py`、`kb-next/tests/product/test_webchat.py`、新增 `kb-next/tests/product/test_writing_links_target.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
