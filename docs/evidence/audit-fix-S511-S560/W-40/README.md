# W-40 / S-550 证据说明：写作 UI 巡检迁到真实 DOM 并纳入静态门禁

范围：仅 **W-40 / S-550**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未启动/重启服务；未真实调用模型。

- 开工 HEAD：`71134d1a`（W-39 / S-549，`sync-055`），工作区干净。
- 根因：`kb-next/tools/ui/check_writing_composer.py` 仍查 `#skList .sk-row[data-id]` 且不切手动多选（真实 DOM 是 `[data-mode=manual]` → `[data-pick]` → `#skApply`）；根 `tools/ui/office_audit.py` 仍查已删除的旧 `#skillPanel [data-act="help"]`/`#helpSheet .help-item`/`[data-id]`；`check.sh` 不跑任何旧脚本，导致新写作 UI 无可靠门禁回归。

## 修法

- `kb-next/tools/ui/check_writing_composer.py`：
  - 点 `#skillBtn` 后等待 `#skList .sk-row[data-mode]`，点击 `data-mode="manual"` 行切手动多选，再等待 `#skList .sk-row[data-pick]` 至少 2 项。
  - 读取 `data-pick` 选技能、点击、等待并点击 `#skApply`，验证 `#skillBar .sk-cur` 提示；发送桩改为校验请求 `skills` 包含所选 id，且非空 `skill` 必须属于 `skills`（不再要求单个 `skill == chosen`，符合多选语义）。
  - 截图/宽度/独立/嵌入/控制台等原逻辑保留。
- 根 `tools/ui/office_audit.py`：旧 `/agent` 巡检退出历史舞台，改为兼容转接执行 `kb-next/tools/ui/check_writing_composer.py`，不再含旧 DOM 选择器；保留可执行位并通过 ruff/py_compile。
- 新增 `kb-next/tests/product/test_writing_ui_audit_contract.py`：
  - 断言 writing.html 含真实 `data-mode="manual"`、`data-pick`、`#skApply`；
  - 断言 composer 脚本先切手动、查 data-pick、无 data-id、点击 #skApply、校验 payload.skills；
  - 断言根 office_audit 已转接且无旧 helpSheet/data-id；断言 check.sh 运行 `pytest tests/product`（该契约测试在门禁内）。
- 未改 writing 页面/后端逻辑；未启动服务；按规则未执行依赖 8765/18765 的实网浏览器巡检（两地址本机返回 502，状态记录 `live-browser-status.txt`）。真实浏览器巡检需在可用部署环境补跑，本步不把静态门禁冒充浏览器结果。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新契约测试 → **1 failed**，exit 1；旧 composer 仍查 data-id 且未切手动。
- `targeted-green.txt`：`tests/product/test_writing_ui_audit_contract.py` → **1 passed**，exit 0；`py_compile` 两个脚本通过。
- `ruff.txt`：`ruff check tools/ui/check_writing_composer.py tests/product/test_writing_ui_audit_contract.py` → **All checks passed!**；`root-ruff.txt`：根 tools/ui/office_audit.py ruff clean、py_compile OK。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1390 passed + 168 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1389+168，本项新增 1 个静态契约用例即 1390+168）。

## 行为边界

- 新巡检脚本按真实 2.0 DOM 操作：技能面板手动多选→data-pick→应用→chip→发送 payload 校验；旧的旧选择器不再存在；根旧入口转接不再假绿/假红。
- `check.sh` 通过 `pytest tests/product` 执行契约测试，选择器漂移会阻止门禁；但不替代实网浏览器巡检。实网 `tools/ui/audit.py`/composer 脚本需在有服务的环境跑，末行/结果需另行实测；本机 502 原因未在本次范围内启动/重启服务处理（范围外不改服务）。
- 未改 writing HTML/JS 行为、后端、W-39 等；计划外发现：实网浏览器验收受服务不可用阻塞（已记录）。

## 工作区核对

改动仅 `kb-next/tools/ui/check_writing_composer.py`、`tools/ui/office_audit.py`（mode 100755）、新增 `kb-next/tests/product/test_writing_ui_audit_contract.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
