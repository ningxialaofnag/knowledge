# 第 18 步独立复核（扩展中心、扩展来源与许可检查）

- 复核日期：2026-12-20
- 复核者：`step18-verifier`（只读复核；未改业务代码、未提交、未打 fpk、未推镜像）
- 复核对象：`kb-next` HEAD `9beab6f`（第 18 步：扩展中心）
- 工作目录：`/vol2/@appdata/trim.knowledgehub/kb-next`
- 生产保护：生产 `rag-stack` `8765/8766/8767` 全程未动；复核结束时 `GET http://127.0.0.1:8765/api/about` 仍为 `200`；`rag-stack` `git status --porcelain` 为空；未把测试指向生产数据；未监听/占用 `5300`。复核期间仅写入本文件 `docs/evidence/step-18/review.md`，未改其他文件。

## 结论

**needs_revision**

| 级别 | 数量 |
|---|---:|
| blocker | 0 |
| high | 1 |
| medium | 3 |
| low | 5 |

**理由**：独立复跑的 4 条主命令（`smoke_step18`、`smoke_settings`、`check.sh`、UI audit/matrix）均通过，但静态目录入口的关键路径存在可复现缺陷：**H1 直接 Release 下载把整个 `entry` 字典传给 `_verify_sha256`，导致所有带 `sha256` 的直接 Release 条目必然报 `extension_sha256_invalid`**；默认目录里的 `google-search` 正是这种直接下载地址，因此该 Release 示例条目无法安装。另有 M1（停用后卸载不清理对话助手工具）、M2（插件启动失败仍留下 `enabled=true` 的安装记录）、M3（30–40MB 上传返回 500 且三处上限不一致）需要修正并补测。H1 修复前不应进入第 19 步全量回归。

## 一、独立复跑命令与结果

所有命令在 `kb-next` 工作目录顺序执行，无并发；临时根均为 `/tmp` 下独立目录，不指向生产 `rag-stack` 数据。

### 1. 第 18 步冒烟（真实 boot + Plugin Runtime + Quart test client，临时根）

```bash
.venv/bin/python tools/smoke_step18.py --json --out /tmp/verify-step18-smoke.json
```

结果：`EXIT=0`，`pass=true`，**47/47 checks 全 true**，`BOOT ok in 11.57s runtime=True`，`error=None`。
覆盖项包括真实 Runtime 连接、默认目录 7 项且 `invalid_catalog=[]`、本地 `.lbpkg` 安装/停用/启用/挂接/取消挂接/重挂/卸载、卸载后对话助手工具清理、GitHub/Gitee Release fixture 安装、4 类坏包被拒、Skill zip 安装/缺许可证拒绝/内置不可删除/卸载、许可证清单与路径遍历拒绝、旧市场/后台路由 404。
`5401` 在开跑前空闲，运行结束后已清理 Runtime，`5401` 与 `18765` 均无监听。
日志中的 `Runtime action delete_plugin failed with ValueError` 出现 3 次，对应 `install_plugin` 里 legacy OSS 清理分支（异常在 `connector.py` 内被 debug 捕获），不影响安装/启停/卸载结果；`Skipping non-JSON output on stdio connection` 对应已登记的 S-359。

### 2. 第 17 步设置冒烟（不回归）

```bash
.venv/bin/python tools/smoke_settings.py --out /tmp/verify-step18-settings.json
```

结果：`EXIT=0`，`pass=true`，**28/28 checks 全 true**（schema 六节、模型/对话助手/流程/扩展只读接口、渠道、权限、`/admin/` 与 `/api/v1` 404）。

### 3. 全量静态检查与测试

```bash
./scripts/check.sh
```

结果：`EXIT=0`；`730 passed, 11 warnings`（product + native_agent，含第 18 步单测）+ `54 passed, 4 warnings`（kb_core + legacy）。与证据 `docs/evidence/step-18/check.log` 一致。

### 4. 临时 dev 服务 + UI 巡检

独立临时根：复制 `kb-next-dev/langbot-data`（11MB，dev 数据）与 `kb-next-dev/step-4-kb-root`（658MB，dev 只读测试知识根）到 `/tmp/verify-step18-dev/`；`KB_PROFILE=dev`、`PRODUCT_PORT=18765`、`LANGBOT_DATA_ROOT`/`KB_*` 全部指向该临时根；向量模型只读指向旧仓库 `rag-stack/models`（同 `scripts/kbp.sh` 的 dev 做法，不改旧仓库）。

```bash
.venv/bin/python main.py --host 127.0.0.1 --port 18765 --profile dev
/vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/audit.py \
  --url http://127.0.0.1:18765/ --out /tmp/verify-step18-ui-audit
/vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/matrix.py \
  --url http://127.0.0.1:18765/ --out /tmp/verify-step18-ui-matrix
```

结果：
- `audit.py`：**100 项（20 页 × 5 档）`== FAIL: 0 ==`**，`pass=true`，`failures=[]`，`pages_checked=100`（含 `settings-agent_ext`）。
- `matrix.py`：**100 行（20 页 × 5 档）`FAIL: 0`**，`pass=true`，`rows=100`，所有行 `off=0 errors=0`。
- Playwright 专项（1440×900）：扩展中心 `插件运行时：已启用 · 已连接`、目录 7 项、Skill 12 项、`#agentExtState=已载入`、`console_errors=[]`；关于页许可证按钮 3 个，点击后全文 1780 字符且含 `Apache-2.0`。
- 服务结束后已停止进程与插件 Runtime，确认 `5401/18765` 无监听；临时目录已删除。

### 5. 额外 API/存储/权限实测（同上临时 dev 服务，curl / sqlite）

| 项目 | 请求/方法 | 结果 |
|---|---|---|
| 扩展快照 | `GET /api/product/settings/extensions` | 200；`catalog=7`、`invalid_catalog=[]`、`plugin_runtime={enabled:true,connected:true}`、`skills=12` |
| 旧入口 | `/admin/`、`/admin`、`/api/v1`、`/api/v1/`、`/api/v1/*`、`/api/marketplace`、`/api/market`、`/mcp`、`/mcp/`、`/api/rag`、`/api/pages` | 全部 404；`/agent` 302 到 `/writing` |
| 上传类型 | `.zip` 传 `/extensions/upload`；`.lbpkg` 传 `/skills/upload` | 均 400（`extension_package_invalid` / `extension_skill_invalid`） |
| 坏包 | 非 ZIP 字节命名 `.lbpkg` | 400 `extension_package_invalid`，错误为 `插件包不是有效的 .lbpkg：File is not a zip file`，无主机绝对路径 |
| 路径越界 | Skill zip 内 `../evil/SKILL.md` | 400 `extension_archive_invalid`（越界路径） |
| 许可证路径 | `licenses/..%2FREADME.md`、`licenses/..%2F..%2Fetc%2Fpasswd`、`licenses/LangBot-Apache-2.0.txt`、`licenses/THIRD-PARTY-NOTICES.md` | 前两项 404，后两项 200 且仅返回白名单文件；`%2Fetc%2Fpasswd` 被 Quart 308 规范化，未返回文件内容 |
| 权限门禁 | 上传 `knowledge.read`、`knowledge.vector` 能力包 | 均 400 `extension_permission_rejected` |
| 组件门禁 | 上传 `Parser`、`KnowledgeEngine` 组件包 | 均 400 `extension_component_rejected` |
| 原包保留 | 上传含 `LICENSE`、`NOTICE`、`COPYING.txt` 的 `.lbpkg` | 安装 200；`binary_storages` 中插件产物 `sha256` 与上传字节完全一致（1566 字节，`sha_match=True`），NOTICE/COPYING 原样保留，未改写包 |
| 启停写库 | 停用→启用 `kb-verify/KeepNotice` | `plugin_settings.enabled` 1→0→1、`runtime_revision` 1→2→3；API 工具列表停用时为空、启用时恢复 `["keep"]`，Runtime 已应用 |
| 挂接/写作边界 | `attach role=draft` | 400 `extension_attach_role_unsupported`；`role=chat` 200 后 chat-agent `tools` 含 `keep`，`available_tools` 含 `keep`；流程接口 `allowed_tools` 仍只有内置只读工具（13 项），5 角色 `tools` 仍为空列表 |
| 卸载清理（启用态） | 挂接后直接卸载 `kb-verify/KeepNotice` | 卸载 200，之后 chat-agent `tools` 不含 `keep`（26 项，与初始一致） |
| Skill 上传 | 合法 Skill zip（frontmatter `license: MIT`）、仅 `LICENSE` 文件无 frontmatter license | 均 200；列表 `source=user`、`builtin=false`、`can_delete=true`；`/api/skills/get` 返回 `source=user` |
| Skill 覆盖保护 | 上传 `biaoshu`、`capital-21c` 同名 Skill | 均 400 `extension_builtin`（内置与种子均拒绝覆盖） |
| Skill 无许可 | 无 license 且无 LICENSE 文件 | 400 `extension_license_missing` |
| Skill 卸载 | 删除 `biaoshu`、`capital-21c`、自建 Skill、再次删除自建 Skill | 内置/种子 400 `extension_builtin`；自建 200 后 404 `extension_not_found` |
| 审计 | `langbot-data/logs/settings-audit.jsonl` | 新增记录仅含 `action`/`object`/`fields`（字段名如 `license,permissions,components,source,sha256`、`enabled`、`tools`、`plugin_id`），无值、无密钥 |
| 静态目录坏条目 | 临时目录含 `NOASSERTION`、`Page`、`knowledge.read` 坏条目 | `load_catalog` 只返回合法项 1 条、`invalid` 3 条；`install_entry` 对 3 个坏 id 与不存在 id 均返回 `extension_not_found`，无法安装 |
| 上传大小 | 42MB `.lbpkg`；33MB `.lbpkg` | 42MB 返回 400 `extension_upload_too_large`；33MB 返回 **500** `extension_install_failed：扩展上传安装失败：RequestEntityTooLarge`（见 M3） |
| 外部错误路径 | `main.py` 抛异常的插件（含 `/tmp/secret-path token=abc123` 文本） | 安装 400 `extension_start_failed`，API 错误文案不含路径/密钥（运行时日志中有插件自身输出）；但失败后仍留下 `enabled=true` 安装记录（见 M2） |

## 二、逐项核对表

| 复核要求 | 结论 | 说明 |
|---|---|---|
| 先读 HANDOFF/施工计划/证据 README/ISSUES S-351–S-359 | 已做 | 确认第 18 步口径、S-351–S-359 与已知边界 |
| `builtin/extensions.json` 字段、来源/版本/SPDX 许可/core（上游 v4.12.3）/权限/组件/sha256 | 基本通过，见 L3 | 7 条均通过 `load_catalog`；`core` 用 `UPSTREAM_VERSION=v4.12.3` 校验并拒绝通配符；GoogleSearch 带 `sha256`，`hello-plugin` 仓库条目无 `sha256` 且 `ref=main`（L3） |
| 坏条目只在 `invalid_catalog`、不显示为可安装 | 通过 | 独立脚本：坏条目仅进 `invalid`，`install_entry` 返回 `extension_not_found`；UI `renderCatalog` 只渲染有效 `catalog` |
| 无市场/RAG/MCP/Page/Parser/KnowledgeEngine 类别 | 通过 | 默认目录无这些类别/关键词；旧市场/RAG/MCP 路由 404 |
| 本地 `.lbpkg` 安装/停用/启用/卸载 | 通过 | smoke + 独立 API/DB/运行时验证 |
| 缺许可证、不兼容、`mcp`/`knowledge.*` 权限、Page/Parser/KnowledgeEngine 组件被拒 | 通过 | 独立上传验证全部 400 对应错误码；`inspect_plugin` 只接受 `CAPABILITY_PERMISSIONS` 与 5 类组件 |
| 坏包/路径越界被拒 | 通过 | 非 ZIP、Skill zip `../`、插件归档越界路径均由校验层拒绝；仓库 `subdir`/`ref` 也有校验 |
| 原包版权与 NOTICE 保留 | 通过 | 安装产物在 `binary_storages` 与上传字节 `sha256` 完全一致，NOTICE/COPYING 原样保留 |
| GitHub/Gitee Release fixture 解析/下载/校验/安装 | **部分未覆盖 + H1** | fixture 只覆盖 `/releases/tag/` 页 + GitHub metadata digest；直接 `/releases/download/` 路径从未被测试且实际不可用（H1）；Gitee fixture 无 sha256/digest，实际跳过哈希校验（L1）；正例无法证明不匹配会被拒 |
| 仓库来源 fixture 真正重建 `.lbpkg` 并校验 | 通过（测试覆盖到 resolve+inspect，未到安装） | 单测 `test_resolve_repo_builds_plugin_package` 经真实子进程 `python -I -m langbot.pkg.plugin.github_archive` 重建包并 `inspect_plugin`；默认 `hello-plugin` 条目本体未在无外网环境安装（已如实记录） |
| 本地安装不依赖外部网络 | 通过 | `install_upload → install_plugin_bytes → connector.install_plugin(LOCAL)` 路径无 HTTP 调用；实测在本机仅有本机回环请求时成功，smoke 未使用真实 GitHub/Gitee 网络 |
| 启停入口 `connector.set_plugin_enabled` 写库并应用 Runtime | 通过 | 独立验证 `enabled`/`runtime_revision` 变化，Runtime 工具列表随启停变化；connector 内按 `runtime_revision` 乐观锁更新并应用 desired state |
| 启用等待 | 通过（失败路径见 M2） | `_wait_ready` 调用 `_wait_for_installed_plugin_ready`，成功后才返回；启动失败会如实报 `extension_start_failed`，但未回滚安装记录 |
| 卸载清理对话助手 `allowed_tools` | **启用态通过；停用态失败（M1）** | 启用态卸载后 `keep` 已从 chat-agent `tools` 移除；停用后卸载仍残留 `cleanup_ping` |
| 插件 Tool 挂接/取消挂接对话助手 | 通过 | API 与 Playwright 实测挂接后 chat-agent `tools`/`available_tools` 增加插件工具，取消后移除 |
| 写作角色仍只允许内置只读工具、无越权扩散 | 通过 | 流程 `allowed_tools` 固定 13 项只读；`update_role` 白名单校验；`attach role=draft` 400；插件工具不进入角色工具 |
| Skill zip：SKILL.md 许可证要求、`source=user`、禁止覆盖内置/种子、卸载保护 | 通过 | 缺许可拒绝（含仅 LICENSE 文件可接受）；`source=user`；内置/种子同名拒绝；内置/种子卸载拒绝 |
| API 安全：上传大小/类型限制 | **基本通过，异常返回码问题见 M3** | 类型检查、42MB 拒绝 400；30–40MB 走全局 `MAX_CONTENT_LENGTH` 时被路由宽泛 `except Exception` 捕获返回 500 |
| 许可证/文件路径白名单 | 通过 | 仅 `THIRD-PARTY-NOTICES.md` 与 `LICENSES/*.txt` 可读；`Path(name).name` + 白名单；越界/不存在 404 |
| 错误不泄露密钥/绝对路径 | 通过 | 实测坏包/越界/启动失败错误均无密钥与主机绝对路径（M3 仅透出异常类名 `RequestEntityTooLarge`） |
| 写操作审计只记字段名 | 通过 | `settings-audit.jsonl` 仅 `action`/`object`/`fields`，无字段值 |
| `/admin/`、`/api/v1*`、`/mcp`、市场路径 404 | 通过 | 独立 curl 覆盖 13 个路径，全部 404 |
| UI 320/390/768/1024/1440 可用、无越界/console error | 通过 | audit 100 项 `FAIL:0`；matrix 100 行 `FAIL:0`；含 `settings-agent_ext` 与 `settings-about` |
| 关于页许可证按钮与全文 | 通过 | Playwright：3 个按钮，点击后全文加载含 `Apache-2.0`，console error 0 |
| 失效/离线状态如实提示 | 通过（代码审阅） | 本机 dev Runtime 已连接，页面显示“已启用 · 已连接”；`settings-agent.js` 对 `runtime.enabled=false`、未连接、目录离线动作分别有明确文案（`renderCatalog`/`renderPlugins`/`loadAgentExt`）；未人为断连做浏览器复现 |
| 真实外网安装未执行这一边界如实记录 | 通过 | `docs/HANDOFF.md:76`、`docs/evidence/step-18/README.md:39` 明确写“未执行真实外网 Release 下载”；证据只称 fixture，不冒充真实外网安装 |

## 三、发现明细

### H1（high）：带 `sha256` 的直接 Release 下载必然失败

- 文件：`src/langbot/pkg/product/extensions.py:504`、`src/langbot/pkg/product/extensions.py:512`
- 现象：`_resolve_release_asset` 在直接下载分支调用 `self._verify_sha256(entry, data)`，把整个 `entry` 字典当成 `expected` 传入；`_verify_sha256` 第 544 行要求 `isinstance(expected, str)`，于是必然抛 `ExtensionError('sha256 无效', 'extension_sha256_invalid')`。
- 影响：静态目录中 `google-search`（`builtin/extensions.json:77`，`/releases/download/...` 直接地址，带 sha256）按代码路径永远无法安装；所有要求 sha256 的直接 Release 地址同样不可用。`/releases/attach_files/...` 等非 tag 分支第 504 行同样受影响。
- 复现（独立脚本，无需外网）：

```bash
PYTHONPATH=src .venv/bin/python - <<'PY'
import asyncio
from types import SimpleNamespace
from langbot.pkg.product.extensions import ExtensionCenter, ExtensionError, validate_catalog_entry
base = {'id':'x','name':'X','kind':'plugin','source':'release','provider':'github','version':'1',
        'license':'MIT','core':{'min':'4.12.0','max':'4.12.x'},'permissions':[],
        'components':['Tool'],'description':'d'}
e = validate_catalog_entry({**base, 'url':'https://github.com/acme/g/releases/download/v1/x.lbpkg', 'sha256':'a'*64})
async def fb(u): return b'data'
c = ExtensionCenter(SimpleNamespace(logger=None), catalog_path='/nonexistent', fetch_bytes=fb)
try:
    asyncio.run(c.resolve_entry(e))
except ExtensionError as exc:
    print(exc.code, exc)   # extension_sha256_invalid sha256 无效
PY
```

- 最小修法：`extensions.py:504`、`:512` 改为 `self._verify_sha256(entry['sha256'], data)`（或先取 `expected = entry.get('sha256')` 再校验）；补单测覆盖直接 Release URL 成功与 sha256 不匹配返回 `extension_sha256_mismatch`。

### M1（medium）：停用插件后卸载不清理对话助手 `allowed_tools`

- 文件：`src/langbot/pkg/product/extensions.py:774`（`if setting.enabled:`）；相关清理逻辑 `:1034-1043`
- 现象：先挂接插件工具，再停用插件，然后卸载；`uninstall_plugin` 只在 `setting.enabled` 为真时调用 `get_plugin_info` 并执行 `_detach_chat_tools`，停用态直接跳过，已被删除插件的工具名永久残留于对话助手 `allowed_tools`。
- 复现（临时 dev 服务实测）：

```text
POST /extensions/upload (kb-verify/CleanupTool, tool=cleanup_ping) -> 200
POST /extensions/plugins/kb-verify/CleanupTool/attach {role:chat,enabled:true} -> 200
POST /extensions/plugins/kb-verify/CleanupTool/toggle {enabled:false} -> 200
GET /api/product/settings/chat-agent  -> tools 含 cleanup_ping
DELETE /extensions/plugins/kb-verify/CleanupTool -> 200 removed
GET /api/product/settings/chat-agent  -> tools 仍含 cleanup_ping（27 项，基线 26 项）
```

- 最小修法：卸载清理不要以 `setting.enabled` 为前提；由于停用态 `get_plugin_info` 会走 `_pending_plugin_info` 返回空 components（`connector.py:3168-3174`），应在挂接/安装时持久化该插件 Tool 名（或从已存产物 manifest/组件中解析），卸载时按持久化名单清理；或改为停用时同步从 `allowed_tools` 移除。补停用后卸载的回归用例。

### M2（medium）：插件启动失败后仍留下 `enabled=true` 的安装记录

- 文件：`src/langbot/pkg/product/extensions.py:695-721`（`install_plugin_bytes` 与 `_wait_ready`）；启停同类路径 `:752-764`
- 现象：插件包安装写入成功但 `_wait_ready` 等待启动失败时，抛 `extension_start_failed` 给调用方；此前 `connector.install_plugin` 已持久化 `plugin_settings` 且 `auto_confirm_declared` 置 `enabled=True`。复核用一个启动即抛异常的 `.lbpkg` 实测：API 返回 400 `extension_start_failed`，但扩展列表仍出现 `kb-fail/Boom`（`enabled=true, installed=true, tools=[]`），DB 中 `enabled=1`。UI 文案为“安装失败”，列表却显示“启用”。启停启用路径等待失败同样只报错不回退 `enabled`。
- 复现：构造 `main.py` 抛 `RuntimeError("boom absolute /tmp/secret-path token=abc123")` 的带许可证插件，上传到临时 dev 服务；观察响应 400 `extension_start_failed`，随后 `GET /api/product/settings/extensions` 的 `plugins` 含该插件且 `enabled=true`，`langbot.db` 的 `plugin_settings.enabled=1`。
- 最小修法：`_wait_ready` 失败时回滚：新安装调用 `connector.delete_plugin(author, name)`（或至少 `set_plugin_enabled(..., False)` 并撤销权限快照/记录失败状态），再抛出原始启动失败；启停启用失败时把 `enabled` 回退为 `False` 并应用 Runtime。补“启动失败不应留下可用安装/当前启用状态”的回归用例。

### M3（medium）：30–40MB 上传返回 500，且上传上限三处不一致

- 文件：`src/langbot/pkg/product/settings/extensions_api.py:19`（`MAX_UPLOAD_BYTES=40MB`）、`:42`、`:51`；全局上限 `src/langbot/pkg/api/http/controller/main.py:16`（`MAX_FILE_SIZE=30MB`）、`:68`（`MAX_CONTENT_LENGTH`）；路由宽泛捕获 `extensions_api.py:106-111`/`:178-187`
- 现象：全局 `MAX_CONTENT_LENGTH=30MB` 低于路由声明的 40MB 和包上限 32MB。上传 33MB `.lbpkg` 时，`request.files` 抛 `werkzeug.exceptions.RequestEntityTooLarge`，被路由 `except Exception` 捕获后返回 **500** `extension_install_failed`，错误文案透出异常类名 `RequestEntityTooLarge`；42MB 才由路由预检查返回 400 `extension_upload_too_large`。全局 413/400 errorhandler 被路由的 `except Exception` 绕过。
- 复现：临时 dev 服务 `curl -F file=@33MB.lbpkg .../extensions/upload` → `500 {"code":"extension_install_failed","error":"...RequestEntityTooLarge"}`；`42MB` → `400 extension_upload_too_large`。
- 最小修法：在扩展上传路由开头/`_read_upload` 捕获 `RequestEntityTooLarge` 映射为 400 `extension_upload_too_large`；统一上限（建议以全局 `MAX_FILE_SIZE=30MB` 为唯一基线并同步 `MAX_PACKAGE_BYTES`/`MAX_UPLOAD_BYTES`，或为扩展路由显式配置 `max_content_length` 并测试边界）。

### L1（low）：Release 校验覆盖不足：Gitee 可无摘要安装，正例无法证明不匹配被拒

- 文件：`src/langbot/pkg/product/extensions.py:493-541`、`:693-698`；`tests/product/test_step18_extensions.py:218-266`；`tools/smoke_step18.py:226-258`
- 现象：fixture/静态目录验证中只有 GitHub Release tag 的 metadata `digest` 参与正例校验；Gitee Release fixture 既无 `sha256` 也无 `digest`，`_resolve_release_asset` 在 `expected` 为空时直接跳过 `_verify_sha256` 安装；`validate_catalog_entry` 对 `/releases/tag/` 地址不要求 sha256，若 GitHub metadata 也无 digest 同样跳过。现有测试只跑匹配摘要的正例，无法发现校验被删掉；直接 Release 路线的 sha256 不匹配负例无测试（直接路线还受 H1 影响）。
- 最小修法：静态目录对 release 条目要求 `sha256`（或至少在无 `sha256` 时若 metadata 无 digest 则拒绝，不再静默跳过）；补 Gitee metadata 无 digest 的行为约定测试与 sha256 不匹配拒绝测试；对直接 Release 地址补成功/失败两例。

### L2（low）：Gitee 直接附件 URL 通过目录校验但解析必失败

- 文件：`src/langbot/pkg/product/extensions.py:122-129`（`_validate_url` 允许 `releases/attach_files/...` 带 sha256）、`:263-278`（`_parse_release` 要求路径含 `tag`/`download`）、`:496`、`:500-506`
- 现象：`https://gitee.com/acme/g/releases/attach_files/123/download` + `sha256` 能通过 `validate_catalog_entry`，但 `_resolve_release_asset` 一开始调用 `_parse_release` 就抛 `extension_url_invalid：Release URL 缺少版本标签`，第 500–506 行的“Gitee 等其他 release 附件地址”分支对该 URL 实际不可达。
- 复现：

```bash
PYTHONPATH=src .venv/bin/python - <<'PY'
from langbot.pkg.product.extensions import validate_catalog_entry
base={'id':'x','name':'X','kind':'plugin','source':'release','provider':'gitee','version':'1','license':'MIT',
      'core':{'min':'4.12.0','max':'4.12.x'},'permissions':[],'components':['Tool'],'description':'d'}
print(validate_catalog_entry({**base,'url':'https://gitee.com/acme/g/releases/attach_files/123/download','sha256':'a'*64})['url'])
PY
# 随后 resolve_entry 同 URL 返回 extension_url_invalid（实测见正文）
```

- 最小修法：要么在 `_parse_release` 支持 `attach_files` 并从 entry 读取 tag，要么在 `_validate_url` 拒绝该类直接附件地址（要求目录使用 `/releases/tag/...` 由 API 解析）；保持校验与解析一致并补单测。

### L3（low）：仓库示例条目 `hello-plugin` 使用可变分支 `main` 且无 `sha256`

- 文件：`builtin/extensions.json:90-104`；`src/langbot/pkg/product/extensions.py:733-734`
- 现象：来源为 `repo` 的 `hello-plugin` 使用 `ref: "main"`（可变分支）且未声明 `sha256`；每次安装从 GitHub codeload 拉取当时代码并按 `subdir` 重建，产物不可复现，也无法用 `sha256` 固定；目录登记版本 `0.1.4` 与实际拉取内容可能漂移。仓库来源的 sha256 校验分支（`:733-734`）目前无测试覆盖。
- 最小修法：把 `ref` 固定到 tag 或 commit SHA，并为该条目录补 `sha256`（由固定 ref 重建后登记）；若有意跟踪 `main`，在目录说明与 UI 标注“未固定版本”，并加至少一条 `sha256` 不匹配时拒绝的仓库来源测试。

### L4（low）：临时解压目录清理不完整

- 文件：`src/langbot/pkg/product/extensions.py:281-317`（`_safe_extract_zip` 单根目录时返回 `roots[0]`）、`:564-576`（repo 分支只 `rmtree(root)`）、`:819-847`（Skill 分支只 `rmtree(root)`）
- 现象：`_safe_extract_zip` 在归档只有一个顶层目录时返回该子目录；调用方 `finally` 删除的是子目录而不是外层的 `kb-ext-archive-*` 临时目录，每次仓库/Skill 上传都会在 `/tmp` 留下空目录（外层目录未删）；异常路径另有清理，但正常路径有泄漏。
- 最小修法：`_safe_extract_zip` 同时返回/记录外层临时目录，调用方清理外层；或单根时返回外层目录并在 root 变量上再拼一层，统一 `rmtree` 外层。

### L5（low）：扩展中心前端拼接插件 id 未做 URL 编码

- 文件：`src/langbot/static_user/ui-v2/settings-agent.js:767`、`:776`、`:786`
- 现象：`agentTogglePlugin`/`agentAttachPlugin`/`agentUninstallPlugin` 直接 `'/plugins/' + id + '/toggle'`，未像 `agentDeleteSkill`（`:819`）用 `encodeURIComponent`；`inspect_plugin` 只校验插件 author/name 非空，未限制字符集，若插件 id 含 `?`、`#`、`%` 等字符，路径会被截断或错解。
- 最小修法：对插件 id 按 path 段编码（注意 id 含 `/`，可拆成 author/name 两段分别 `encodeURIComponent`，或后端改为查询/请求体传 id）；或在上传/安装时校验 author/name 字符集。

## 四、其他观察（不计入发现）

- `smoke_step18` 运行日志中 3 次 `Runtime action delete_plugin failed with ValueError` 为 `install_plugin` 的 legacy OSS 清理路径噪声（异常在 connector 内被 debug 吞掉）；3 次安装各出现一次，不影响结果，但可考虑减少日志噪声。
- 真实外网安装按 HANDOFF/证据说明未执行；本复核同样未访问 GitHub/Gitee 外网，Release/仓库路径以 fixture 和本地代码路径验证。修复 H1 后，第 19/20 步在真实部署网络仍需实测一次 `google-search` 与 `hello-plugin` 安装。
- 复核结束后 `5401/18765` 无监听；生产 `8765` 返回 200；`rag-stack` 与 `kb-next` 工作区（除本文件外）均为干净。
