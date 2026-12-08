# 知识中枢 · Git 版本管理规范

> 版本：v1.0（2026-12-08 起草，待落地）
> 适用：`/vol2/@appdata/trim.knowledgehub/rag-stack` 及以后所有接手者（人或智能体）
> 配套：`AGENTS.md`（一页版规矩）、`docs/HANDOFF.md`（当前状态）、`docs/ISSUES.md`（历史台账）

## 1. 这份文档解决什么

三件事，按重要性排序：

1. **不丢**：任何时刻的工作区状态，最多丢 30 分钟。
2. **讲得清**：每次改动能回答「谁、为什么、改了什么、证据在哪」。
3. **回得去**：任意历史版本能单独检出、对比、运行。

**不解决**：数据版本化。`data/`（890MB，含 15MB 的 `graph.json`）和 `sources/`（9.1GB 文档库）
不进 git，它们由每晚 `kb_backup.sh` 的 rsync 快照负责。git 管代码，备份管数据。

## 2. 仓库边界

### 进 git（代码与文档，约 460 个文件、十几 MB）

| 类别 | 例子 |
|---|---|
| 程序 | `*.py`（`app.py`、`night_worker.py`、`graph_tools.py`、各业务模块） |
| 模板/静态 | `templates/*.html`、`static/*` |
| 脚本 | `*.sh`、`tools/**`、`deploy/**`（源码，不含 `.build/`） |
| 文档 | `docs/*.md`、根目录 `*.md`、`SYSTEM.md`、`WRITING_FLOW.md` 等 |
| 配置 | `config*.json`、`.dsh/rules.yaml`（**不含密钥**；含密钥的配置走环境变量或 `.env`） |
| 本套机制 | `AGENTS.md`、`scripts/kbc.sh`、`scripts/kb_snapshot.sh` |

### 不进 git（数据与产物）

| 路径 | 体量 | 理由 |
|---|---|---|
| `sources/` | 9.1G | 文档原文，属于"被处理的数据"，且有独立备份 |
| `data/` | 890M | 图谱、向量库、知识页、状态文件，每批编译都在变 |
| `venv/` | 8.2G | 可重建 |
| `logs/` `shots/` `attic/` `backups/` | 120M+ | 运行产物 |
| `wiki_graph.html` | 11M | 生成物，能重跑出来 |
| `deploy/.build/` | 331M | 打包产物 |
| `*.docx` `*.pdf` `*.png` 等 | — | 二进制，压缩后无法 diff，且体积大 |
| `inbox/` | — | 外部导入资料，可能含他人内容 |
| `templates/*.bak.*` | 2.6M | 手工备份，有 git 之后应停用 |

### `.gitignore` 需补三条（当前缺）

    *.bak*              # 手打备份，git 已覆盖其用途
    docs/会话存档/       # 原始会话日志，是证据不是代码
    *.zst               # 压缩归档

现状备注：`.gitignore` 已正确挡住 `venv/ sources/ data/ logs/ shots/ backups/ attic/ deploy/.build/`。
已混进索引的需清理：`templates/main.html.bak.*`（9 个）、`docs/会话存档/*.jsonl.zst`（10MB）。

### 首次基线要做的一次性动作

    git rm -r --cached templates/main.html.bak.* docs/会话存档 2>/dev/null
    git add .gitignore AGENTS.md docs/GIT-版本管理规范.md
    git commit -m "chore: 建立版本管理基线（代码入库，数据与产物排除）"
    git gc --prune=now          # 清掉 164MB 里的悬空对象，基线预计降到 15~20MB

## 3. 提交规范

### 粒度

**一个可回滚的意图 = 一次提交。** 判断标准：如果这次改动出了问题，我能否只回滚它而不影响别的。
做不到，说明它该拆开。

### 标题格式

    [模块] 动作 + 结果

- 模块：`graph` / `ingest` / `kb` / `ui` / `doctor` / `schedule` / `agent` / `writing` / `docs` / `chore`
- 例：`[graph] 每批编译前对账，摘掉指向已删副本的节点`

### 正文模板（四行，缺一行不算完成）

    [graph] 每批编译前对账，摘掉指向已删副本的节点

    现象：5833 个文档节点里 4197 个一条边都没有，用户看到"一堆点、太假"
    根因：12-04 graph_backfill.py 灌入占位点，只有坐标没有抽取结果
    修法：graph_tools.reconcile_sources 每批开工前对账；空点清除、副本合并（+180 行）
    证据：logs/night.log「图谱对账」行；doctor「图谱文档节点」1938 全部指向盘上文件
    Agent: glm-5.4
    Issue: ISSUES#2026-12-07-3

### 三方关联（这是"可追溯"的核心）

```
ISSUES.md 条目  ←→  commit hash  ←→  具体代码 diff
   （现象/根因/修法/证据）      （四行正文）        （git show <hash>）
```

- 提交里写 `Issue: ISSUES#<日期>-<序号>`；
- 反查某个条目对应的代码改动：`git log --grep 'ISSUES#<编号>' --oneline`；
- **不把 hash 写回 ISSUES.md**：写完 hash 再 amend 会让 hash 变化，形成自引用。
  ISSUES 条目里只写编号，取代码用 `git show <hash>`——由 `kbc.sh` 提交后打印给你。

## 4. tag、分支、worktree

### tag（串行交接靠它）

| tag | 何时打 | 用途 |
|---|---|---|
| `handoff-<agent>-<YYYYMMDD-HHMM>` | 每次收工 | 下一任的接手点 |
| `night-<YYYYMMDD>` | 每天 08:00（若有提交） | 按天对比 |
| `pre-<动作>-<YYYYMMDD>` | 做危险操作前 | 出事直接回这个点 |

    git tag handoff-glm-5.4-20261208-0800
    git tag -l 'handoff-*' --sort=-creatordate | head -5

### 分支（只在并发时用）

默认**串行交接、单用 master**：一个智能体干完提交打 tag，下一个接着干。
只有两人会同时改同一个目录时才开分支：

    git worktree add /vol2/@appdata/trim.knowledgehub/wt-glm agent/glm-20261208
    # 各自在独立目录里改，主目录继续跑服务，互不踩

**不要**为了"看着专业"给每次改动开分支——串行场景下它只增加合并成本。

## 5. 交接协议

```
接手                                    收工
 ├─ git log --oneline -10                ├─ ./scripts/kbc.sh "标题"
 ├─ git status --short                   ├─ git tag handoff-<名字>-<时间>
 ├─ git tag --sort=-creatordate | head   ├─ 更新 docs/HANDOFF.md
 ├─ 读 docs/HANDOFF.md                   └─ git status 必须干净
 └─ 有脏改动：先问主人，不要丢弃
```

硬要求：**收工时 `git status` 为空**。这是"交出去"和"放下"的区别。

## 6. 四道闸门（机制，不依赖自觉）

| 闸门 | 实现 | 触发 | 能否绕过 |
|---|---|---|---|
| ① 自动快照 | `scripts/kb_snapshot.sh` + cron `*/30` | 定时 | 不能 |
| ② 体检告警 | `doctor.py` 新增「git 工作区」检查 | 每 30 分钟 | 不能 |
| ③ 重启钩子 | `restart_app.sh` 重启前调快照 | 改完代码必重启 | 很难 |
| ④ 规则文件 | `AGENTS.md` / `CLAUDE.md` / `.cursorrules` 软链同源 | 智能体进入目录 | 能（可不读） |

①②③是地基，④只是锦上添花。**只装④的方一定会失败**，因为没有任何东西强迫它被读。

### ① 快照脚本行为

- 只 `git add` 已跟踪路径；`git diff --cached --quiet` 无变化即静默退出；
- 提交信息：`snapshot: 12-08 08:30 · 3 files · night_worker.py, graph_tools.py`；
- `nice -n 19 ionice -c3` 包装，不跟夜间编译抢 IO；
- 每天 08:00 若有提交则打 `night-YYYYMMDD`。

### ② 体检检查项

```
! git 工作区   12 个文件改动未提交，最早 3 小时前（可能是改完没提交）
✓ git 工作区   干净（最近提交 42 分钟前，handoff-glm-5.4-20261208-0800）
```

阈值：脏文件 >5 个或最早改动 >2 小时 → WARN。

### ③ 重启钩子

在 `restart_app.sh` 加锁之后、`systemctl restart` 之前插：

    scripts/kb_snapshot.sh --reason "重启前快照" || true

`|| true` 是刻意的：提交失败绝不允许拖累重启。

## 7. 禁止操作

| 禁止 | 为什么 | 替代做法 |
|---|---|---|
| `git reset --hard` | 丢弃工作区，可能是别人的活 | `git stash` / 先 commit 再 reset |
| `git checkout -- <文件>` | 同上 | `git stash push -- <文件>` |
| `git add -A` 不看清单 | 890MB 数据进历史后要 filter-repo 重写 | 先 `git diff --cached --stat` |
| `git push -f` | 覆盖他人历史（建了远端之后） | 先 `git pull --rebase` |
| 把 `.env`/密钥提交 | 泄漏 | 环境变量或 `.gitignore` |
| 手打 `.bak` 备份 | 两套历史互相矛盾 | `git stash` / `git tag` |

## 8. 恢复手册

| 想问/想做什么 | 命令 |
|---|---|
| 看我改了什么 | `git diff` / `git diff --stat` |
| 暂时收起某文件改动（可复原） | `git stash push -- templates/main.html` |
| 恢复某文件到某个 tag | `git checkout handoff-glm-5.4-20261208-0800 -- graph_tools.py` |
| 看两次交接之间的差异 | `git diff handoff-...-1207 handoff-...-1208 -- templates/main.html` |
| 把一个旧版本拉到别处看/跑（不影响线上） | `git worktree add /tmp/v1207 handoff-glm-5.4-20261207-2350` |
| 找「哪次提交开始体检变黄」 | `git bisect start` → `git bisect bad HEAD` → `git bisect good <tag>`，每次后用 `./venv/bin/python doctor.py \| tail -1` 判断 good/bad |
| 一个文件的演化史 | `git log --follow -p -- graph_tools.py` |
| `.git` 被误删 | 从裸仓库恢复：`git clone /vol2/@appdata/trim.knowledgehub/kb.git rag-stack-new` |
| 裸仓库也没了 | 从 `kb_backup.sh` 的 rsync 快照恢复（**前提是先把 `.git` 纳入备份，见第 9 节**） |

## 9. 与备份的关系（含一个现存漏洞）

- git 管**代码历史**；`kb_backup.sh` 每晚 03:30 用 rsync `--link-dest` 做 14 天快照，管**数据**。
- **现存漏洞（2026-12-08 实测）**：`kb_backup.sh` 里有 `--exclude='.git/'`,
  也就是说 **git 仓库本身没有任何备份**。同一块盘上，`.git` 误删/损坏 = 历史全丢。
  修复二选一：
  1. 建立裸仓库 `/vol2/@appdata/trim.knowledgehub/kb.git`，`git push` 作为远端，
     并从备份脚本的 exclude 里去掉 `.git/`（或单独 tar 一份裸仓库进快照）；
  2. 每晚会话结束把 `.git` 打进快照（体积小，基线后约 20MB）。
- 结论：**git ≠ 备份**。两者都要，缺一不可。

## 10. 验收标准（怎么算"立住了"）

| 时间 | 判据 |
|---|---|
| D+0（装完当场） | `git log --oneline` 有基线；`git status` 干净；故意改一个文件，30 分钟内自动出现一条 snapshot 提交 |
| D+3 | 体检里「git 工作区」连续 3 天 ✓；`git log` 里语义提交 ≥ 3 条且四行齐全 |
| D+7 | 演练一次：从 tag 检出旧版本到 `/tmp` 并跑起来；演练一次 `git stash` 恢复误删 |

**没到 D+3 不算立住。** 机制装好只是"看起来完成了"——这正是本项目反复踩的坑。

## 11. 安装步骤（等当前冻解期结束、收工那一刻执行，约 20 分钟）

1. 补 `.gitignore` 三条；`git rm -r --cached` 摘掉 `.bak` 与会话存档
2. 基线 commit + `git gc --prune=now` + 验证 `du -sh .git`（目标 <25MB）
3. 写 `AGENTS.md`；`ln -s AGENTS.md CLAUDE.md`；`ln -s AGENTS.md .cursorrules`
4. 写 `scripts/kbc.sh`、`scripts/kb_snapshot.sh`，`chmod +x`
5. 装 `.git/hooks/pre-commit`（>2MB 拒绝、`data/ sources/` 拒绝、改动的 `.py` 跑 `py_compile`）
6. cron 加 `*/30 * * * *` 快照；`restart_app.sh` 插一行
7. `doctor.py` 加「git 工作区」检查
8. 建裸仓库并 `push`，把它纳入 `kb_backup.sh`
