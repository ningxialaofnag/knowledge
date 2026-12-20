# 第 6 步修复 F-1：补齐真实 boot 依赖并去掉 shim 复验

- 日期：2026-12-19
- 任务：t5（修复 F-1，blocker）
- 结论：**已修复**。`pyproject.toml` 声明 `markdown>=3.6`、`litellm>=1.108.3`，`uv.lock` 已补齐传递依赖；`uv sync --frozen` 与 `./scripts/check.sh` 均 exit 0；在不带 `--deps-shim`、不设 `PYTHONPATH` 的情况下真实 `make_app()` boot 成功，`verify_g2_e2e.py` **PASS True，18/18 检查通过**。最终三项命令均在 t6（F-3/F-4/F-5）落定后的工作树上重跑（2026-12-19 17:57）。

## 1. 改动

### 1.1 `pyproject.toml`

在 `[project].dependencies` 末尾新增（与上游 LangBot `v4.12.3` 的声明一致）：

```toml
    "litellm>=1.108.3",
    "markdown>=3.6",
```

### 1.2 `uv.lock`

执行 `uv lock` 后重新解析 166 个包，新增：

| 直接/传递依赖 | 锁定版本 | 说明 |
|---|---|---|
| `litellm` | 1.114.2 | 满足 `>=1.108.3`，与验收基线 `/tmp/g2-minshim` 所用版本一致 |
| `markdown` | 3.11.4 | 满足 `>=3.6` |
| `boto3` | 1.45.5 | litellm 传递依赖 |
| `botocore` | 1.45.5 | litellm 传递依赖 |
| `cachetools` | 7.3.6 | litellm 传递依赖 |
| `fastuuid` | 0.14.0 | litellm 传递依赖 |
| `importlib-metadata` | 8.9.0 | litellm 传递依赖 |
| `jmespath` | 1.1.0 | boto3/botocore 传递依赖 |
| `s3transfer` | 0.19.4 | boto3 传递依赖 |
| `zipp` | 4.1.2 | importlib-metadata 传递依赖 |

说明：任务清单里的 `litellm_cli` **不是独立发行包**，而是 `litellm` wheel 自带的顶层模块；安装 litellm 后即存在
`.venv/lib/python3.12/site-packages/litellm_cli/__init__.py`。上游 LangBot `v4.12.3` 的 `uv.lock` 同样没有独立的
`litellm_cli` 包条目。`uv.lock` 本次改动为纯新增（177 insertions, 0 deletions）。

未改源码、未改生产数据根，改动范围仅：`pyproject.toml`、`uv.lock`、`docs/evidence/step-6/`。

## 2. 命令与结果

工作目录：`/vol2/@appdata/trim.knowledgehub/kb-next`。本机 `uv` 位于
`/vol2/@appdata/workbuddy/.local/bin/uv`（0.13.15）。

### 2.1 锁文件与安装

```text
$ uv lock
Resolved 166 packages in 1.55s
Added boto3 v1.45.5
Added botocore v1.45.5
Added cachetools v7.3.6
Added fastuuid v0.14.0
Added importlib-metadata v8.9.0
Added jmespath v1.1.0
Added litellm v1.114.2
Added markdown v3.11.4
Added s3transfer v0.19.4
Added zipp v4.1.2
EXIT:0

$ uv lock --check
Resolved 166 packages in 2ms
EXIT:0

$ uv sync --frozen
Installed 11 packages in 384ms
 + boto3==1.45.5
 + botocore==1.45.5
 + cachetools==7.3.6
 + fastuuid==0.14.0
 + importlib-metadata==8.9.0
 + jmespath==1.1.0
 + litellm==1.114.2
 + markdown==3.11.4
 + s3transfer==0.19.4
 + zipp==4.1.2
EXIT:0
```

复跑 `uv sync --frozen` 输出 `Checked 162 packages in 1ms`，exit 0。

实际导入位置（未设置 `PYTHONPATH`，`sys.path` 无 `/tmp` 项）：

```text
markdown 3.11.4  .venv/lib/python3.12/site-packages/markdown/__init__.py
litellm 1.114.2  .venv/lib/python3.12/site-packages/litellm/__init__.py
litellm_cli      .venv/lib/python3.12/site-packages/litellm_cli/__init__.py
```

### 2.2 项目检查

```text
$ ./scripts/check.sh
...
All checks passed!                  # ruff
552 passed, 11 warnings in 18.86s   # tests/product tests/native_agent
53 passed, 4 warnings in 4.28s      # tests/kb_core tests/legacy
EXIT:0
```

结果摘要如上。`check.sh` 使用其内置回退路径 `/vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv`（0.14.0）。

### 2.3 G2 复验（无 shim / 无 PYTHONPATH）

执行前确认 shell 中 `PYTHONPATH` 未设置；命令显式清空 `PYTHONPATH`、`PYTHONHOME`，未传 `--deps-shim`：

```text
$ env -u PYTHONPATH -u PYTHONHOME .venv/bin/python \
    docs/evidence/step-6/verify_g2_e2e.py \
    --out docs/evidence/step-6/verify_g2_e2e_noshim.json
...
RESULT_JSON /vol2/@appdata/trim.knowledgehub/kb-next/docs/evidence/step-6/verify_g2_e2e_noshim.json
PASS True
CHECK boot_ok = True
CHECK plugin_runtime_disabled = True
CHECK model_call_ok = True
CHECK kb_search_called = True
CHECK kb_search_returned_hits = True
CHECK no_local_8765_8766 = True
CHECK no_runner_api_proxy = True
CHECK no_websocket_connections = True
CHECK no_run_runner_rpc = True
CHECK no_mcp_tool_calls = True
CHECK same_process_tool = True
CHECK same_process_model = True
CHECK builtin_invoker_path = True
CHECK native_runner_invoked = True
CHECK no_run_error = True
CHECK ledger_agent_run_written = True
CHECK ledger_events_written = True
CHECK ledger_transcript_written = True
EXIT:0
```

- `verify_g2_e2e_noshim.json`：`pass=true`，`checks` 共 18 项且全部为 `true`；`meta.deps_shim=null`、`meta.python=3.12.16`；`boot_ok=true`；`plugin_runtime.is_enable_plugin=false`。
- **G2-1**：`boot_ok`、`plugin_runtime_disabled`、`same_process_tool`、`same_process_model`、`builtin_invoker_path`、`native_runner_invoked`、`no_run_error` 全部通过；真实 `make_app()` 装配成功。
- **G2-5**：`model_call_ok`、`same_process_model`、`no_runner_api_proxy`、`no_websocket_connections`、`no_run_runner_rpc`、`no_mcp_tool_calls` 全部通过；模型调用经真实 requester 在本进程完成。
- 工具轨迹 1 次 `kb_search`，命中 5 条且结果含「来源：」；RPC 计数均为 0（唯一 socket 连接为环境策略代理 `127.0.0.1:42347`）。
- 本次最终复跑：boot 8.26s，run 4.43s，driver/模型/工具 PID 均为 `4003802`（同进程），2 次模型调用；临时根 `/tmp/kb-next-step6-e2e-j7nyolwi`，知识根 `kb_root_readonly_reused=true`。
- 脚本 stdout 摘要如上；完整 `checks`、`stats`、`run`、`ledger` 均保存在 `verify_g2_e2e_noshim.json`。

## 3. 密钥与数据边界

- 验证只写 `/tmp/kb-next-step6-e2e-j7nyolwi`（临时根）和 `docs/evidence/step-6/verify_g2_e2e_noshim.json`；未写 `kb-next/data`、`rag-stack/data`、`kb-next-dev`，未启动生产服务。
- 旧 `rag-stack/data/config/models.json` 与 `.models_secret` 仅用于进程内解密；证据只记录 `key_loaded=true`，不含密钥。
- 用旧配置实际解密出的密钥扫描 `docs/evidence/step-6/` 全部证据文件：**0 处命中**；`sk-` 形态字符串扫描亦无命中。
- `verify_g2_e2e.py` 未被修改；脚本头部的基线说明描述的是 F-1 修复前状态。

## 4. 证据文件

| 文件 | 用途 |
|---|---|
| `verify_g2_e2e_noshim.json` | 无 shim 复验结果（pass=true，18/18） |
| `boot-fix.md` | 本文件 |
