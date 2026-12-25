# W-69 开工卡 / S-582：重启前静态检查跳过安装版 runtime 目录

- 时间：2026-12-26 07:01（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `f4a7ef2b`；版本 2.0.3；工作区干净。
- 依据：2.0.2→2.0.3 官方自升级真实跑到 `updating` 成功后，在替换后 pycheck 失败并回滚，登记 **S-582（中，未修）**；用户持续指示按既定计划推进。下一项 W-69。
- 本轮只改 `tools/pycheck.py` 的 `SKIP_DIRS`（+ `tests/test_archive_update.py` 回归）；不改更新流程/self_update、不改其它门禁、不升版不发布不动生产。

## 现象与根因（2.0.3 自升级实拍）

- `POST /api/update/apply` 操作 `20261226-065353-1afcb5`：fetching → **updating 成功**（S-578 悬空链接修复生效）→ checking 失败并回滚：
  `[pycheck] 未安装 pyflakes，只做了语法检查 …`
  `[pycheck] 发现 1 处 …/Library/Application Support/知识中枢/runtime/agent-venv/lib/python3.12/site-packages/aenum/_py2.py:5: 语法错误: invalid syntax`
- `tools/pycheck.py` 的 `SKIP_DIRS` 只含 `venv/.venv/...`，没有安装版的 `runtime` 目录；安装版运行时（`runtime/venv`、`runtime/agent-venv` 及依赖的 site-packages）就在程序根下。归档预检对解压目录（不含 runtime）通过；程序文件切换后再对安装根扫描，把第三方包里的 Python 2 兼容文件 `aenum/_py2.py` 当语法错误 → 新版本被误判不合格 → 回滚。
- 开发仓库的 venv 在根 `venv/`、被 SKIP_DIRS 跳过，所以测试/演练一直没暴露；只有正式安装版（runtime 布局）会中。

## 最小修法（待实施）

- `tools/pycheck.py::SKIP_DIRS` 增加 `'runtime'`（安装版运行时/第三方依赖，不是项目源码；与 `venv`/`.venv` 同一性质）。其它规则、扫描范围、pyflakes 降级逻辑不动；`kb-next` 等跳过项不动。

## 验收/回归（先红后绿）

- `tests/test_archive_update.py` 新增 `test_archive_upgrade_passes_pycheck_with_runtime_site_packages`：临时安装版 base 的 `runtime/agent-venv/lib/python3.12/site-packages/aenum/_py2.py` 写入非法语法（模拟 `print "py2"`），走完整 archive 升级（假版本服务 + zip）。
  - 修复前：worker 在 checking 步骤失败、回滚、返回非 0、base 仍 0.0.81 → 先红；
  - 修复后：worker 返回 0、config.py 0.0.82、marker 正确、runtime 文件保持原样（未被改/删）。
- 另跑 `tests/test_archive_update.py`（全 8 个）、`tests/test_self_update.py`（3）、`tests/test_update_engine.py`（10）全绿；`py_compile`、`git diff --check`、`secret_scan`。
- 不启停生产、不跑真实 `/api/update/apply`；真实 2.0.2→2.0.4 自升级验证放在 2.0.4 发布阶段。
