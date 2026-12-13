# AGENTS.md — 知识中枢 · 智能体工作协议

本文件是本项目**唯一**的智能体行为约定。任何模型、任何客户端，在这个目录里动手之前，
先花 60 秒读完第 1~5 节。

写它的原因是一次真实事故：2026-12-07，一个智能体连续工作 11.5 小时、改了约 2150 行代码，
结束时仓库 **0 个 commit**、470 个文件裸在工作区，历史只剩两个手打的 `.v1/.v2` 备份文件。
之后接手的人回答不了三个问题：他改了什么、为什么改、哪一处能单独回滚。

规矩的执行不依赖自觉：cron 每 30 分钟自动存档、体检会报「工作区脏」、重启会自动提交。
但机制只兜「不丢」，兜不了「讲得清」——后者要靠你按顺序做。

---

## 1. 开工：先看历史，再动手

    cd /vol2/@appdata/trim.knowledgehub/rag-stack
    git log --oneline -10                    # 上一任改了什么（每条提交写了现象/根因/修法/证据）
    git status --short                       # 有没有裸着的改动
    git tag --sort=-creatordate | head -5    # 最近的交接点

- `git status` 有未提交改动 → **先问清楚这是谁的**。禁止 `git checkout` / `reset --hard` 丢掉，
  那可能是上一任数小时的成果。
- 有 tag 就 `git show <tag> --stat` 看一眼那次交接的范围。
- 再读 `docs/HANDOFF.md`（当前状态、已知问题、下一步）。

## 2. 干活：一件事 = 一次提交

- 不要把「顺手改的五个不相干文件」混进同一条提交，否则回滚时只能整条扔。
- 提交信息必须含四行：**现象 / 根因 / 修法 / 证据**。
  **证据指不到一条命令输出或一行日志，就不许写「已修复」。**
- 改了界面 → 跑 `tools/ui/audit.py`，末行必须 `FAIL: 0`。
- 改了代码 → **先提交，再** `./restart_app.sh`。

## 3. 收工：交出去，不是放下

    ./scripts/kbc.sh "标题"                                    # 提交 + 写台账 + 记 Agent 名
    ./scripts/gitee.sh push                                    # 推到开源仓库（不许 force，见 §8）
    git tag handoff-<你的名字>-$(date +%Y%m%d-%H%M)
    # 然后更新 docs/HANDOFF.md：当前状态、改了什么、还剩什么、下一步做什么

`git status` 必须是干净的。不干净 = 还有活没交出去。

## 4. 五条硬规矩

| # | 场景 | 必须做 | 违反的后果 |
|---|---|---|---|
| 1 | 开工 | 看 `git log` + `git status` + 读 HANDOFF | 重复劳动、踩上一任的坑 |
| 2 | 每完成一件事 | 提交（`kbc.sh`） | 改动无法定位、无法回滚 |
| 3 | 改动要生效 | 先提交再重启 | 线上跑的是没进历史的代码 |
| 4 | 收工 | 打 tag + 更新 HANDOFF | 下一任接不上 |
| 5 | 任何时候 | `data/ sources/ logs/ shots/ venv/` 不进 git | 仓库膨胀到无法清理 |

## 5. 禁止操作（会造成不可逆损失）

| 禁止 | 原因 | 想做的时候怎么办 |
|---|---|---|
| `git reset --hard` | 直接丢弃工作区改动，可能是别人几小时的活 | 先 `git commit` 或 `git stash`，再回退 |
| `git checkout -- <文件>` | 同上 | `git stash push -- <文件>` |
| `git add -A` 后不看清单就提交 | 可能把 890MB 数据塞进历史，之后要 filter-repo 重写 | 提交前 `git diff --cached --stat` 看一眼 |
| 往 `data/` 放代码、往 git 放数据 | 边界一乱两边都坏 | 见规范第 2 节 |
| 手打 `cp x.py x.py.bak.20261208` | 有了 git 就有第二套历史，谁也说不清哪份权威 | 用 `git stash` / `git tag` |

## 6. 脚本还没装时（降级路径，效果等价）

`scripts/kbc.sh`、`scripts/kb_snapshot.sh` 可能尚未安装。此时手工照做：

    # 1) 暂存并**必须**看一眼清单
    git add -A
    git diff --cached --name-only
    # 2) 清单里出现 data/ sources/ logs/ shots/ venv/ 就立即停止
    git diff --cached --name-only | grep -E '^(data|sources|logs|shots|venv)/' \
      && { echo '有数据混进来，停止提交，先修 .gitignore'; git reset; }
    # 3) 按模板写四行正文后提交
    git commit
    # 4) 收工打 tag
    git tag handoff-<名字>-$(date +%Y%m%d-%H%M)

## 7. 不确定时看哪里

- 规范细则、恢复手册 → `docs/GIT-版本管理规范.md`
- 当前状态、已知问题、下一步 → `docs/HANDOFF.md`
- 历史台账（提交信息带 `Issue: ISSUES#<编号>`，用 `git log --grep` 反查）→ `docs/ISSUES.md`
- 开源仓库（Gitee）怎么推、凭据在哪、什么不能提交 → `docs/开源-Gitee仓库.md`

## 8. 开源仓库（Gitee）

用户 2026-12-13 定：知识中枢**开源**，源码与文稿都推到 <https://gitee.com/pcmsc/knowledge>（公开仓库）。
细则见 `docs/开源-Gitee仓库.md`，这里只放会踩死人的四条：

| # | 规矩 | 说明 |
|---|---|---|
| 1 | 推送只用 `./scripts/gitee.sh push` | 本地分支是 `macos`，远端是 `main`，裸 `git push` 会推错分支 |
| 2 | **禁止强制覆盖推送** | 脚本没有 force 选项；被拒就 `pull` 解决，永远别加 `-f`/`--force` |
| 3 | 令牌只在 `~/.config/knowledgehub/gitee-token`（0600） | **绝不写进仓库任何文件、不写进 `.git/config`、不进 commit** |
| 4 | `data/ dist/ logs/ venv/ models/` 与任何 Key 都不入库 | 这个仓库是**公开**的，提交前用 §6 的命令看一眼清单 |

范围：本仓只放知识中枢。NAS 版、Windows 版是用户另外单独开仓库/令牌的，不要往这一份里塞别的项目。

---

**最后一条**：如果发现自己想说「已完成」却指不出一个数或一行日志 —— 那它就是没完成。
这个项目被改坏过，从来不是因为有人不会写代码，而是因为把「看起来做完了」当成了「做完了」。
