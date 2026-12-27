# S-706：Windows 卸载器为了取路径导入安装器，自造 data 后拦住 `--remove-program`

2026-12-27 13:48–14:04 CST；Parallels `Windows 11`，Windows 11 ARM64 + x64 模拟层
（Python 3.12.10 AMD64，无 AVX）；安装根 `C:\kb60\知识中枢-2.0.60`（2.0.67），
测试知识根 `C:\kb-root60`。测试在隔离程序副本
`C:\Users\kevin\kb67-uninst-test\知识中枢-2.0.60`（robocopy 3.28GB，53.5s）上做，
不改原安装和知识根。

## 一、现象与根因

1. 2.0.67 的原始程序目录里已有 `data\config\{models.json,system.json,.models_secret}`
   （S-705 的错误投影）及 `data\home`、`data\paddle-cache`。把该副本按原样跑
   `runtime\venv\Scripts\python.exe windows\uninstall.py --yes --remove-program`：
   退出码 1，提示“程序目录里有旧布局 data\ 数据；为免误删，未整删程序目录。”
   （`s706-uninstaller-copy-before.txt`；等待 90s 目标仍在；原安装/根都在）。
2. 为排除 S-705 的旧文件影响，在**副本**里先清空 `data\`，随后立刻运行同一卸载器；
   它再次拒绝（`s706-uninstaller-copy-after-data-delete.txt`）。查看副本发现卸载器运行后
   又出现了 `data\home` 与 `data\paddle-cache`（14:00:27），目录里没有任何用户数据。
3. 导入链：`windows/uninstall.py::build_plan()` → `from windows import setup`（仅为取
   `runtime_paths` / `current_root`）→ `setup.py` 顶层 `import paddle_boot` →
   `paddle_boot.py` 模块末尾无条件 `ensure()`。卸载器的 shell 环境里没有
   `RAG_DATA_DIR`，`paddle_boot._data_dir()` 回退 `<程序根>/data`，`ensure()` 建
   `<程序根>/data/home`、`<程序根>/data/paddle-cache`（还会在 `dirname(data)/models`
   准备 `paddlex-cache`）。随后 `program_removal_problem()` 看到刚被自己建出来的
   `data\`，按旧布局保护规则拒绝。即 **`--remove-program` 对任何从 cmd 直接启动的正常
   安装都会自拦**（只要该次运行前没有刚好设置过 `RAG_DATA_DIR`）。
4. 同一导入链同样出现在 `windows/autostart.py` 的 `_setup_module()` 以及 `setup.py`
   自身的导入（`--check` / 安装器）。安装器初次运行在选知识根之前就会产生程序目录缓存，
   也让此后 `--remove-program` 必被拦截。

## 二、修法

- 新增 `windows/install_paths.py`：只依赖标准库与 `windows.kbctl`，提供
  `runtime_paths` / `current_root` / `venv_python` / `ONNX_NAME` / `TOKEN_DIR` /
  `_read_pointer`，**不导入 `setup` 或 `paddle_boot`**。
- `windows/uninstall.py::build_plan()` / `stop_services()` 与 `windows/autostart.py`
  改用 `install_paths`；`windows/setup.py` 从它导入并保留原有模块属性
  （测试仍可用 `setup.runtime_paths` / `setup.paddle_boot`）。
- `paddle_boot.py` 的模块末尾 `ensure()` 增加 `KB_SKIP_PADDLE_BOOT_CACHE=1` 保护；
  `setup.py` 顶层导入 `paddle_boot` 前临时设该变量、导入后恢复，从而可以继续调用
  `paddle_boot.runtime_problem()` 而不创建缓存。正常服务、bulk_ingest、ocr_engine
  入口未设该变量，仍会在导入时执行 `ensure()`。
- `windows/build_zip.py` 的 `REQUIRED` 增加 `windows/install_paths.py`，防止源码 ZIP
  漏发导致 Windows 入口 `ModuleNotFoundError`。
- 新增回归 `kb-next/tests/product/test_windows_uninstall_no_setup_s706.py`：在隔离的
  程序副本里无 `RAG_DATA_DIR` 调用 `uninstall.build_plan()` 并导入 `windows.setup`，
  断言计划无 `program_problem`、目标为程序目录、无 `data/` 与 `models/` 创建。

## 三、验证

- 新回归在旧 HEAD 临时 worktree **1 failed**（`program_problem` 为
  “程序目录里有旧布局 data\ 数据”），修后 **1 passed**；同测卸载器/开机启动/AVX guard
  共 **23 passed**；完整门禁 **1644 + 180 passed**（`kb-check-2068-s705-s706`）。
- 真实 Windows 隔离副本覆盖修复后的 `paddle_boot.py`、`windows/{setup,uninstall,autostart,install_paths,build_zip}.py`，
  删除副本里的 `data`/`models`：
  - `from windows import setup` 后 `AFTER_SETUP_IMPORT data=False models=False`；
  - `build_plan(... remove_program=True)` 的 `program_problem=''`、计划后仍无 `data`；
  - `uninstall.py --yes --remove-program` 退出码 0，安排清理后 **12.8 秒**
    `DEST_GONE=True`（3.28GB 副本删除），`ORIG_STILL_THERE=True`、
    `ORIG_RUNTIME_THERE=True`、`ROOT_STILL_THERE=True`、`BASE_REMAIN=0`。
  见 `s706-uninstaller-copy-after-fix.txt`。
- 注意：副本卸载器使用同一个本机知识根/端口/pid 约定，测试中把原安装的四服务也停了
  （kbctl 输出可见）；随后已重新启动并核对四服务健康（全部验证结束后已停服务并关闭 VM）。这是同一台机器
  执行“卸载”应有的停服务行为，不是数据删除；原安装、原 runtime 与知识根未受影响。
