# 第 19 步 G5 自动化独立复核（step19-verifier）

- 复核日期：2026-12-20
- 被复核基线：`HEAD 970b129`（标签 `v1.0.0-rc.1`、`handoff-lead-20261220-1505` 均指向该提交）
- 候选版本：`1.0.0-rc.1`
- 复核方式：只读检查 + 在 `/tmp` 临时根独立复跑；未改业务代码/测试/文档，未提交，未动生产 8765/8766/8767、旧数据根与旧 cron
- 本次复核只新增本报告文件：`docs/evidence/step-19/review-g5-automated.md`

## 结论

**自动化复核：pass。** 计数：**blocker 0 / high 0 / medium 1 / low 5**。

自动化回归、版本主链、第 19 步回归修复、备份/恢复脚本与证据可复现性均通过独立复跑；第 19 步未切换生产、未打 fpk、旧 cron/旧数据未被本步改动。

**G5 总判定仍阻塞于用户侧（不是自动化 fail，而是必须记录并等待的用户项）：**

1. **需用户验收**：真实用户 3–5 稿写作验收与至少一份“终审不通过稿”验收未完成（已入库的 `970b129` 仅有 1 份 notice 样张；`docs/evidence/step-19/USER-ACCEPTANCE.md` 在 HEAD 中仍是空白模板）。
2. **需用户确认**：正式发版号（继续 `1.0.0-rc.1` 还是升 `1.0.0`）与是否在第 20 步切换生产，必须由用户明确确认。
3. **第 20 步窗口**：真实微信扫码/收发、渠道白名单实测、旧 worker 连续性观察仍需在第 20 步窗口完成。

> 复核期间工作区被并行会话写入（`docs/ISSUES.md`、`docs/evidence/step-19/USER-ACCEPTANCE.md` 出现未提交改动，`docs/evidence/step-20/` 新目录）；本复核开始时 `git status` 干净，这些不是本复核命令产生的。本报告不以未提交改动作为候选证据。

## 独立复跑命令与结果

| 命令 | 结果 |
|---|---|
| `./scripts/check.sh` | **EXIT=0**；`733 passed` + `54 passed`；无 skip（仅警告） |
| `.venv/bin/python tools/smoke_step18.py` | **EXIT=0**，`RESULT PASS`，53 项 checks 全 true |
| `.venv/bin/python tools/smoke_settings.py` | **EXIT=0**，`RESULT PASS`，28 项 checks 全 true |
| `.venv/bin/python tools/smoke_writing_route.py --json` | **EXIT=0**，`pass=true`，13/13 checks true；`model_calls=10`；用例终审第 2 轮未通过并如实输出未通过说明/未通过稿/核查表（`case.status=not_passed`）；`kb_data_root_new_files=[]` |
| `.venv/bin/python tools/smoke_step10.py` | **EXIT=0**，`RESULT PASS`，10 项 checks 全 true；`knowledge_route_rules=[]` |
| `.venv/bin/python tools/smoke_native_agent.py --no-plugin-runtime` | **EXIT=0**，`RESULT PASS`，26 项 CHECK 全 true（含 `no_mcp_self_call`、`guards_installed`、`no_8765_8766_self_call`） |
| `/tmp` 副本备份/恢复演练（见下） | 通过：归档 sha 一致、清单 71/71、SQLite integrity ok、`diff -r` 0 行、目标无 `-wal/-shm`、非空目标拒绝覆盖、篡改归档拒绝恢复 |
| 真实数据根清单复核（`kb-next-dev/langbot-data` vs `manifest.json`） | `missing 0 / changed 0 / extra 0`（复核前后各验证一次） |

备份/恢复演练命令（临时目录已清理）：

```bash
W=$(mktemp -d /tmp/g5-backup.XXXXXX)
cp -a ../kb-next-dev/langbot-data "$W/src"
./scripts/backup.sh --source "$W/src" --out-dir "$W/backups" --label g5
SNAP=$(ls -d "$W"/backups/*_g5)
./scripts/restore.sh "$SNAP" "$W/target"
diff -r "$W/src" "$W/target"; echo $?          # 0，输出 0 行
find "$W/target" -maxdepth 1 \( -name '*-wal' -o -name '*-shm' \)   # 无输出
./scripts/restore.sh "$SNAP" "$W/nonempty"     # EXIT=2，拒绝覆盖非空目标
./scripts/restore.sh "$W/snap-tamper" "$W/target2"   # EXIT=1，归档 sha256 不一致
```

演练结果：71 个文件、11,341,320 字节；归档 sha256 `889ea18b…`；`restore.sh` 输出 `archive sha256 ok` / `restored files ok: 71` / `sqlite integrity ok`；`-wal/-shm` 校验在临时副本执行，目标目录未产生 sidecar。

## 逐项闭合判断

### 1. 候选版本一致性 —— 通过（附 2 个 low）

- `pyproject.toml:3` = `1.0.0-rc.1`；`src/langbot/pkg/product/version.py:4` `PRODUCT_VERSION = "1.0.0-rc.1"`；`src/langbot/__init__.py:8` fallback = `1.0.0-rc.1`；`tests/product/test_upstream.py:23` 与 `tests/product/test_gateway.py:136` 断言 `1.0.0-rc.1`。
- 已安装 editable 元数据 `.venv/lib/python3.12/site-packages/knowledgehub-1.0.0rc1.dist-info/METADATA`：`Name: knowledgehub`、`Version: 1.0.0rc1`——PEP 440 对 `1.0.0-rc.1` 的规范化，语义一致。
- 用户可见来源正确：`/api/about`、`/api/version`、健康接口均取 `PRODUCT_VERSION`（`src/langbot/pkg/product/app.py:74,99,116`、`web_user/routes_shell.py:169,198,227,264`、`api/http/controller/main.py:179`），不读 dist metadata。
- Low 项：见 L1（README/kb_core/UPSTREAM 残留 `0.1.0-dev.1`）与 L2（`langbot.__version__` 取 dist metadata 时为 `1.0.0rc1`，与 `PRODUCT_VERSION` 字符串不同且无测试约束）。

### 2. 第 19 步回归修复正确性 —— 通过（附 1 个 low）

- `writing._parse_json_object`（`src/langbot/pkg/product/writing.py:340-357`）改为扫描原文与围栏代码块中的 `{` 并用 `JSONDecoder.raw_decode`；仍只接受 dict；下游 `_final_rows`/`_issue_rows_checked` 继续强校验 `items` 数组、`verdict` 等，缺字段仍 fail-closed。新增围栏+前置花括号单测（`tests/product/test_writing.py:165-172`）并在 `check.sh` 中通过。无实质放宽；残余首对象选择风险见 L3。
- `smoke_step4_knowledge.py:_apply_dev_defaults` 仅在环境变量未设置时回落到 `kb-next-dev/step-4-kb-root` 与旧仓库只读模型路径，不写旧数据根；符合测试用途。
- `smoke_step10.py:70-76` 仅排除精确的两条产品知识路由 `/api/knowledge/overview`、`/api/knowledge/stats`；与现有产品路由（`routes_shell.py:269`、`app.py:262`、`routes_knowledge.py:182`）一致，白名单不过宽。独立复跑 `no_knowledge_route_rules=true`。
- `smoke_native_agent.py:461,608-612` 将 `no_mcp_self_call` 收紧为“loader 不存在且计数为 0”，与第 11 步清退 MCP 一致（step11 `mcp_loader_not_constructed=true`），不是放宽。独立复跑 26/26 true。
- `smoke_writing_route.py:73` 只在临时根写入 `inbound_allowlist_json: {'wechat': ['route-user']}`，与用例发送者/平台一致；独立复跑通过。临时根默认创建并清理。

### 3. 自动化证据真实性 —— 通过（附 1 个 low）

- `docs/evidence/step-19/check.log` 为 `733 passed` + `54 passed`，与本次独立复跑一致。
- 扫描 `docs/evidence/step-19/smokes/*.json`：所有 `checks` 字典无 false；出现于其它字段的 false 均为预期语义（`channel.json` 的 `live=false`/未配置渠道的 `configured/verified=false`、`step10` 的 `retired_attrs.*=false` 表示已移除、`step13` 迁移 flags 首轮 false、`step14` 的 `source_changed_during_migration=false` 表示迁移期间源未变）。
- 日志中的 Traceback 对应故意失败用例（step13 坏模型、step14 缺 onnx 的入库降级），非隐藏失败；`smoke_step18`、`smoke_settings`、`writing_route`、`step10`、`native_agent` 均在本机复现通过。
- 无隐藏服务：复跑后无 `smoke_*`/`kb-next` 进程、无 5401/18765 监听；`/tmp` 残留见 L4（仅目录，不是服务）。

### 4. 备份/恢复脚本 —— 通过（附 1 个 low）

- `scripts/restore.sh:18-20` 对非空目标拒绝覆盖（实测 EXIT=2）；`23-34` 校验归档 sha256 与 manifest 内 `archive_sha256`；`35-60` 解包后逐文件比对 path/size/sha256；`61-78` 将 DB 复制到临时目录后做 `PRAGMA integrity_check`，不会在目标目录产生 `-wal/-shm`。实测篡改归档被拒绝（EXIT=1）。
- `scripts/backup.sh` 生成 tar + sha256 清单，只排除 `__pycache__`/`.venv`，清单与归档排除规则一致；实测 71 文件、恢复 diff 0 行。
- 真实数据根 `kb-next-dev/langbot-data` 在复核前后与 manifest 逐文件 sha256 比对均为 `missing 0/changed 0/extra 0`，未被本次复核修改。
- Low 项：见 L5（同秒同标签快照目录复用）。

### 5. 发布候选与回退点 —— 通过（文档中的旧服务描述有 1 个 medium，见 M1）

- `docs/REGRESSION-1.0.0-rc.1.md`、`docs/HANDOFF.md`、`docs/ISSUES.md`（S-370–S-376 位于 353–359 行）、`docs/施工计划-第二步智能体改版.md` 计划版本 v1.15 均存在且内容对应。
- **未打 fpk**：仓库无新增 fpk；现存 fpk 均为 2026-12-05/12-13 的旧文件。
- **未切换生产**：旧 8765 `/api/about` 返回 200，`version=0.0.109`、`commit=c57e8ce`；新 `kb-next-gw` 未启用（本机无该 unit，`systemctl is-active` 返回 `inactive`/exit 3）；新系统只跑临时根/测试。
- **旧 cron 未动**：`/etc/cron.d/trim-kb` 完整，mtime 仍为 2026-12-15 13:34:35。
- **旧数据未写**：`rag-stack` 工作区干净；旧数据根在窗口内有正常生产写入（conversation/lancedb 等，旧系统仍在服务），未发现第 19 步命令写入的痕迹；第 19 步冒烟均在 `/tmp` 临时根运行。
- **旧服务状态（M1）**：`kb-app`、`kb-gw` active；旧 8766 `/health` 200，但 `kb-api.service` 复核期间在 `active` 与 `activating (auto-restart)` 间抖动，最终 `MainPID=0`、`NRestarts=1043`，8766 实际由 PPID=1 的孤儿 `api_server.py`（pid 2016，10:57:24 启动）占用。文档“旧 kb-api active”描述不准确。

### 6. 旧 worker/生产保护与残留 —— 通过（残留目录见 L4）

- 旧 `kb-app`、`kb-gw` active；旧 `kb-api` 的服务状态见 M1；旧 `/api/about` 200。
- `/etc/cron.d/trim-kb` 完整，旧 cron 未被删除或改写；旧 `rag-stack` 无未提交业务改动。
- 无 5401/18765 监听；旧 8767 为既有 Node 渠道进程（预期）；无临时 runtime 服务或遗留 smoke 进程；新系统无 systemd unit/服务被启用。

## 发现与最小修法

### M1（medium）：旧 `kb-api` 不是稳定 active，文档与实测不符

- 位置：`docs/evidence/step-19/README.md:38`、`docs/HANDOFF.md:58`、`docs/REGRESSION-1.0.0-rc.1.md:27`。
- 现象：复核期间 `systemctl show kb-api` 多次为 `ActiveState=activating / SubState=auto-restart / MainPID=0`，`NRestarts=1043`；`journalctl -u kb-api --since "2026-12-20 00:00" | grep -c "Address already in use"` = 1048；8766 由 `pid 2016 (PPID=1, started 10:57:24)` 的独立 `api_server.py` 提供，`/health` 返回 200。该进程早于第 19 步工作开始（10:57），属于旧系统既有问题，不是本步引入。
- 最小复现：

```bash
systemctl show kb-api -p ActiveState -p SubState -p MainPID -p NRestarts
journalctl -u kb-api --no-pager --since "2026-12-20 00:00" | grep -c "Address already in use"
ps -o pid,ppid,lstart,args -p 2016
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8766/health
```

- 最小修法：把三处文档改为“`kb-app`/`kb-gw` active；旧 8766 由 health_guard 启动的独立 `api_server` 进程服务，`kb-api.service` 处于 auto-restart 循环（旧系统既有问题）”，并在旧系统台账记录（不在第 19 步修改旧服务的前提下）。这不是候选代码缺陷，也不影响旧 API 当前响应，但不应写成“kb-api active”。

### L1（low）：残留 `0.1.0-dev.1` 版本引用

- 位置：`README.md:7`（产品版本）、`src/kb_core/__init__.py:5`、`docs/UPSTREAM.md:36`（“回退 0.1.0-dev.1”）。
- 最小修法：同步为 `1.0.0-rc.1`（README 阶段描述顺带更新）；`builtin/extensions.json` 的扩展版本可按独立扩展版本策略决定，不强制等于产品版本。

### L2（low）：`langbot.__version__` 与 `PRODUCT_VERSION` 字符串不一致且无测试覆盖

- 位置：`src/langbot/__init__.py:6-8`、`pyproject.toml:3`、`.venv/.../knowledgehub-1.0.0rc1.dist-info/METADATA`、`tests/product/test_upstream.py:23`。
- 现象：已安装环境下 `langbot.__version__` / `importlib.metadata.version('knowledgehub')` 为 `1.0.0rc1`，fallback 与 `PRODUCT_VERSION` 为 `1.0.0-rc.1`（PEP 440 规范化差异）。用户可见 API 不受影响（均用 `PRODUCT_VERSION`），但插件头/兼容字段使用 `__version__`。
- 最小复现：`.venv/bin/python -c "import langbot; from langbot.pkg.product.version import PRODUCT_VERSION; print(langbot.__version__, PRODUCT_VERSION)"` → `1.0.0rc1 1.0.0-rc.1`。
- 最小修法：在 `__init__.py` 中统一为展示形式（或从 `PRODUCT_VERSION` 导入），并补一条测试断言 `__version__` 与 `PRODUCT_VERSION`/pyproject 一致；若接受 PEP 440 规范化，则在测试中显式规范化比较并注明。

### L3（low）：`_parse_json_object` 取第一个可解析 dict 的残余风险

- 位置：`src/langbot/pkg/product/writing.py:340-357`。
- 现象：文本中若先出现一个形如 JSON 的说明性对象，会返回它；对形状不完整的结果下游 fail-closed（安全），但若该对象恰好含 `verdict`/`items` 且被模型用作示例，存在误取早期对象的理论风险。
- 最小复现：`.venv/bin/python -c "from langbot.pkg.product.writing import _parse_json_object; print(_parse_json_object('{\"note\":1} {\"verdict\":\"pass\",\"items\":[]}'))"` → `{'note': 1}`。
- 最小修法：候选顺序先围栏代码块后原文，或解析后先校验 `verdict`/`items` 关键字段再返回；现有 fail-closed 已覆盖绝大多数误取。

### L4（low）：smoke 临时目录清理残留

- 位置：`tools/smoke_step18.py` / `tools/smoke_settings.py`（未清理 root）；`tools/smoke_writing_route.py`（`shutil.rmtree(..., ignore_errors=True)` 对只读 skill 存储文件无法删除）。
- 现象：`/tmp/kb-next-*` 残留约 110 个目录（含证据运行与本次复跑产生的），本次复跑后只读文件导致 `rm -rf` 报 Permission denied；无对应进程或端口。已清理本次复跑产生的目录。
- 最小修法：测试脚本结束时 `chmod -R u+w` 后删除，或使用只读权限可清理的临时根策略；不涉及功能。

### L5（low）：同一秒同一标签运行 backup.sh 会复用快照目录

- 位置：`scripts/backup.sh:41-47`（`STAMP` 到秒 + `mkdir -p "$SNAP"` + `tar -czf` 覆盖同名归档）。
- 现象：同一秒内重复执行同 label 会覆盖先前的 `payload.tar.gz`/manifest（跨秒不会；本次未触发）。restore 端不会覆盖非空目标。
- 最小修法：`SNAP` 目录用 `mkdir`（不使用 `-p`，存在即报错退出）或追加 PID/随机后缀。

## G5 仍待用户完成（阻塞项，非自动化结论）

- 用户 3–5 稿真实写作验收（含至少一份终审不通过稿）；目前仅 1 份 notice 样张。
- 真实微信扫码/收发、渠道白名单与旧 worker 连续性观察（第 20 步窗口）。
- 用户确认正式发版号（`1.0.0-rc.1` 或升正式 `1.0.0`）以及是否切换到生产；第 20 步切换需另行明确确认。
- G5 独立复核自动化侧结论为 pass；上述用户项完成前，G5 不得写成“通过”。
