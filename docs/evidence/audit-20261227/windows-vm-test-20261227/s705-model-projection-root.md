# S-705：知识根模式下智能写作模型设置投影写错目录（Windows 实机复现）

2026-12-27 13:55–13:58 CST；Parallels `Windows 11`。环境为 **Windows 11 ARM64 + x64 模拟层**
（Python 3.12.10 AMD64，无 AVX）；安装根 `C:\kb60\知识中枢-2.0.60`（已官方升级到 2.0.67），
测试知识根 `C:\kb-root60`。真实 Windows 内核/文件系统/服务进程，不是 POSIX 模拟 `os.name='nt'`。
本轮无生产数据参与，未改 Mac 生产。

## 一、现象（2.0.67，修复前）

真实服务由 `windows\kbctl.py start/restart` 启动。实际服务解释器链里：

- `KB_ROOT=C:\kb60\知识中枢-2.0.60`（`windows/settings.apply_to_env()` 设定的程序/旧仓库根）
- `KB_DATA_DIR=C:\kb-root60\系统数据`（知识根的数据目录）
- 旧 worker 的 `config.LLM_CONFIG` / `model_manager.CFG` / `config_manager.CFG` 全部指向
  `C:\kb-root60\系统数据\config\{models,system}.json`（见 `s705-config-paths.txt`）。

用真实产品设置 API（`http://127.0.0.1:8771/api/product/settings/models/default`，请求头
`X-KB-Shell: 1`）把默认模型 `deepseek-flash` → `deepseek-v4-pro` → 再恢复 `deepseek-flash`：

| 路径 | 切换前 | 切到 v4-pro | 恢复 flash |
|---|---|---|---|
| 知识根 `系统数据/config/models.json` | 存在，672 B，mtime 11:22:10 | **未变** | 未变 |
| 知识根 `系统数据/config/system.json` | **不存在** | **未产生** | 未产生 |
| 程序目录 `data/config/models.json` | 存在，464 B | mtime 变 13:56:08（内容 hash 不变，仅重写） | mtime 再变 |
| 程序目录 `data/config/system.json` | `ai.model=deepseek-flash` | `ai.model=deepseek-v4-pro` | `ai.model=deepseek-flash` |

原始输出：`s705-before-projection-toggle.txt`。也就是说，用户在智能写作设置中改默认模型时，
**只有程序目录下的兼容投影在变**；旧知识维护 worker 读取的知识根配置从未更新，且根下
`system.json` 不存在。旧 worker `http://127.0.0.1:8770/api/config` 的 `ai.model` 也因根文件
未被写入而不会跟随。

## 二、根因

- S-616 之后，知识维护 worker 的模型配置路径是 `KB_DATA_DIR/config/models.json` 与
  `KB_DATA_DIR/config/system.json`；Windows 实际 `KB_DATA_DIR=C:\kb-root60\系统数据`。
- `kb-next/src/langbot/pkg/product/settings/__init__.py` 的 `load_settings()` 把
  `KB_ROOT` 解析为程序/旧仓库根（Windows `repo_root().parent`），把 `KB_DATA_DIR` 解析为
  知识根的 `系统数据`；`apply_to_env()` 把两者写进进程环境。
- `kb-next/src/langbot/pkg/product/settings/legacy_projection.py::render_legacy_worker_config()`
  未传 `legacy_root` 时用 `KB_ROOT`（或 `.`）作为根，再用 `legacy_root / 'data/config'`
  拼路径；于是写到 `C:\kb60\知识中枢-2.0.60\data\config`，而不是
  `C:\kb-root60\系统数据\config`。同一逻辑在 macOS/Linux 知识根模式下也会把程序/仓库根
  当成数据根；旧无知识根的布局中两者碰巧相同，故长期未暴露。
- 附带影响：被写进程序目录的 `data/` 被 Windows 卸载器的旧布局保护规则看到，
  `--remove-program` 会以“程序目录里有旧布局 data\ 数据”拒绝（另一条独立的卸载器
  S-706 见 `s706-windows-uninstaller-selflock.md`）。

## 三、修法（候选已覆盖验证）

- `legacy_projection` 新增 `_default_config_dir()`：未传 `legacy_root` 时从 `KB_DATA_DIR`
  取配置目录（兼容 `KB_DATA_ROOT`、`RAG_DATA_DIR`，都未设时回退旧布局
  `KB_ROOT/data/config`）。显式传入 `legacy_root` 的脚本/迁移/测试调用保持原有
  `<legacy_root>/data/config` 语义。
- 加密密钥辅助函数改为接收明确的 `config_dir`（`encrypt_legacy_key` / `decrypt_legacy_key`
  仍保留原签名，内部委托新函数），投影的读写与 `.models_secret` 都落在实际配置目录。
- 新增回归 `kb-next/tests/product/test_step12b_projection_data_root.py`：设置
  `KB_ROOT=<repo>`、`KB_DATA_DIR=<root>/系统数据`，不传 `legacy_root`，断言只写
  `KB_DATA_DIR/config`、不再写 `KB_ROOT/data/config`。

## 四、验证

- 新增回归在旧 HEAD 临时 worktree **1 failed**：结果路径为
  `repo/data/config/models.json`，期望 `kb-root/系统数据/config/models.json`；修后
  **1 passed**。相关 `test_step12b_settings.py` 7 passed；定向 9 passed。
- 完整门禁：S-705 单独修后 **1643 + 180 passed**（hv `kb-check-2068-pre`，65s / 0.94GB / rc0）；
  S-706 合并后 **1644 + 180 passed**（hv `kb-check-2068-s705-s706`，61s / 0.87GB / rc0）。
- 真实 Windows 覆盖候选 `legacy_projection.py` 后 `kbctl.py restart` 成功（四服务健康；
  `s705-overlay-restart.txt`，文件 sha 由 `e7a56d67…` 变 `58ed0946…`）。再切默认模型：
  - 根 `系统数据/config/models.json` 在切换后更新为 464 B / `79672476…`，根
    `系统数据/config/system.json` 首次出现并写 `ai.model=deepseek-v4-pro`；恢复后回到
    `deepseek-flash`（`s705-after-fix-projection-toggle.txt`）；
  - 程序目录 `data/config` 的 mtime 不再变；
  - 旧 worker `http://127.0.0.1:8770/api/config` 读回：恢复前 flash → 切 v4-pro → 恢复后 flash，
    产品默认模型也回到 `b57d4798…`（`s705-old-worker-model-after-fix.txt`）。
- 环境读回：`s705-agent-env.txt` 显示当前 agent 进程 cwd 为 `...\kb-next`、`KB_ROOT` 为
  程序根、`KB_DATA_DIR` 为知识根 `C:\kb-root60\系统数据`；`s705-config-paths.txt` 显示旧 worker
  读 `知识根\系统数据\config`。

## 五、边界

- 本轮仍为 Windows 11 ARM64 + x64 模拟层、无 AVX；真正 x86-64/Windows 10、真实 OCR
  与完整普通用户流程未验收，A-10 不关闭。S-698 仍只登记；NAS/Hnas 未动。
- 修复只改变默认投影目录；不改产品模型数据库，不改显式 `legacy_root` 调用，也不删除
  既有程序目录下已经遗留的旧投影文件（测试 VM 的旧 `data/config` 保留原状）。
