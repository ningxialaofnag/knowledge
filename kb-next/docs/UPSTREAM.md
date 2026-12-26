# 上游基线（UPSTREAM）

| 项 | 值 |
|---|---|
| 上游仓库 | https://github.com/langbot-app/LangBot |
| 上游版本 | v4.12.3 |
| 上游 commit | `df40f3d9e209f8bd3f2ad08bc26d296103fa6da8` |
| 导入日期 | 2026-12-19 |
| 上游许可 | Apache-2.0（`LICENSES/LangBot-Apache-2.0.txt`） |
| LocalAgent | 0.2.22（同仓库 `plugins/Runner/LocalAgent`；本仓库只保留 `src/langbot/pkg/agent/native/localagent/` 下的 `manifest.yaml` 与 `components/runner/default.yaml`） |
| LangBot Plugin SDK | `langbot-plugin` 0.7.36（`sdk/`，Apache-2.0） |
| 产品版本 | 2.0.26（2026-12-25 与发布树统一；此前 1.6.6、1.6.5、0.0.111、1.0.0-rc.1 为历史号） |

## 1. 导入内容

- `src/langbot/`：上游 `src/langbot/` 全树，1547 个文件（含模板、持久化迁移、平台适配、模型/工具、HTTP 控制器等）。
- `sdk/`：上游 `sdk/` 全树，606 个文件（SDK/CLI/Plugin Runtime 源码、测试、许可）。
- `src/langbot/pkg/agent/native/localagent/`：上游 LocalAgent 0.2.22 的 `manifest.yaml` 与 `components/runner/default.yaml`（供内置 Runner 描述符与版本校验）；`pkg/rag.py`、tests、readme 等旧源码副本 2026-12-22 已移除，git 历史可查（A-38）。
- `LICENSES/LangBot-Apache-2.0.txt`、`LICENSES/LangBot-Plugin-SDK-Apache-2.0.txt`：上游 `LICENSE` 与 `sdk/LICENSE` 原文。
- 第 0 步 `kb-next-step0` 的原型（`src/native_probe/`）、`tools/smoke_native_core.py` 与证据，迁入本仓库；原型在 `src/native_probe`，第 6 步再移入 `pkg/agent/native`。

## 2. 未导入内容及原因

| 未导入 | 原因 |
|---|---|
| `web/`（LangBot React 管理端） | v1.2 决定不构建/不挂载 LangBot React；第 17 步用自研固定表单六节替代 |
| 其他 `plugins/` | 第 2 步只带入原生 Runner 所需的 LocalAgent；其他插件不进入产品 |
| `desktop/`、`docker/`、`docs/`、`*.md` 顶层文档、`.github/` 等 | 不是第 2 步运行源码；需要时按步骤取用，不在本步扩大范围 |

因此 `/admin/` 没有路由，`/admin`、`/api/v1/*`、`/mcp` 在本步返回 404；上游 HTTP 控制器尚未挂载。

## 3. 本仓库对上游的改动（截至第 18 步）

| 文件 | 改动 | 原因 |
|---|---|---|
| `src/langbot/__init__.py` | 版本读取从 `langbot` distribution 改为 `knowledgehub`（找不到时回退 `2.0.26`） | 产品包名与旧 LangBot 区分，避免安装元数据缺失时报错 |
| `src/langbot/templates/config.yaml` | `space.url` / `models_gateway_api_url` / `oauth_authorize_url` 置空；关闭 models service、release check、telemetry、execution trace、plugin marketplace 与 GitHub mirror | 手册要求第 2 步先断云/遥测/市场默认值，第 12 步再删代码 |
| `src/langbot/pkg/product/**` | 新增产品胶水与最小核心 | 本步交付 |
| `src/native_probe/**`、`tools/smoke_native_core.py` | 第 0 步原型迁入，路径/元数据适配 | 0-7 要求 |
| `src/langbot/pkg/plugin/compatibility.py` | 兼容性比较改用 `UPSTREAM_VERSION`（v4.12.3）而非产品版本 0.1.x | 插件 manifest 的 compatibility 声明针对上游 LangBot 4.x；第 18 步需要真实安装开源插件 |
| `src/langbot/pkg/plugin/certification.py` | 本地部署 `mode=local` 按 OSS 处理 | `DeploymentMode` 只有 cloud/oss；不映射会导致第 18 步本地 `.lbpkg` 安装报 `'local' is not a valid DeploymentMode` |
| `src/langbot/pkg/plugin/handler.py` | OSS 兼容上下文判断接受 `local` | 与上一行一致，避免本地部署的旧插件上下文被误拒 |
| `src/langbot/pkg/plugin/connector.py` | 新增 `set_plugin_enabled()` | 扩展中心需要对已装插件启用/停用并应用到 Plugin Runtime；上游只提供安装/删除，没有启停入口 |
| `src/langbot/pkg/product/extensions.py`、`product/settings/extensions_api.py`、`builtin/extensions.json` | 新增扩展中心：静态目录校验、Release/仓库解析、本地 `.lbpkg` 与 Skill zip、启停/卸载/挂接对话助手、许可清单 | 第 18 步交付；不改写上游插件安装主流程，只在产品层做来源与许可/权限门禁 |

除此之外上游文件未手工修改；LocalAgent 只保留上述两个 manifest 文件、内容未改。`src/langbot/templates/config.yaml` 里仍有 `banner.dedicated_url`/`repository_url` 等品牌链接（banner 已关闭，且将在第 12 步清理）；完整清单见 `docs/BRAND-EXTERNAL-LIST.md`。

## 4. 复核命令

```bash
git rev-parse HEAD                         # 本仓库 commit
git -C /vol2/@appdata/trim.knowledgehub/langbot-research/LangBot rev-parse HEAD
# df40f3d9e209f8bd3f2ad08bc26d296103fa6da8
grep -n '^version = "0.7.36"' sdk/pyproject.toml
grep -n 'version: 0.2.22' src/langbot/pkg/agent/native/localagent/manifest.yaml
./scripts/check.sh
```

## 5. 后续升级原则

- 先固定新上游 tag/commit，按文件对比本仓库自有修改，再逐项迁移；不直接覆盖。
- 每次上游升级必须更新本文件、`THIRD-PARTY-NOTICES.md` 与品牌/外链扫描证据。
- 第 10–12 步删除 LangBot 自带 RAG/MCP/云/市场之前，保留上述原始来源可查。
