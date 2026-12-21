# AGENTS.md — 知识中枢 · 智能体工作协议

本文件是本项目**唯一**的智能体行为约定。任何模型、任何客户端，在这个目录里动手之前，
先花 60 秒读完第 0~5 节。

## 0. 铁律（最高优先级，2026-12-20 用户定）

- 只做 **当前项目的技术方案、开发手册、施工计划、用户明确纠偏** 范围内的工作；各项目以自己当前的文档为准，不写死版本号。
- 方案/手册/计划没写的，一律不做，除非用户点名通知。看到问题只登记 `docs/ISSUES.md`，不顺手修、不扩范围、不换架构。
- 没有用户明确命令，不改文件、不改配置、不改服务、不改端口；不另起独立进程/独立服务/独立端口；不做换壳；智能体必须融在知识中枢同一软件内。
- 每次开工、接管、交接、动作前，先核对本铁律。涉及生产/线上改动，先报方案与范围，用户确认后才动手。
- 交接单和开工卡必须重复写明本铁律与当前批准范围；范围以用户最新明确通知为准。
- 本铁律高于本文件其余全部规则。

> **2026-12-21 最新批准范围（用户指令）**：清理旧版办公智能体（`agent/`、`writing_v2/`、`channels/`、旧页面/路由/测试/资源）以及与本系统无关的文件（过期截图、旧构建产物、旧备份、临时数据），核对仓库体积；保留运行数据、旧站知识功能、证据链与许可文件。智能写作第二轮优化已于 2026-12-21 09:46 由用户回复“继续”恢复（当前 22C/22D/22E/22F；22A/22B 已完成）；版本口径仍为 **0.0.111**（第二轮完成后为 **0.0.112**），不推镜像、不打正式包。用户 11:37 已明确确认切生产，11:40 完成生产 `kb-next`/`kb-next-gw` 切到 `rag-stack/kb-next` 合并源码并重启（22E）；22C 五稿在生产补跑。第二轮范围见 `kb-next/docs/施工计划-智能写作第二轮完善.md`，清理范围见 `docs/evidence/cleanup-20261221/` 与 Timeline「清理旧智能体与无关文件」。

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
- **若当前任务属于第二步智能体改版（`kb-next`）**：先读 `kb-next/AGENTS.md` 的「开工硬闸门」与 `kb-next/docs/施工计划-第二步智能体改版.md` §0/§6，按开工卡六项执行；范围只认当前项目方案/开发手册/施工计划，不认记忆和临场讨论；计划外只登记 `ISSUES`；出现重画/换主链路念头立即停手核对。具体以 `kb-next` 仓库协议为准。

## 2. 干活：一件事 = 一次提交

- 不要把「顺手改的五个不相干文件」混进同一条提交，否则回滚时只能整条扔。
- 提交信息必须含四行：**现象 / 根因 / 修法 / 证据**。
  **证据指不到一条命令输出或一行日志，就不许写「已修复」。**
- 改了界面 → 跑 `tools/ui/audit.py`，末行必须 `FAIL: 0`。
- 改了代码 → **先提交，再**重启对应服务：
  - 旧站（`kb-app-legacy`，8770）：`./restart_app.sh`；
  - 新智能体（`kb-next`，127.0.0.1:8765）：`kb-next/scripts/restart_app.sh`；
  - 网关（`kb-next-gw`）：`sudo -n systemctl restart kb-next-gw`。
  根目录 `restart_app.sh` 只重启旧站，不能用来重启新智能体（2026-12-21 已改为优先识别 `kb-app-legacy`）。

## 3. 收工：交出去，不是放下

    ./scripts/kbc.sh "标题"                                    # 提交 + 写台账 + 记 Agent 名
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

---

**最后一条**：如果发现自己想说「已完成」却指不出一个数或一行日志 —— 那它就是没完成。
这个项目被改坏过，从来不是因为有人不会写代码，而是因为把「看起来做完了」当成了「做完了」。

---

## 8. 版本与发版：一条主线，两台机器都跟它

2026-12-13 作者定：**macOS 版和飞牛 NAS 版都由同一条主线更新**，不要各自为政。
当时的状况是两边各干了 30 来条提交（NAS 做外部采集/系统设置到 0.0.55，Mac 做原生版到 0.0.52），
谁也不知道对方改了什么，合并花了半天。别再来一次。

| 角色 | 在哪 | 做什么 |
|---|---|---|
| **主线（权威）** | 这台 Mac 的仓库，分支 `sync-055`，推送 `gitee main` | 所有代码改动只在这里做；`./scripts/kbc.sh` 提交；`git push gitee sync-055:main` |
| **公开展示（国内）** | https://gitee.com/pcmsc/knowledge | 只做镜像，README / LICENSE / 打赏码以这里显示为准 |
| **公开展示（海外）** | https://github.com/ningxialaofnag/knowledge | 只做镜像。推它**别用 `git push`**，用 `./scripts/kb_gh_push.sh`（脚本自己挑能通的 IP；说明见 `~/Documents/知识中枢-GitHub镜像说明.md`） |
| **飞牛 NAS 部署** | `kevin@KFNAS:/vol2/@appdata/trim.knowledgehub/rag-stack` | **只拉取，不开发**：`git fetch gitee && git merge --ff-only gitee/main && ./restart_app.sh` |
| **同事机** | `Hnas`（NAS-2，0.0.51） | 升级要单独确认（它有自己的数据与在现场跑的活） |

> 主机别名 `KFNAS` / `Hnas` 对应的内网地址不写进仓库（开源仓库不放内网 IP）；
> 需要时看 `~/bin/nas` 或本机记忆，别在提交里贴。

四条规矩：

1. **改代码只在主线改**。在 NAS 上直接改会被下一次 `--ff-only` 合并挡住（或者更糟：被覆盖）。
2. **NAS 上的版本号永远等于主线**。发现 NAS 显示的不是最新版，就拉一次 + 重启，别在 NAS 上手动改版本号。
3. **两边都要验证**：主线改了界面，Mac 上跑 `tools/ui/audit.py` / `matrix.py`；NAS 拉完要看
   `curl 127.0.0.1:8765/api/about` 的 version，再点一眼首屏（NAS 有真数据，Mac 是空库，问题形态不一样）。
4. **用户可见的改动 = 推一个修订号**：`./scripts/kb_ver.sh`（自动 +1 并插 CHANGELOG 空条目），
   补正文后再 `kbc.sh`。版本号只认真实状态——`config.py` 的当前值和 git 历史，
   **不认任何人口述的数字**（"好像是 0.55 吧"一律不作依据，跑 `./scripts/kb_ver.sh --show` 看实际值）。
5. **两边镜像都要跟**：推完 `gitee main` 再跑 `./scripts/kb_gh_push.sh`（GitHub 镜像）。
   只推一边，海内外读者看到的就是两个不同版本的软件。

收工自检：`./scripts/kb_ver.sh --check` 必须 ✓，否则就是「代码改了、版本没动」。
