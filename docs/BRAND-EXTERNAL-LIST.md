# 品牌与外链清单（第 2 步基线）

扫描范围：本仓库 `src/langbot/` 与 `sdk/` 的文本文件，共 1960 个文件、18,498,476 字节。机器结果：`docs/evidence/step-2/upstream-refs.json`。复跑：

```bash
.venv/bin/python tools/scan_upstream_refs.py
```

## 1. 品牌/云服务/市场/遥测计数

| 项 | 出现次数 | 文件数 |
|---|---:|---:|
| `LangBot`（品牌写法） | 4812 | 603 |
| `langbot`（标识符/域名） | 5377 | 1108 |
| `langbot.app` | 634 | 257 |
| `space.langbot.app` | 253 | 182 |
| `api.langbot.cloud` | 4 | 4 |
| `github.com/langbot-app` | 96 | 55 |
| `market` / `marketplace` | 579 | 138 |
| `telemetry` | 351 | 69 |

主要来源是 LangBot 自带文档目录（`src/langbot/pkg/api/http/service/assistant_skill_catalog/langbot-docs/`）、插件/市场代码、遥测代码和平台适配注释。这些是第 10–12 步的清理对象；第 2 步只做清单和默认值断开，不提前删功能。

## 2. 外部主机（按出现次数前 15）

| 主机 | 次数 | 文件数 | 备注 |
|---|---:|---:|---|
| langbot.app | 345 | 217 | 文档与安装提示；品牌/外链清理 |
| space.langbot.app | 251 | 182 | 云、市场、OAuth、遥测；第 12 步清退 |
| github.com | 140 | 75 | 上游仓库/插件来源；扩展中心第 18 步按需保留 |
| www.w3.org | 65 | 51 | SVG 命名空间，不是外链 |
| 127.0.0.1 | 53 | 29 | 本机地址 |
| localhost | 51 | 39 | 本机地址 |
| cloud | 39 | 3 | 测试用主机名（`sdk/tests/cli/test_login.py` 等） |
| example.com | 34 | 18 | 测试样例 |
| api.openai.com | 19 | 18 | 模型供应商示例 |
| api.dify.ai | 18 | 17 | 文档样例 |
| api.deepseek.com | 17 | 17 | 模型供应商/文档 |
| api.coze.cn / api.coze.com | 17 / 15 | 17 / 15 | 文档样例 |
| developers.line.biz | 16 | 13 | 平台文档 |
| dify-nginx | 15 | 15 | 文档样例 |

完整机器清单（前 60 个主机，含出现文件示例）见 JSON。`api.langbot.cloud` 的 4 处为：

- `src/langbot/pkg/persistence/mgr.py:1635`（默认值，运行时路径）
- `src/langbot/pkg/render/client.py:27`（默认值，运行时路径）
- `src/langbot/pkg/provider/modelmgr/requesters/spacechatcmpl.yaml:18`（云模型 requester）
- `.../assistant_skill_catalog/.../deploy/settings.txt`（文档）

`space.langbot.app` 在 `space.py`、`groups/plugins.py`、`groups/system.py`、`knowledge/migration.py` 等处仍有代码默认回退；这些控制器在本步未挂载，配置模板也已置空，但代码回退仍须在第 12 步删除。

## 3. 本步已经断开的默认值

`src/langbot/templates/config.yaml`（本仓库修改）：

- `space.url`、`space.models_gateway_api_url`、`space.oauth_authorize_url` 置空；
- `space.disable_models_service` / `disable_release_check` / `disable_telemetry` 置 `true`；
- `space.execution_trace: 'off'`；
- `plugin.enable_marketplace: false`；
- `plugin.github_mirror.enabled: false`。

该配置模板仅作为后续 LangBot boot 的默认生成物；当前最小开发核心不加载它，所以没有实际云请求。

## 4. 管理端与 `/admin`

- 本步**未导入** `web/`，不构建 LangBot React；最小核心无 `/admin` 路由。开发手册 v1.2 的第 2 步交付也明确“不导入/不构建 React 控制台”，与方案 D7 一致。
- 上游 HTTP 控制器的主页逻辑与 `/mcp`、LangBot `/api/v1/*` 均未挂载；V1 测试对 `/admin`、`/admin/`、`/admin/agents`、`/api/v1/*`、`/mcp` 断言 404。
- 第 17 步按 v1.2 的“自研固定表单六节”实现设置，不恢复 LangBot React。

## 5. 后续清理对照

| 步 | 动作 |
|---|---|
| 10 | 删 LangBot 自带 RAG/知识库入口与页面 |
| 11 | 删 MCP 服务端/客户端/路由/配置 |
| 12 | 删 Space/Cloud/遥测/更新/市场/云模型代码，白牌替换品牌/链接/favicon；品牌扫描通过 |
| 17 | 自研设置六节；不引入 LangBot React |

## 6. 产品自有代码

`grep -RInE "LangBot|langbot\\.app|space\\.langbot|api\\.langbot" src/langbot/pkg/product gateway main.py tests` 的命中仅为许可署名（`/api/about`）、版本来源常量、测试断言与文档；没有云服务域名。第二组扫描 `space.langbot.app|api.langbot.cloud|cloud.langbot.app|langbot.cloud` 在产品自有代码/网关/入口/测试中 **0 命中**。证据：`docs/evidence/step-2/product-brand-grep.txt`。
