# 知识中枢清理台账（垃圾/瘦身候选，2026-12-22）

> 本台账与 Bug 台账分开。审计阶段只标记、未直接删除。
> 规则：先列疑似废弃→查调用关系→重要项备份/打标记→隔离环境验证→确认无影响后正式移除→保留回退路径。
> 项目类型：冗余 / 废弃。当前状态：第一批已清理（2026-12-22）；用户 20:39 批准后第二批已清理（见 §7）；D-04 保留。
> 执行前请先看 §保留清单；不得为了体积误删核心能力相关文件。

## 1. 垃圾/瘦身候选

| 编号 | 项目类型 | 路径/对象 | 判断依据 | 影响范围 | 清理方式 | 标记/隔离验证 | 验证结果 | 是否可回退 |
|---|---|---|---|---|---|---|---|---|
| G-01 | 冗余 | 仓库内 168 个 `__pycache__`、1500 个 `*.pyc`（不含 venv/data/sources） | 编译缓存，可再生成；25.5MB；无业务数据 | 仅启动/导入时重新生成字节码 | 停止相关写入后在仓库内删除缓存 | 2026-12-22 已清理 | 已删除 168 个 `__pycache__`、1500 个 `.pyc`（约 28MB）；`pycheck` 202 文件 OK，缓存可再生成 | 是（Python 重新生成） |
| G-02 | 废弃 | 空目录：`agent/`、`agent/workflows/`、`channels/`、`writing_v2/`、`doc_templates/`、`doc_templates/styles/`、`wiki/`、`kb-next-dev/` 等 | 旧智能体/旧构建残留；`find` 为空；无已跟踪文件 | 无运行影响 | `rmdir`/删除空目录 | 2026-12-22 已清理 | 已删除 10 个空目录（含 `kb-next-dev` 的两个空子目录）；无文件/进程影响 | 是（无内容） |
| G-03 | 冗余 | `.ruff_cache/`、`kb-next/.ruff_cache/`、`localagent/.ruff_cache/`、`kb-next/.pytest_cache/` | 工具缓存；约 96KB；可再生成。`kb-next/src/knowledgehub.egg-info/`（108KB）属版本元数据，先保留，不放进第一批 | 仅工具启动变慢 | 删除缓存目录；egg-info 暂留 | 2026-12-22 已清理 | 已删除 `.ruff_cache` 8K、`kb-next/.ruff_cache` 60K、`kb-next/.pytest_cache` 112K；`localagent/.ruff_cache` 不存在 | 是（工具重新生成） |
| G-04 | 废弃 | `docs/tools/md2docx.py.bak` | 手工备份；同名 `.py` 仍在；12.7KB；`*.bak*` 已忽略 | 无；原文件未被替换 | 删除备份文件 | 2026-12-22 已清理 | 已删除；回退 tar 内保留；与 `md2docx.py` 无引用关系 | 否（已打包到回退 tar） |
| G-05 | 冗余 | `docs/evidence/release-integrity/clean-install/__pycache__/` | 证据目录里唯一的编译缓存，34KB | 证据文本未动 | 删除该 `__pycache__` | 2026-12-22 已清理 | 已随 G-01 删除；证据报告/日志保留 | 是（可重新生成） |
| G-06 | 冗余 | `kb-next/docs/shots/`（61 文件，9.4MB） | 巡检生成截图；`kb-next/.gitignore` 忽略 `docs/shots/`；无跟踪文档引用 | 仅生成物丢失；证据目录 `docs/evidence` 不受影响 | 先打包到回退 tar，再删除（或保留待用户） | 已标记 2026-12-22；待用户确认 | 待确认：是否需要这些过程截图 | 是（有 tar 备份；可重跑巡检） |
| G-07 | 废弃 | `static/knowledgehub.fpk`、`static/知识中枢.fpk`、`qr_login.png`、`static/qr_login.png` | 2026-12-05 旧包/过期登录二维码；无当前引用；当前构建输出在 `dist/` | 无运行影响；旧包不能当发布物 | 打包回退 tar 后删除 | 2026-12-22 已清理 | 已删除；回退 tar 内保留；全仓无引用、新构建不读取 | 否（已打包到回退 tar） |
| G-08 | 废弃 | `static/graphology-core.js`、`static/cosmos.js`、`static/graphology.min.js`、`static/sigma.min.js` | 全仓无代码引用；`graphology-core.js` 是 48 字节 `Not found` 占位且 `node --check` 失败；旧版残留 | 当前页面不加载；但保留会误导读代码/审计 | `git rm` 并同步更新 `THIRD-PARTY-NOTICES.md` | 2026-12-22 已清理；隔离 worktree 验证通过 | 已 `git rm` 4 个 JS；`pycheck` 202 OK、剩余 19 个 JS 全过；已删许可清单 sigma/graphology/cosmos 条 | 是（git 历史可回退） |
| G-09 | 废弃 | 根目录旧报告 11 个：`AUDIT_REPORT.md`、`AUDIT_TASK.md`、`IMPROVEMENT_REPORT.md`、`PHASE2_REPORT.md`、`PHASE3_REPORT.md`、`VERIFY_REPORT.md`、`SYSTEM.md`、`TASK_INGEST.md`、`TASK_KB_TOOL.md`、`TASK_PHASE2.md`、`WRITING_FLOW.md` | 12-03~12-13 旧过程报告；引用旧路径/已移除模块；不在 README；打包脚本明确排除；112.6KB | 仅文档阅读；历史仍在 git | **暂缓**：先处理 A-52 凭据与引用 | 已标记；隔离 worktree 移除后 `pycheck` 通过，但引用检查发现 `PHASE3_REPORT.md:128` 真实 API key（A-52）及构建/文档文件名引用 | 暂不删，保留原文件 | 是（暂未移除） |
| G-10 | 废弃（过程状态） | `.agent-teams/archive/knowledgehub-step5/team.json`、`step6/team.json`、`.agent-teams/retired-members.json` | 12-19 旧团队归档；无产品/文档引用；约 195KB | 不影响产品；丢失旧团队过程状态 | 暂保留，待用户确认；如删用 `git rm` | 已标记 2026-12-22；待用户确认 | 待确认：以后是否要查旧团队过程 | 是（git 历史可回退） |
| G-11 | 废弃（失效文档项） | `docs/README` 的 `docs/知识中枢-用户手册.pdf` 链接；`dist/用户手册.pdf`（12-05） | 链接指向不存在文件；dist PDF 旧于 `docs/用户手册.md`；不删除 dist 直到重建 | 用户手册链接失效；保留旧 PDF 仍可用 | 重新生成 PDF 或改 README 链接；不直接删 dist | 已标记 2026-12-22；待确认 | 待确认：重建还是保留旧版 | 是（README 可改回；PDF 可保留） |
| G-12 | 冗余 | `docs/migration-review-v5.md` 与 `docs/迁移方案_评审与修订_v5.md` | sha256 相同（33.7KB）；README 同时链接两者 | 删除任一后需改另一个链接；文档内容相同 | 保留一个、更新 README 引用（待用户确认） | 已标记 2026-12-22；待用户确认 | 待确认：以哪个文件名为准 | 是（git 历史可回退） |
| G-13 | 待评估（缓存） | `data/paddle-cache/`（432MB） | OCR/模型缓存目录；非代码垃圾，直接从当前占用里看到；可能影响扫描件 OCR | 删除可能使 OCR 重新下载/重建，影响核心能力，不能先删 | 保留，后续验证是否可重建/是否可以迁出 | 保留；2026-12-22 标记待评估 | 未验证；不在第一批删除 | 待验证 |
| D-01 | 冗余（历史备份） | `backups/` 中 1.1 时代历史目录：`kb-next-code-switch-20261221-1138`、`kb-next-1.1-pre-20261221-1549`、`kb-next-langbot-full-pre-20261221-1845`、`kb-next-slack-pre-20261221-1957`、`kb-next-release-1.2-20261222-0759`（约 157MB） | 当前版本 1.3.0；1.1 时代 DB/配置快照，不是当前回退副本；几份 `langbot.db` sha256 不同 | 删除会丢失 1.1 时代数据库快照；当前回退副本仍保留 | 待用户确认；确认后打包 tar（可选）再删 | 待用户确认（V-05） | 待确认：是否需要保留 1.1 DB 快照 | 否（未跟踪，需 tar 才能回退） |
| D-02 | 冗余（生成物） | `shots/`（300 文件，51MB） | 巡检生成截图；`docs/shots` 软链；文档中 35 个唯一引用只有 3 个存在 | 删后文档部分引用失效；可重跑生成 | 待用户确认；删前可打包 tar | 待用户确认（V-05） | 待确认：是否保留旧巡检截图 | 是（有 tar 备份；可重跑） |
| D-03 | 冗余（运行日志） | `logs/` 旧轮转/旧日志约 36MB：`night.log.1/.2`、2026-12-20 前 119 个日志、`logs/dsh/`、`logs/opt_test_*` | 旧日志/测试产物；活动日志/pid/lock 必须保留 | 删除旧日志失去历史排障证据；不影响当前运行 | 只删指定旧文件，活动日志保持 | 待用户确认（V-05） | 待确认：历史排障是否需要 | 否（未跟踪，需 tar 才能回退） |
| D-04 | 待定（旧插件日志） | `.dsh-wiki-rag/logs/`（约 160KB） | 受保护路径未能读内容；归属/用途不明 | 不明 | 暂不清理 | 待用户确认 | 未验证 | 否（需先确认归属） |
| D-05 | 待修复（索引冗余） | `data/lancedb` 379 个 small fragments；`compact_db` 未移植（A-12） | 检索运行时自报 379 small fragments；`optimize()` 恒失败 | 索引碎片导致检索性能/磁盘占用；不能用删文件替代 compaction | 修复 A-12 后运行 `optimize()`；不在第一批删除 | 已标记；等待 A-12 | 待修复验证：`optimize()` 返回 ok、碎片数下降 | 是（compaction 可回放/重建；先备份索引） |

## 2. 保留清单（不得按垃圾删除）

- 运行数据：`sources/`（约 9.7G）、`venv/`（约 8.2G）、`kb-next/.venv/`（约 1.5G）、`data/`（约 1.3G）、`models/`（453M）、`inbox/`（32M，含用户 `*.bak.*`）、`exports` 软链。
- 证据链：`docs/evidence/`、`kb-next/docs/evidence/`（含 756 文件/24MB；其中 step-23 Slack 3 个未跟踪文件应 `git add -f`，不删）、`docs/screenshots/`、`docs/design/`、`docs/mac/`、`docs/donate/`。
- 用户交付物：`docs/*.docx|pdf`、`dist/用户手册.pdf`（重建前保留）、`docs/会话存档/`（12MB 原始会话证据）。
- 许可：`LICENSE`、`kb-next/LICENSE`、`LICENSES/`、`THIRD-PARTY-NOTICES.md`。
- 当前回退副本（约 45MB）：`backups/kb-next-docs-switch-20261221-2307`、`kb-next-graph-pre-20261222-0250`、`kb-next-graph-motion-pre-20261222-0400`、`kb-next-graph-gateway-pre-20261222-0500`、`kb-next-docs-picker-pre-20261222-0010`、`kb-next-docs-three-pre-20261221-233337`。
- 构建输入：`deploy/fpk/ui/images/`、`deploy/.env.example`、用户手册等构建消费者。
- 核心逻辑：文档入库、检索、RAG、对话、知识图谱、WPS 同步、权限相关代码和配置；任何瘦身不能以删这些为代价。

## 3. 标记与回退方案

- 审计记录提交：`aa93645`（只读审计记录）。
- 正式清理前打回退标记：建议 tag `audit-pre-slim-20261222`，并另建回退 tar（包含被删除的未跟踪项）。执行时再补；当前尚未打 tag、尚未打包、尚未删除任何文件。
- 已跟踪文件（G-08、G-09 等）回退：`git revert <清理提交>` 或 `git checkout <tag> -- <path>`。
- 未跟踪项（G-04、G-06、G-07、D-01~D-03 等）回退：清理前打包到 `/vol2/@appdata/trim.knowledgehub/kb-backups/` 下；没有 tar 的未跟踪项删除后不可恢复。
- 隔离验证：在独立 worktree 或临时副本中移除候选后跑 `pycheck`、JS 语法检查、引用检查；不直接在生产工作目录删除后再找补。

## 4. 执行顺序（建议）

1. 用户确认是否删除：G-01~G-09（高置信、低风险）；G-10/G-11/G-12 及 D-01~D-04 待确认。
2. 先打 `audit-pre-slim-20261222` tag，再按 G-01、G-02、G-03、G-04、G-05、G-07、G-06、G-08、G-09 分批验证/清理；每批查调用关系、记录结果。
3. G-13（paddle-cache）、D-05（索引碎片）不在第一批；D-05 等 A-12 修复后再做。
4. 每批清理后跑至少：`git status`、`pycheck`、全仓引用 grep、JS 语法；改到界面再跑 `tools/ui/audit.py` 直到 `FAIL: 0`。

## 5. 2026-12-22 首次清理执行记录

- 回退 tag：`audit-pre-slim-20261222`，指向 `bd35b58`（含审计与台账，清理前状态）。
- 未跟踪候选备份：`/vol2/@appdata/trim.knowledgehub/kb-backups/audit-slim-20261222/removed-untracked.tar.gz`（684KB；含 G-04 的 `md2docx.py.bak` 与 G-07 的 4 个旧包/二维码文件）。
- 隔离验证：在 `/tmp/kb-slim-verify`（同 tag 的 git worktree）移除 G-08 的 4 个 JS 与 G-09 的 11 个旧报告；`pycheck` **202 文件 OK**；剩余 19 个 JS 全部 `node --check` 通过。检查发现：
  - `THIRD-PARTY-NOTICES.md` 仍引用 sigma/graphology/cosmos（G-08 需同步改许可清单）；
  - `PHASE3_REPORT.md:128` 含真实 API key（交接记录 `docs/交接-审计智能体-2026-12-08晚.md:44` 指出；未读取/未打印），故 G-09 全部暂缓并新增 A-52。
- 主工作区清理命令被 CC Safety Net 拦截（规则 `find.delete-git-metadata`，因命令包含 `.git` 元的 prune 保护）；**未执行、未删除任何文件**（`git status` 干净，候选文件都仍在），按规则没有重试或绕过。需要用户明确允许后再执行。
- 结论：本轮只完成标记、tag、备份 tar 与隔离验证；正式移除尚未发生。可继续执行的范围：G-01~G-05、G-07（低风险）、G-08（先同步许可清单）；G-06/G-10~G-12/D-01~D-04 待确认；G-09 因 A-52 暂缓；D-05 等 A-12。

## 6. 2026-12-22 正式清理执行记录（用户授权后）

- 用户 2026-12-22 明确授权继续清理。按已标记候选分批执行，只针对候选目录/文件，未再使用含 `.git` 的整体清理命令。
- 已执行：G-01（168 个 `__pycache__`、1500 个 `.pyc`，约 28MB）、G-02（10 个空目录）、G-03（3 个工具缓存目录）、G-04（tar 内）、G-05（随 G-01）、G-07（4 个旧文件，tar 内）、G-08（4 个已跟踪 JS，`git rm` 并同步许可清单）。
- 验证：`./venv/bin/python tools/pycheck.py` → **202 个文件 OK**；剩余 **19 个 JS** `node --check` 全过；全仓（排除审计/证据）无 `graphology-core|graphology.min|sigma.min|cosmos.js` 引用；`git status` 仅清理相关改动。
- 未执行：G-06（待确认）、G-09（A-52 未轮换/脱敏，暂缓）、G-10~G-12（待确认）、D-01~D-04（待确认）、G-13/D-05（保留/等 A-12）。
- 回退：未跟踪项在 `removed-untracked.tar.gz`（684KB，含 G-04/G-07）；G-08 可 `git revert`；被删缓存可由 Python/工具重新生成。
- 验证记录：`docs/evidence/cleanup-20261222/verification.txt`。


## 7. 2026-12-22 20:39 第二批清理（用户「我都同意，通过」）

- 回退 tar：`/vol2/@appdata/trim.knowledgehub/kb-backups/cleanup-20261222/cleanup-9.tar.gz`（97MB；含 G-06/G-09/G-10/G-12/D-01/D-02/D-03 被删内容及 docs/README.md 旧版）。
- 已执行：G-06（kb-next/docs/shots 61 文件 9.1MB）、G-09（根目录 11 个旧报告 git rm；含 PHASE3_REPORT.md 的 key 不再在仓库，A-52 按用户口径保持关闭）、G-10（.agent-teams 三份旧团队归档 git rm）、G-11（README 两处 PDF 链接改为 `../dist/用户手册.pdf`，dist PDF 为 12-22 18:17 版本，保留）、G-12（保留 `docs/migration-review-v5.md`，git rm 中文重名文件，README 两处引用统一）、D-01（5 个 1.1 时代 backups 目录，约 157MB）、D-02（shots/ 保留文档实际引用的 2 个文件 `ui-audit/1440x900_agent.png`、`1440x900_dash.png`，其余 302 文件删除，51MB→520KB）、D-03（logs 119 个 12-20 前旧日志 + logs/dsh + opt_test_* + night.log.1/2，约 36MB）。
- 未执行：D-04（旧插件日志目录受保护路径，未能读取/确认归属，保留）；G-13、D-05 仍按原台账保留/等 A-12。
- 验证：`tools/pycheck.py` **223 文件 OK**；19 个 JS `node --check` 全过；全仓引用扫描除历史交接/排除清单外无被删文件引用；`git status` 仅清理相关改动。证据 `docs/evidence/cleanup-20261222/finish-9items-20261222.txt`。
