# 知识中枢 · kb-next

第二步智能体改版的独立产品仓库。旧 `rag-stack` 0.0.109 在切换前继续提供服务；本仓库只在新系统里生长。

| 项 | 值 |
|---|---|
| 产品版本 | `0.1.0-dev.1`（开发期 `0.1.0-dev.N`；用户验收候选 `1.0.0-rc.N`） |
| 上游 | LangBot v4.12.3，commit `df40f3d9e209f8bd3f2ad08bc26d296103fa6da8` |
| 运行时 | uv 托管 Python 3.12.16 |
| 开发端口 | `127.0.0.1:18765` |
| 当前阶段 | 第 3 步：纯知识内核 `kb_core` 已抽离（V3 通过）；`/api/product/status` 仍报 `step-2-minimal-core`，第 4 步接入同进程知识服务 |

## 当前能做什么

- `GET /healthz`、`GET /health`、`GET /api/health`：存活与版本。
- `GET /api/version`、`GET /api/about`：产品版本、MIT 许可与 LangBot 署名。
- `GET /api/product/status`：当前阶段与能力开关（知识/Agent/写作/渠道此时均为 `false`）。
- `GET /`：最小占位页（用户壳在第 16 步迁入）。
- `/admin`、`/admin/`、旧 `/api/v1/*`、`/mcp` 一律 404；本 fork 不挂 LangBot React 管理端。
- `gateway/kb_gateway.py` 已从旧仓库迁入（Unix socket → 127.0.0.1:`PRODUCT_PORT`，默认 8765；开发用 18765）。生产系统单元在第 20 步落盘，本步未安装/未启动网关服务。
- `src/kb_core/`：检索/问答/统计/写作门禁/资料/26 个内置工具，纯 Python 内核；不 import Flask/Quart/LangBot，不读旧 `models.json`，模型调用只走 `kb_core.model_port`。当前尚未接到产品的 HTTP/Agent 入口（第 4/5/6 步接入）。

已导入 LangBot 源、SDK、LocalAgent 0.2.22 与许可证；第 0 步 V0A 原型、测试和证据已迁入。`kb_core` 已在第 3 步抽离，原生 Runner 收编在第 6 步。

## 快速命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next
uv sync                       # 首次：Python 3.12 venv + 依赖
./scripts/check.sh            # V1/V3：compileall + ruff + pytest
./scripts/kbp.sh up           # 启动开发核心（127.0.0.1:18765）
curl -fsS http://127.0.0.1:18765/healthz
./scripts/kbp.sh status
./scripts/kbp.sh down

# V3 知识内核回归与边界
/vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv run --frozen pytest tests/kb_core tests/legacy -q
/vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv run --frozen python tools/check_no_flask.py
```

第 0 步 V0A 复跑（进程内真实 AgentLoop + 脚本模型；不加 `--real` 不访问模型供应商）：

```bash
uv run --frozen python tools/smoke_native_core.py --no-plugin-runtime \
  --kb-root /vol2/@appdata/trim.knowledgehub/kb-next-dev/step-2-native \
  --evidence-dir docs/evidence/step-2
```

## 目录

```text
src/langbot/                  LangBot v4.12.3 自有分支（裁剪/接入逐步进行）
  pkg/product/                产品胶水；当前为最小开发核心
  pkg/agent/native/localagent LocalAgent 0.2.22 源码副本
sdk/                          LangBot Plugin SDK 0.7.36
src/kb_core/                  第 3 步抽离的纯知识内核（68 个 py，26 个工具）
src/native_probe/             第 0 步 V0A 原型适配（第 6 步收编）
gateway/kb_gateway.py         飞牛入口 Unix socket 网关（第 20 步切生产）
main.py                       产品入口（第 6 步前先起最小核心）
builtin/                      第 9 步迁入 11 Skill / 8 模板 / 规则 / 写 profile
tests/{product,native_agent,kb_core,legacy}  当前验收
docs/                         施工计划、UPSTREAM、许可/品牌清单、证据
scripts/{check.sh,kbp.sh}     V1 与开发启停
tools/                        V0A 冒烟、上游品牌/外链与第三方包扫描
```

## 边界

- 不在本仓库写旧 `rag-stack/data`；本仓库不包含 `web/`（LangBot React 管理端）。
- 开发/验收写操作只进 `kb-next-dev` 根（`../kb-next-dev`）；生产 profile 在第 19/20 步前不启用。
- 未过当前步骤门禁，不进入下一步；证据写 `docs/evidence/step-<n>/`。
- 规范与硬规矩见 `AGENTS.md`；当前施工控制文件见 `docs/施工计划-第二步智能体改版.md`。
- 许可：产品 MIT（见 `LICENSE`），第三方见 `THIRD-PARTY-NOTICES.md`。
