# S-695–S-697：真实 Windows 回归（基线 → 修复 → 复跑）

2026-12-27 10:47–10:56 CST，Parallels `Windows 11`，Windows 11 **ARM64** 主机上的
x64 模拟环境（Python 3.12.10 AMD64）。这是真实 Windows 内核/文件系统/控制台，
不是 POSIX 上模拟 `os.name='nt'`；但仍不是真正 x86-64 Windows 或 Windows 10，
**A-10 不关闭**。

## 1. 方法

- 程序目录：`C:\kb60\知识中枢-2.0.60`，已由正式更新通道升级到 2.0.63；
  代码等价 HEAD `1a7bc46f8`（2.0.63 发布代码 + 文档/隐私证据）。
- 对照基线：`git archive HEAD` 生成 `head2063.zip`，在 Windows 解压到
  `C:\kb-win-test\head2063`，不包含本轮任何修改。
- 运行：`kb-next\tests\product\test_windows*.py`，共 28 个文件。
- 解释器：`runtime\agent-venv\Scripts\python.exe`（配置了 `regex`、`langbot`
  等智能体运行依赖的 venv）；在这个测试 VM 的 venv 内装 `pytest 9.2.0`。
  先前用旧站 `runtime\venv` 运行时，有 3 个测试因缺 `langbot_plugin`/`regex`
  失败；那是测试运行环境不对，不计入产品结论。
- 修复文件先复制到上述安装副本的对应路径，再以同一解释器复跑。

## 2. 基线：12 failed / 106 passed / 1 skipped

原始输出：`s695-s696-real-windows-tests-baseline.txt`（18.33s）。

| 失败测试 | 归类 |
|---|---|
| `test_windows_paths_s647.py::test_model_manager_config_display_survives_cross_drive` | 产品：S-695，`CFG` 与 `config.LLM_CONFIG` 两套路径 |
| `test_windows_setup_s662.py::test_self_update_uses_windows_requirements_and_scripts_python` | 产品：S-696，`_requirements_path` 混合斜杠 |
| `test_windows_kbctl_s661.py::test_windows_kbctl_lifecycle_with_fake_services` | 测试：`_win_env` 缺 `SYSTEMROOT`，假服务 `socket()` 报 WinError 10106 |
| `test_windows_native_box_paths_s657.py` 3 条 | 测试：只把 `kb-next/src` 加入 `sys.path`，没加 `kb-next/sdk/src`，`import langbot_plugin` 失败 |
| `test_windows_onnxruntime_s673.py` 2 条 | 测试：假 Python 是 `#!/bin/sh` 脚本，Windows 不能执行（WinError 193） |
| `test_windows_runtime_s650_s654.py::test_bulk_ingest_imports_without_os_sysconf` | 测试：Windows 的 `os` 没有 `sysconf`，`del os.sysconf` 自己先抛 AttributeError |
| `test_windows_runtime_s650_s654.py::test_gateway_windows_skips_unix_socket_and_starts_tcp` | 测试：真实 Windows `asyncio` 没有 `start_unix_server` 属性，`monkeypatch.setattr` 自身报错 |
| `test_windows_utf8_stdio_s671.py` 2 条 | 测试：`TextIOWrapper` 在 Windows 写 `\r\n`，断言按 LF 比 |

另：本轮还先做了根目录 `.py` 与 `kb-next/src/kb_core/**/*.py` 共 **175 个模块**
逐个子进程真实导入（`s695-production-import-smoke.json`）：**174 OK，1 失败**。
唯一失败的是旧站 `doctor.py`（模块顶层直接执行 `subprocess.run(['ps','-eo','args='])`，
Windows 无 `ps`）；它是 Linux cron 体检 CLI，当前 Windows 安装/UI/四服务都不导入它，
本轮不把它当作 Windows 运行阻断，登记在 `docs/ISSUES.md` 的 S-698 留待是否给 Windows
提供该 CLI 的单独决定。

## 3. S-695：旧站模型配置的权威路径分叉

- 现象：`_seed_deepseek()` 读 `config.LLM_CONFIG`（默认
  `C:\...\data\config\models.json`），而 `load()`/`save()` 用
  `model_manager.CFG = os.path.join(DATA_DIR, 'config/models.json')`
  （Windows 下为 `C:\...\data\config/models.json`）。同一文件两个写法，
  `apiKeyRef` 与 `configFile` 显示不一致；设置 `RAG_LLM_CONFIG` 后，种子读取
  与 load/save 会指向两个不同文件。
- 修法：`CFG = config.LLM_CONFIG`；新增
  `kb-next/tests/product/test_model_manager_config_path_s695.py`，子进程设
  `KB_KNOWLEDGE_ROOT` 与 `RAG_LLM_CONFIG` 后断言两条路径相等。
- 先红：在 HEAD 的临时 worktree 放新测试跑旧代码，1 failed（输出
  `s695-model-config-before-red.txt`）；修后 macOS 相关 42 passed。
- 真实 Windows 的旧代码同名失败在基线文件；修后同一用例通过。

## 4. S-696：自更新依赖清单的原生路径

- `_requirements_rel()` 返回仓库/日志用的 `deploy/requirements-windows.txt`；
  `_requirements_path()` 直接 `os.path.join(base, rel)` 得到
  `C:\...\app\deploy/requirements-windows.txt`，与 `Path` 对象得到的
  `C:\...\app\deploy\requirements-windows.txt` 不相等。
- 修法：`_requirements_path()` 对主路径与回退 `requirements-server.txt` 都
  `os.path.normpath(os.path.join(...))`，只规范分隔符，不改变清单选择规则。
- 基线失败 → 修后通过，无新增测试文件（原 Windows 回归即回归）。

## 5. S-697：10 个测试自身的 POSIX 假设

这些测试原本为了在 macOS 上模拟 Windows 而写，真正跑到 Windows 上时暴露反向假设：

- `_win_env` 保留 `SYSTEMROOT`/`SystemRoot`/`WINDIR`：真实 Windows 的 Winsock
  初始化需要系统目录环境变量；已用隔离探针对照（只给 PATH/APPDATA 时
  `socket()` = WinError 10106，加 SYSTEMROOT 后 `SOCKET_OK`）。
- `test_windows_native_box_paths_s657.py` 把 `kb-next/sdk/src` 加入 `sys.path`。
- `test_windows_onnxruntime_s673.py` 的两条观察用例改为 monkeypatch
  `setup.subprocess.run` 返回 `subprocess.CompletedProcess`；不再依赖 POSIX
  可执行 shell 脚本，仍然验证同样的 stderr/stdout 判定。
- `test_windows_runtime_s650_s654.py`：`del os.sysconf` 加 `hasattr`；
  `start_unix_server` 哨兵设置 `raising=False`。
- `test_windows_utf8_stdio_s671.py`：对 `TextIOWrapper` 的输出归一
  `\r\n` → `\n` 后比较，仍断言编码/字符/无 BOM 本身。

## 6. 修复后：119 passed / 1 skipped

原始输出：`s695-s696-real-windows-tests-after.txt`（30.51s，119 passed,
1 skipped, 10 warnings）。这次共 29 个文件 = 原 28 个平台测试 + S-695 新回归；
唯一 skipped 是 `test_windows_autostart_script_s674.py` 中
`skipif(sys.platform == 'win32')` 的 non-Windows 分支，这是预期跳过。

基线 106 passed + 12 failed = 118 条；修复后 118 + 新增 1 条 = **119 passed**。

## 7. 本轮没有改/没有验证

- 不关闭 A-10：仍是 Windows 11 ARM64 上的 x64 模拟环境；无 AVX、真实 PaddleOCR
  不可用，真正 x86-64 Windows / Windows 10 / 原生 ARM64 / 32 位、配置模型后的完整
  日常 GUI 仍未验收。
- 没有改 Windows 的产品功能（只为 S-695/S-696 修改路径与测试可执行性）。
- 旧的 `doctor.py` CLI 仍是 POSIX cron 形态，见 S-698；Windows 四服务和 UI 不导入它，
  本轮未越界改写健康体检体系。
- 未改生产数据，未改 NAS/Hnas，未执行 Git 历史/删除操作。
