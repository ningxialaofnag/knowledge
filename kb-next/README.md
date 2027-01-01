# 知识中枢 · kb-next

本目录是知识中枢新智能体的代码与测试。自 2026-12-21 起已作为 `rag-stack/kb-next/` 同仓子树并入发布树，随根仓一起交付，不能单独发布。

| 项 | 值 |
|---|---|
| 产品版本 | **2.0.0**（2026-12-25 整座个人版升级收口；与根仓统一；生产已切 2.0.0） |
| 上游 | LangBot v4.12.3，commit `df40f3d9e209f8bd3f2ad08bc26d296103fa6da8` |
| 运行时 | uv 托管 Python 3.12.16 |
| 开发端口 | `127.0.0.1:18765` |
| 当前阶段 | 已并入发布树；2.0.0 版本/文档已收口，生产已切 2.0.0（T6-3）；T6-4 交付完成（工程交付），P6 阶段门 PASS；见根仓 `docs/HANDOFF.md` |

## 当前能做什么

- `GET /`：产品用户壳。智能写作、知识概览、语义检索、只读文档库、深色知识星图、知识设置。
- `GET /writing`：智能写作（旧 `/agent` 302 到这里）；会话、资料区、附件、流式写作与产物下载。
- `src/kb_core/`：检索/问答/统计/写作门禁/资料/26 个内置工具，纯 Python 内核；同进程接入，模型调用只走 `kb_core.model_port`。
- `GET /api/knowledge/*`、`/api/search`、`/api/chat/*`、`/api/agent/materials*`、`/api/nebula*`：用户壳所需知识、对话、资料与星图接口；`/api/config` 只读写知识侧白名单字段。
- `/admin`、`/admin/`、旧 `/api/v1/*`、`/mcp`、`/api/im/*`、`/api/update/*` 一律 404；本 fork 不挂 LangBot React 管理端。
- `src/langbot/pkg/product/web_user/`：第 16 步迁移的 Quart 用户壳（模板/静态资源在 `templates_user/`、`static_user/`）；旧 `main.html` 的页面结构、浅色外壳与深色星图样式保留。
- `main.py`：按手册 3.3 先装配 `KB_*`/`LANGBOT_DATA_ROOT`/`API__HOST/PORT`，再进入完整 `langbot.__main__.main()`；用户壳、产品 API、渠道与 Agent 同进程。
- `gateway/kb_gateway.py`：飞牛入口 Unix socket 网关（第 20 步切生产）。
- 文件管理（第三步）按用户要求暂缓；旧站 197 条路由去向见 `docs/ROUTE-MAP.md`。
- 开发检索需要向量模型：`scripts/kbp.sh` 默认指向旧仓库只读模型目录；生产由部署配置显式给出 `KB_MODEL_PATH`/`KB_ONNX_MODEL`，缺失时 `/api/search` 如实返回 503。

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
  pkg/product/                产品胶水：知识服务、对话/写作、渠道、设置与用户壳
  pkg/agent/native/localagent LocalAgent 0.2.22 源码副本
sdk/                          LangBot Plugin SDK 0.7.36
src/kb_core/                  第 3 步抽离的纯知识内核（68 个 py，26 个工具）
src/native_probe/             第 0 步 V0A 原型适配（第 6 步收编）
gateway/kb_gateway.py         飞牛入口 Unix socket 网关（第 20 步切生产）
main.py                       产品入口（完整 LangBot boot + 产品用户壳）
builtin/                      第 9 步迁入 11 Skill / 8 模板 / 规则 / 写 profile
tests/{product,native_agent,kb_core,legacy}  当前验收
docs/                         施工计划、UPSTREAM、许可/品牌清单、证据
scripts/{check.sh,kbp.sh}     V1 与开发启停
tools/                        V0A 冒烟、上游品牌/外链与第三方包扫描
```

## 边界

- 不在本仓库写旧 `rag-stack/data`；本仓库不包含 `web/`（LangBot React 管理端）。
- 用户壳：`/`、`/writing`（智能写作）、知识概览、语义检索、只读文档库、深色知识星图、知识设置；`/agent` 302 到 `/writing`。
- 文件管理（第三步）按用户要求暂缓；本步文档库只读。旧管理入口与页面去向见 `docs/ROUTE-MAP.md`。
- 开发/验收写操作只进 `kb-next-dev` 根（`../kb-next-dev`）；生产 profile 在第 19/20 步前不启用。
- 未过当前步骤门禁，不进入下一步；证据写 `docs/evidence/step-<n>/`。
- 规范与硬规矩见 `AGENTS.md`；当前施工控制文件见 `docs/施工计划-第二步智能体改版.md`。
- 许可：产品 CC BY-NC 4.0（见 `LICENSE`，禁止商用），第三方见 `THIRD-PARTY-NOTICES.md`；
  插件/技能安装准入见 `docs/EXTENSION-LICENSE-POLICY.md`。
