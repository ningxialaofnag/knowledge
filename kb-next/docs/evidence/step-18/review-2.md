# 第 18 步第 2 轮独立复核（扩展中心修复）

- 复核日期：2026-12-20
- 复核者：`step18-verifier`（只读；未改业务代码、未提交、未打 fpk、未推镜像）
- 复核对象：`kb-next` HEAD `2d470dd`（第 18 步复核修复），对比基 `9beab6f`（第 18 步）
- 工作区：`/vol2/@appdata/trim.knowledgehub/kb-next`（复核前后 `git status --porcelain` 为空，仅新增本文件）
- 生产保护：未改动生产 `8765`/`8766`/`8767` 的代码与数据；复核结束时 `GET http://127.0.0.1:8765/api/about` 仍为 `200`。未查询、未启停 `8766`/`8767`。

## 结论

**pass**

| 级别 | 数量 |
|---|---:|
| blocker | 0 |
| high | 0 |
| medium | 0 |
| low | 1 |

上一轮 `0 blocker / 1 high / 3 medium / 5 low` 中的 1 high、3 medium、5 low 均已在 `2d470dd` 闭合；本轮新发现 1 条 low（仓库重建临时目录仍泄漏，见“五、剩余发现”）。建议**允许进入第 19 步（全量回归与真实用户验收）**。

## 一、独立复跑命令与结果

所有命令在 `kb-next` 工作目录执行，按顺序运行；开跑前 `5401`、`18765` 均空闲。

```bash
.venv/bin/python tools/smoke_step18.py --json --out /tmp/verify-step18-r2-smoke.json
.venv/bin/python tools/smoke_settings.py --out /tmp/verify-step18-r2-settings.json
./scripts/check.sh
.venv/bin/python -m pytest tests/product/test_step18_extensions.py -q
```

结果：

| 命令 | 结果 |
|---|---|
| `smoke_step18.py` | `EXIT=0`，**53/53 checks 全 true**，`pass=true`，真实 boot `11.91s`；结束后 `5401` 已释放 |
| `smoke_settings.py` | `EXIT=0`，**28/28**，`pass=true` |
| `./scripts/check.sh` | `EXIT=0`，**733 passed + 54 passed**，与修复提交声明一致 |
| `test_step18_extensions.py` | **10 passed** |

临时 dev 服务（独立 `/tmp/verify-step18-r2-dev` 根，复制 dev 数据；`KB_PROFILE=dev`、`PRODUCT_PORT=18765`、`LANGBOT_DATA_ROOT`/`KB_*` 全指向临时根；模型只读指向 `rag-stack/models`）：

```bash
.venv/bin/python main.py --host 127.0.0.1 --port 18765 --profile dev
/vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/audit.py \
  --url http://127.0.0.1:18765/ --out /tmp/verify-step18-r2-ui-audit
/vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/matrix.py \
  --url http://127.0.0.1:18765/ --out /tmp/verify-step18-r2-ui-matrix
```

- `audit.py`：**100 项（20 页 × 5 档）`== FAIL: 0 ==`**，`pass=true`，`failures=[]`，`pages_checked=100`。
- `matrix.py`：**100 行（20 页 × 5 档）`FAIL: 0`**，`rows=100`、`pass=true`，全部 `off=0 errors=0`。
- 补充 Playwright（1440×900）：扩展中心显示 `插件运行时`、`已载入`、真实已装 `HelloPlugin`；`page_errors=[]`、`console_errors=[]`。关于页正文可见 `LangBot Apache 2.0`，同样 `page_errors=[]`、`console_errors=[]`（未重复点击许可证全文按钮）。

结束后已停止临时服务与插件 Runtime：`5401`/`18765` 无监听；临时根与复核临时文件已删除；`8765` 仍返回 `200`。

## 二、第 1 轮发现逐项闭合证据

| 项 | 状态 | 独立证据 |
|---|---|---|
| **H1** 直接 Release 把 `entry` 当 sha 校验 | **闭合** | 代码 `extensions.py:530-541` 先校验 `expected` 为 64 位字符串（`:531-533`），直接下载在 `:535-541` 调用 `_verify_sha256(expected, data)`（`:537`），不再传字典。真实外网复核：`.venv/bin/python /tmp/verify_defaults.py`（临时脚本）对默认目录 `google-search` 实际下载 9782 字节，实测 sha256 `26365165…e976` 与目录一致；再在临时 dev 服务 `POST /extensions/install {"id":"google-search"}` 返回 `HTTP 200`、`tools=["google"]`。新增 `test_direct_release_download_verifies_catalog_sha256` 覆盖成功与不匹配；`smoke_step18` 的 `github_direct_release_install_200=true`、`github_direct_release_tools=true`（53/53）。 |
| **M1** 停用后卸载不清理对话助手 `allowed_tools` | **闭合** | `extensions.py:823-843`：启用态优先读 runtime components，取不到时（含停用态）用 `get_installed_plugin_package` 读取已安装 `.lbpkg`，由 `_tool_names_from_package`（`:251-273`）解析 `kind: Tool` 的 `metadata.name`，再 `_detach_chat_tools`。独立真实复核：临时服务安装默认 `google-search` → 挂接 chat（tools 出现 `google`）→ 停用 → 卸载；卸载后 chat-agent tools 为 26 项且不含 `google`，插件列表已无该插件。`smoke_step18` 的 `disable_before_uninstall=true`、`uninstall_detaches_chat_tools=true`。 |
| **M2** 启动失败残留 `enabled=true` 记录 | **闭合** | 新装路径 `extensions.py:711` 记录 `existed_before`；`auto_confirm_declared` 或 `_wait_ready` 失败均调用 `_rollback_startup`（`:736`、`:741`、`:748-758`）：新装 `delete_plugin(delete_data=True)`，已存在则至少 `set_plugin_enabled(False)`。启停启用等待失败在 `:807-815` 回退 `disabled`。独立真实复核：上传启动即抛 `RuntimeError('boom fixture')` 的 `kb-r2/Boom` 包，返回 `HTTP 400`、`code=extension_start_failed`；随后插件列表中无 `kb-r2/Boom`。`smoke_step18` 的 `boom_start_failed_400=true`、`boom_start_failure_rolled_back=true`。启停失败回退由 `test_enable_start_failure_rolls_back_to_disabled`（`tests/...:448`）覆盖；该路径未额外制造真实 Runtime 启停失败做端到端验证。 |
| **M3** 30–40MB 上传 500、上限不一致 | **闭合** | 路由 `extensions_api.py:20-21,44-56`、包上限 `extensions.py:63` 统一为 30MB；全局 `main.py:23-30` 对三个上传路径放行 `MAX_FILE_SIZE + 64KB` 的 multipart 余量；`request.files` 捕获 `RequestEntityTooLarge` 转 `extension_upload_too_large`。独立真实复核：用原始 socket 声明 31MB `Content-Length`，服务返回 `HTTP 400`，正文 `{"code":"extension_upload_too_large","error":"上传文件过大","ok":false}`，不含 `RequestEntityTooLarge`（服务日志同样记录 `400`）。`smoke_step18` 的 `oversize_upload_400=true`。注：用 `curl` 上传 31MB 时服务端提前回 400，curl 在继续写 body 时出现 `EPIPE`；直接用 socket 读到了完整 400 JSON，这是服务端提前拒绝的正常现象。 |
| **L1** Release 未强制 sha、负例缺失 | **闭合** | `_validate_url`（`extensions.py:125-132`）对所有 `source=release` 条目强制 `sha256`；格式校验在 `:205-209`。直接、tag 页、Gitee attach 三条路径都调用 `_verify_sha256`（`:537`、`:570`）。新增/扩展负例：直接 sha 不匹配、Gitee sha 不匹配、仓库 sha 不匹配（`tests/...:267,306,378`）；`smoke_step18` 的 GitHub/Gitee fixture 均带正确 sha。 |
| **L2** Gitee `attach_files` 目录校验能过但解析必失败 | **闭合** | `_validate_url` 接受 `/releases/attach_files/`；`_resolve_release_asset`（`extensions.py:530-541`）把 `download`/`attach_files` 都当直接下载并校验 sha，不再调用要求 tag 的旧解析。独立脚本以 `https://gitee.com/acme/g/releases/attach_files/123/download` + 正确 sha 解析成功（`origin.tag=''`），sha 改为全 0 后返回 `extension_sha256_mismatch`；`tests/...:243,252` 的 Gitee fixture 也使用 `attach_files` 资产地址。 |
| **L3** hello-plugin 用可变 `main` 且无 sha | **闭合** | `builtin/extensions.json:96` 固定到 commit `97678d96…`，`:103` 登记 `sha256=5588e7a7…b891`；仓库重建经 `_canonical_zip`（`extensions.py:333-349`，固定 1980 时间戳）再写包，`install_entry` 在 `:781-782` 校验目录 sha。独立真实外网复核：默认 `hello-plugin` 解析重建 521746 字节，实测 sha256 与目录完全一致；临时 dev 服务 `POST /extensions/install {"id":"hello-plugin"}` 返回 `HTTP 200`、版本 `0.1.4`、`tools=["get_weather_alerts"]`。单测 `test_resolve_repo_builds_plugin_package` 断言两次重建字节相同且 sha 不匹配被拒。 |
| **L4** 临时解压目录清理不完整 | **闭合（原报告范围）** | `_safe_extract_zip` 仍返回外层目录（`extensions.py:298-331`），新增 `_archive_plugin_root`（`:290-295`）定位单根；仓库分支 `finally`（`:604-605`）与 Skill 分支 `finally`（`:904-905`）均删除外层 `extracted`。真实运行后最新 `/tmp/kb-ext-archive-*` 仍停留修复前 `13:45`，本轮仓库/Skill 路径未新增外层目录。**但**仓库重建的 `kb-ext-build-*` 目录仍未清理，另记本轮 low（见下）。 |
| **L5** 前端插件 id 未 URL 编码 | **闭合** | `settings-agent.js:633` 新增 `pluginPath(id)`，按 `/` 拆段逐段 `encodeURIComponent`；`:768`（toggle）、`:777`（attach）、`:787`（DELETE）全部改用。`grep "extensions/plugins/"` 三处均为 `pluginPath(id)`，无遗漏拼接。 |

## 三、额外独立验证（真实外网）

本轮网络可用，在临时 dev 服务完成了第 1 轮未做的真实默认条目验证（仅写临时根，未动生产）：

- `google-search`：目录解析实际下载成功，sha256 与目录一致；API 安装 `HTTP 200`，工具 `google`。
- `hello-plugin`：按固定 commit 真实拉取并重建，sha256 与目录一致；API 安装 `HTTP 200`，版本 `0.1.4`，工具 `get_weather_alerts`。
- 上述结果说明 H1 的默认目录路径不再必然失败、L3 登记的 sha 不是占位值。

## 四、证据文件差异

- 修复提交修改了 `src/langbot/pkg/product/extensions.py`、`.../settings/extensions_api.py`、`.../api/http/controller/main.py`、`builtin/extensions.json`、`src/langbot/static_user/ui-v2/settings-agent.js`，新增/扩展 `tests/product/test_step18_extensions.py` 与 `tools/smoke_step18.py`，并同步 README/check/smoke 截图。
- 未发现测试通过造假（如跳过认证、捕获后静默成功）：53/53 与 733+54 均可复跑，关键失败路径有真实 400 与回滚后的列表证据。

## 五、剩余发现

### R2-L1（low）：仓库来源重建临时目录 `kb-ext-build-*` 仍泄漏

- 文件：`src/langbot/pkg/product/extensions.py:351-358`（`_build_plugin_from_tree`）
- 现象：每次 `_build_plugin_from_tree` 都 `tempfile.mkdtemp(prefix='kb-ext-build-')` 创建目录并写入 `plugin.lbpkg`，函数只读取文件后返回，未删除该目录；`_run_build_subprocess` 也不清理。真实安装 `hello-plugin`、单测或 `resolve_entry` 每次都会在 `/tmp` 留下一个目录。
- 复现：

```bash
before=$(ls -d /tmp/kb-ext-build-* 2>/dev/null | wc -l)
.venv/bin/python -m pytest tests/product/test_step18_extensions.py::test_resolve_repo_builds_plugin_package -q
after=$(ls -d /tmp/kb-ext-build-* 2>/dev/null | wc -l)
echo "before=$before after=$after"
# 实测 before=22 after=25（该用例三次 resolve 各建一个目录）；最新目录内含 plugin.lbpkg
```

- 影响：每次仓库来源解析/安装留下约 KB 级临时文件，长期运行会累积；不泄漏凭证，不影响功能正确性。
- 最小修法：在 `_build_plugin_from_tree` 用 `try/finally` 删除 `destination.parent`（`shutil.rmtree(destination.parent, ignore_errors=True)`），或用 `tempfile.TemporaryDirectory(prefix='kb-ext-build-')` 包裹构建与读取；补一条断言构建后无残留的测试即可。

## 六、其他观察（不计入发现）

- `docs/HANDOFF.md:77` 与 `docs/evidence/step-18/README.md:39` 仍写“真实外网 Release 下载受本机网络策略限制未执行”。本轮复核在网络可用时已真实下载/安装默认 `google-search` 与 `hello-plugin`；文档这条边界已过时，建议在下一提交顺手改为“第 2 轮复核已在临时环境实测”，以免与事实不符。
- 已存在插件升级时启动失败，回滚采用“至少停用”而非恢复原启用状态（`:748-758`）。这是保守且可接受的行为，已在提交信息中说明；仅提示后续若产品要求升级失败保持原启用态，需要额外记录旧 enabled 值。
- 第 1 轮 `L4` 只覆盖解压外层目录；本轮额外检查了构建临时目录，故新增上述 low。归档解压目录本身已确实清理。
