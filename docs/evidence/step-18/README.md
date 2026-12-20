# 第 18 步证据：扩展中心、扩展来源与许可检查

日期：2026-12-20。只改 `kb-next`；生产 `rag-stack`、旧 8765 未动；未打 fpk、未推镜像。

## 交付

- **静态目录** `builtin/extensions.json`：5 个内置核心扩展 + 2 个开源 GitHub 示例（GoogleSearch Release、HelloPlugin 仓库）；字段含 id/name/kind/source/provider/url/ref/version/license/core/permissions/components/description/icon/sha256。加载时逐项校验，失败条目只进入 `invalid_catalog`，不作为可安装项。
- **扩展服务** `src/langbot/pkg/product/extensions.py`：
  - Release 来源：GitHub `api.github.com/repos/<o>/<r>/releases/tags/<tag>`、Gitee `gitee.com/api/v5/repos/<o>/<r>/releases/<tag>` 解析 `.lbpkg` 附件；所有 Release 条目必须带 sha256，直接资源或 API 解析后都校验；仓库条目可带固定 ref + sha256（HelloPlugin 已固定 commit `97678d96...`，重建后 zip 做固定时间戳规范化，sha256 `5588e7a7...`）。
  - 仓库来源：GitHub codeload/Gitee archive 下载后按 `subdir`、`ref` 重新构建 `.lbpkg`；拒绝无 manifest / 越界路径 / 超限归档。
  - 本地 `.lbpkg` 上传；Skill `.zip` 上传（要求 frontmatter license 或 LICENSE，统一登记 source=user，禁止覆盖内置/种子 Skill）。
  - 安装前拒绝：缺许可证、与当前上游内核（v4.12.3）不兼容、请求 `mcp`/knowledge.* 等已清退权限、包含 Page/Parser/KnowledgeEngine 组件；原包不改写，保留版权与 NOTICE。
  - 启停/卸载走 Plugin Runtime 安装状态；启用时等待插件真正注册；卸载时把该插件 Tool 从对话助手工具白名单移除；可把插件 Tool 挂接/取消挂接到对话助手。写作角色仍只允许内置只读工具，不从插件挂接。
  - 许可证文件读取：`THIRD-PARTY-NOTICES.md`、`LICENSES/*.txt`，只允许白名单文件名。
- **API**（产品域，`extensions_api.py`）：
  - `GET /api/product/settings/extensions`（目录、已装插件/Skill、运行时状态、校验失败条目）
  - `POST /api/product/settings/extensions/install`（静态目录条目）
  - `POST /api/product/settings/extensions/upload`（本地 .lbpkg）
  - `POST /api/product/settings/extensions/plugins/<id>/toggle|attach`
  - `DELETE /api/product/settings/extensions/plugins/<id>`
  - `POST /api/product/settings/extensions/skills/upload`、`DELETE /api/product/settings/extensions/skills/<name>`
  - `GET /api/product/settings/extensions/licenses[/<name>]`
- **UI**：系统设置 → 智能体 → 插件与 Skill 变为扩展中心：运行时状态、扩展目录（许可/兼容/权限/组件/sha256）、已装插件（启停、挂接对话助手、卸载）、本地 .lbpkg / Skill zip 上传、Skill 列表；关于页增加许可证与第三方清单按钮及全文阅读。
- **核心补丁**（记录在 `docs/UPSTREAM.md`）：插件兼容性按上游 `UPSTREAM_VERSION`（v4.12.3）比较；本地部署 `mode=local` 按 OSS 处理；connector 新增 `set_plugin_enabled()`；对话助手可用工具合并 Plugin Runtime 的 Tool；开发/生产默认启用 Plugin Runtime（`entry.py` 不再强制 `PLUGIN__ENABLE=false`，Box 开发仍默认关闭）。
- **第三方登记**：`THIRD-PARTY-NOTICES.md` 增加扩展中心来源登记与许可规则。

## 验证

- `tools/smoke_step18.py`：真实 boot + Plugin Runtime + Quart test client，**53/53 checks pass**（`smoke.json`，含 runtime 连接、默认目录 7 项、本地 .lbpkg 安装/启停/挂接/重挂/停用后卸载清理对话助手工具、GitHub tag Release / 直接 Release / Gitee Release fixture 安装、4 类坏包被拒、启动失败回滚、31MB 上传 400、Skill zip 安装/无许可被拒/内置不可卸载/卸载、许可清单与路径拒绝、无市场/旧后台路由）。
- `tools/smoke_settings.py`：第 17 步设置冒烟 **28/28** 仍通过。
- `./scripts/check.sh` EXIT=0：**733 passed + 54 passed**（`check.log`；新增 `tests/product/test_step18_extensions.py` 10 项与第 17 步 8 项）。
- UI 全量：20 页 × 5 档 = **100 项 FAIL:0**，`matrix` 同 100 项 FAIL:0（`ui-audit/`、`ui-matrix/`、`ui-*.log`）。
- 浏览器交互（1440×900，真实 dev 服务 + 临时根）：静态目录 7 项；上传本地 .lbpkg、显示工具 `ui_ping`、挂接对话助手后 chat-agent `tools` 含 `ui_ping`、取消挂接、卸载、关于页许可证按钮与全文；`page_errors=[]`、`console_errors=[]`（`ui-interactions.json`）。
- 生产保护：`GET http://127.0.0.1:8765/api/about` 200；`rag-stack` 未改业务代码/数据/服务。
- 旧入口：`/admin/`、`/api/v1`、`/api/v1/marketplace`、`/api/marketplace` 全部 404。

## 已知边界（不藏）

- **真实外网路径**：本步 smoke 使用 GitHub/Gitee fixture；第 2 轮独立复核已实际从 GitHub 外网下载默认 `google-search` 与 `hello-plugin` 并安装成功（sha256 与目录一致）。生产部署前的最终网络核对仍可在第 19/20 步顺带复跑。
- **Box 沙箱**：代码保留，开发环境仍默认关闭（本机无 Docker 沙箱）；生产由部署配置决定，第 19 步回归覆盖。
- **角色挂接范围**：插件 Tool 只挂接对话助手；写作角色固定五角色并继续只允许内置只读工具，这是安全边界，不是遗漏。
- **运行时日志残余**：上游 Plugin Runtime 在 stdio 控制通道偶发非 JSON 输出并被跳过；安装/启停/挂接结果不受影响，作为低风险观察项记录，待第 19 步回归确认是否需要上游跟进。
- **市场/RAG/MCP/Page**：静态目录不收录；安装前拒绝相关权限与组件；旧市场/RAG/MCP 路由保持 404。

## 独立复核第 1 轮与修复

- `docs/evidence/step-18/review.md`：第 1 轮结论 **needs_revision**（0 blocker / 1 high / 3 medium / 5 low）。
- `docs/evidence/step-18/review-2.md`：第 2 轮结论 **pass**（0 blocker / 0 high / 0 medium / 1 low）。
- 已修：H1 直接 Release 把 `entry` 传给 sha 校验；M1 停用后卸载不清理对话助手工具；M2 启动失败残留 `enabled=true`；M3 30–40MB 上传 500 且三处上限不一致；L1–L5（Release 必填 sha、Gitee attach_files 解析、仓库固定 commit+sha、临时目录清理、前端 id URL 编码）。
- 修复后复验：smoke_step18 **53/53**、smoke_settings **28/28**、check.sh **733 passed + 54 passed** EXIT=0、UI audit/matrix 各 100 项 FAIL:0、浏览器交互通过（`page_errors=[]`/`console_errors=[]`）；台账 S-360–S-368。
- 第 2 轮独立复核 **pass**：H1/M1–M3/L1–L5 逐项闭合；独立复跑数字一致；新增 1 条 low（构建临时目录残留，S-369）已修。真实外网安装默认 `google-search` 与 `hello-plugin` 成功（sha 与目录一致）。
