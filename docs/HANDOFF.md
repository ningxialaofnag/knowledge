# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 14:43**（产品版本 0.1.0-dev.1）

## 当前状态

- **第 2 步 V1 + G1 通过**：`kb-next` 已建立，LangBot v4.12.3 源/SDK/LocalAgent/许可已导入，Python 3.12.16 + uv 独立环境，最小开发核心可在 `127.0.0.1:18765` 启动。
- G1：产品分支可启动；许可/品牌/外链清单完成。
- 旧 `rag-stack` 0.0.109 仍在生产运行；本步未改旧业务代码/数据/服务/入口，未打 fpk，未推镜像。

## 本步交付

| 项 | 结果 |
|---|---|
| 仓库 | `/vol2/@appdata/trim.knowledgehub/kb-next`（独立 git，`main`） |
| 上游 | v4.12.3，commit `df40f3d9e209f8bd3f2ad08bc26d296103fa6da8` |
| 导入 | `src/langbot` 1547 文件、`sdk` 606 文件、LocalAgent 0.2.22（71 文件） |
| V1 | `./scripts/check.sh`：compileall + ruff + pytest 16 passed；`docs/evidence/step-2/v1-check.txt` |
| 启动 | `/healthz` / `/health` / `/api/health` / `/api/version` / `/api/about` / `/api/product/status` / `/` 200；`/admin`、`/admin/`、`/api/v1/*`、`/mcp` 404；`docs/evidence/step-2/http.txt` |
| 网关 | `gateway/kb_gateway.py` 已迁入；开发转发测试通过（Unix socket → 127.0.0.1:18765，前缀可转）；未安装/未启 systemd 单元 |
| 第 0 步带入 | 原型在 `src/native_probe`，测试在 `tests/native_agent`；V0A 脚本模型 4 场景复跑通过；`docs/evidence/step-2/native-core/` |
| 许可 | 产品 MIT；LangBot/SDK Apache-2.0 原文；`THIRD-PARTY-NOTICES.md`、`docs/THIRD-PARTY-INVENTORY.md`（78 包，0 unknown） |
| 品牌/外链 | `docs/BRAND-EXTERNAL-LIST.md`、`docs/evidence/step-2/upstream-refs.json`；扫描 1960 文件 |
| 云默认值 | 配置模板 `space.*` 置空，models/release/telemetry/execution trace/marketplace/GitHub mirror 关闭 |

## 当前已知 / 偏差

- `/api/v1/*`、`/mcp` 当前只是未挂载，不是已清退；第 10/11 步在替代能力验证后再删除 LangBot 自带实现。
- 本步没有安装 LangBot 全部依赖，也没有启动 LangBot boot/Plugin Runtime；最小核心不加载上游控制器。完整引擎在后续步骤逐步接入。
- `src/native_probe` 暂为顶层包；第 6 步再移入 `pkg/agent/native`。

## 下一步

**第 3 步**：从旧 `rag-stack` 抽离 `kb_core`（检索/问答/写作/工具等），codemod import、去 Flask/请求上下文、接 `model_port`；V3 回归 + no-flask/no-self-call 扫描；旧版未改。详细验收以 `docs/施工计划-第二步智能体改版.md` 与手册 v1.2 第 5 章为准。
