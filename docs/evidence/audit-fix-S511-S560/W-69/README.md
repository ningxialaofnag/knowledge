# W-69 / S-582：重启前静态检查跳过安装版 runtime 目录

- 时间：2026-12-26 07:01–07:04（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `f4a7ef2b`；版本 2.0.3（未升版本）。
- 依据：2.0.2→2.0.3 官方自升级真实跑到 `updating` 成功后，在替换后 pycheck 失败并回滚，登记 **S-582（中，未修）**；开工卡 [OPENING-CARD.md](OPENING-CARD.md)。
- 只改 `tools/pycheck.py`（SKIP_DIRS +1 项）与 `tests/test_archive_update.py`（+1 回归）；不改更新流程/self_update/其它门禁/版本/生产。

## 1. 现象与根因

2.0.2→2.0.3 自升级（操作 `20261226-065353-1afcb5`）：fetching → **updating 成功**（S-578 悬空链接修复生效）→ checking 失败并回滚：

```
[pycheck] 发现 1 处会让线上直接报错的问题：
  .../Library/Application Support/知识中枢/runtime/agent-venv/lib/python3.12/site-packages/aenum/_py2.py:5: 语法错误: invalid syntax
```

`tools/pycheck.py::SKIP_DIRS` 只含 `venv/.venv/...`，没有安装版的 `runtime` 目录；安装版运行时（`runtime/venv`、`runtime/agent-venv` 及依赖 site-packages）在程序根下。归档预检扫解压目录（无 runtime）通过；文件切换后对安装根扫描，第三方包里给 Python 2 用的 `aenum/_py2.py` 在 Python 3 下编译失败 → 新版本被误判、回滚。仓库开发的 venv 在根 `venv/` 下被跳过，所以平时未暴露。

## 2. 修法（+1 词）

`tools/pycheck.py`：

```python
SKIP_DIRS = {'venv', '.venv', 'runtime', 'data', ...}
```

`runtime` 与 `venv/.venv` 同为安装版运行时/第三方依赖，不是项目源码；其它规则、扫描范围、pyflakes 降级逻辑、`kb-next` 跳过项未改。

## 3. 先红后绿与证据

- [red-before.txt](red-before.txt)：新增 `test_archive_upgrade_passes_pycheck_with_runtime_site_packages`（base 的 `runtime/agent-venv/lib/python3.12/site-packages/aenum/_py2.py` 放 `print "python2 only"`，走完整 archive 升级）→ 基线 **FAILED (failures=1)**，worker 日志：预检通过、`程序文件已切换（9 个文件，旧 8 个）`、随后 `pycheck ... aenum/_py2.py:1 语法错误: Missing parentheses...` → 回滚、rc=1（与生产 S-582 同形）。
- [green-runtime.txt](green-runtime.txt)：修后同一回归 → `Ran 1 test ... OK`，rc=0；断言升级完成（config.py 0.0.82）、`_py2.py` 原样保留、data 哨兵未动。
- [full-update-tests.txt](full-update-tests.txt)：`tests/test_archive_update.py` → **8 tests OK**（原 7 + 新增 1）；`tests/test_self_update.py` → **3 tests OK**；`tests/test_update_engine.py` → **10 tests OK**；全部 rc=0。
- `python3 -m py_compile tools/pycheck.py tests/test_archive_update.py` OK；`git diff --check` rc=0；`secret_scan` 见 [secret-scan-worktree.txt](secret-scan-worktree.txt) / [secret-scan-revHEAD.txt](secret-scan-revHEAD.txt)（阻断 0 / 提示 2）。
- 说明：S-582 是 2.0.3 自升级中**新发现**的第三个安装版路径问题（前两个：S-578 悬空链接、S-581 注释 tag）。本修复随 **2.0.4** 发布；**替换后调用的 pycheck 来自新版本文件**，所以从 2.0.2 直接升 2.0.4 时 pycheck 会是已修版本（W-69），W-67 也已在 2.0.2 中；理论上 2.0.2→2.0.4 自升级可一次通过，随后再用 2.0.4 的自升级把 W-68 的 tag 对象 marker 校正回 peeled 提交（详见 2.0.4 发布记录）。

## 4. 边界与遗留

- 未升版本（仍 2.0.3）、未打包/推送/发布、未启停生产、未改生产配置/数据、未动 NAS。
- 未动 S-580（旧站 PRESETS）、S-566 B / S-573 / S-561 等待用户决定项。
