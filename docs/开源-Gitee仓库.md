# 开源仓库：Gitee（每个智能体动 Git 之前先读这一份）

> **一句话**：代码和文稿都往 `gitee` 这个远程推；本地分支叫 `macos`，远端分支叫 `main`；
> 推送只能用 `./scripts/gitee.sh push`，**禁止 force**；令牌在本机 `~/.config/knowledgehub/gitee-token`，
> **绝不写进仓库里的任何文件**。

最后更新：2026-12-13 14:45（lead）｜第一次绑定并推送：`0d4115c` → `gitee/main`

---

## 1. 仓库信息

| 项 | 值 |
|---|---|
| 仓库 | <https://gitee.com/pcmsc/knowledge> |
| 账号 | `pcmsc` |
| 可见性 | **公开**（开源，所有人可见） |
| 用途 | 存放知识库软件的**源码与文稿**（用户 2026-12-13 定） |
| 默认分支 | `main` |
| 本地分支 | `macos`（这条分支 = 当前在维护的版本） |
| 远程名 | `gitee` |
| 首次推送 | 2026-12-13 14:44，`0d4115c` → `refs/heads/main`（476 个文件，`.git` 8.4MB） |

**范围**：这一份只对应「知识中枢」这个项目。用户会为 NAS 版、Windows 版**另外单独申请令牌和仓库**，
不要把别的项目的代码推到这里。

## 2. 凭据在哪（不在仓库里，别找也别问）

| 东西 | 位置 | 权限 | 内容 |
|---|---|---|---|
| Gitee 私人令牌 | `~/.config/knowledgehub/gitee-token` | `600` | 一行 32 位十六进制 |
| Git 凭据（给 git 用） | `~/.config/knowledgehub/git-credentials` | `600` | `https://pcmsc:<令牌>@gitee.com` |

- 仓库本地配置里已经设好 `credential.helper = store --file=…/git-credentials`，
  所以 `git push/fetch` 走 HTTPS 时自动认证，**URL 里不带令牌**。
- 令牌**只在内存和这两个 0600 文件里出现过**，没有写进 `.git/config`、没有写进任何跟踪文件、没有进 commit。
- 换机器/令牌轮换时怎么重建：
  1. 到 Gitee「设置 → 私人令牌」新建一个（勾 `projects` 权限）；
  2. `mkdir -p ~/.config/knowledgehub && chmod 700 ~/.config/knowledgehub`
  3. 令牌写进 `gitee-token`，再生成 `git-credentials`，两个都 `chmod 600`；
  4. `./scripts/gitee.sh check` 验证。

## 3. 日常三条命令

```bash
cd /Users/kevin/知识中枢

./scripts/gitee.sh check      # 只验证令牌与连通性
./scripts/gitee.sh status     # 本地改了哪些 + 远端 refs
./scripts/gitee.sh push       # 当前分支 → gitee/main（工作区必须先干净）
./scripts/gitee.sh pull       # gitee/main → 当前分支（--no-rebase）
```

为什么要有这层脚本：本地 `macos` 和远端 `main` 名字不一致，裸 `git push` 会推成 `macos` 分支，
裸 `git pull` 又不知道拉哪个；脚本把 refspec 固定住，谁都不会推错。
**它没有任何 force 选项，也不接受参数去拼 force。**

提交仍然走项目规矩（一条改动 = 一次提交，四行正文）：

```bash
./scripts/kbc.sh "标题" --what "现象…" --why "根因…" --how "修法…" --proof "证据…"
./scripts/gitee.sh push
```

## 4. 五条硬规矩（用户 2026-12-13 的要求，逐条对应做法）

| 用户要求 | 做法 |
|---|---|
| ① 本地 Git 初始化、绑定远程 | 已有仓库，加远程 `gitee`；首次已推 `0d4115c` → `main` |
| ② 能拉、能加、能改、能推 | `./scripts/gitee.sh pull / push`；新增文件照常 `git add`（先看清单） |
| ③ 每次提交写清楚说明 | 走 `./scripts/kbc.sh`，提交信息含 现象/根因/修法/证据 四行 + `Agent:` |
| ④ **禁止强制覆盖推送** | 脚本里没有 `-f`；推送被拒时只允许「先 pull 再推」 |
| ⑤ 文档、代码变更都进这个仓库 | 收工时 `kbc.sh` 提交 + `gitee.sh push`；`data/ dist/ venv/ logs/` 除外 |

## 5. 什么绝对不能进仓库

1. **令牌、API Key、口令**：`.gitignore` 已挡住 `.gitee-token`、`*.token`、`deploy/.env`；
   真实 Key 只放 `models.json`（本地，不入库）。
2. **用户数据**：`data/ sources/ logs/ models/ shots/ backups/ inbox/ exports/` —— 已在 `.gitignore`。
3. **大件产物**：`dist/`（DMG 28MB）、`*.docx/*.pptx/*.pdf`、`wiki_graph.html` —— 已在 `.gitignore`。
4. **别人项目的代码**：这个仓只放知识中枢。
5. **内网拓扑细节以外的东西**：现有台账里出现过 `192.168.1.x`（内网私有段，公开无风险），
   但别往里加真实口令、客户资料、同事的个人信息。

提交前自查（`AGENTS.md` §6 的降级路径也适用）：

```bash
git add -A && git diff --cached --name-only
git diff --cached --name-only | grep -E '^(data|sources|logs|shots|venv|dist)/' && {
  echo '有数据/产物混进来，停止提交'; git reset; }
```

## 6. 排障

| 现象 | 原因 | 处理 |
|---|---|---|
| `Authentication failed` / `403` | 令牌失效、被删、或没勾 `projects` | 重新生成令牌，按 §2 重建两个文件 |
| `non-fast-forward` / `fetch first` | 远端有别人的新提交 | `./scripts/gitee.sh pull`，解冲突，再 `push`。**不许 `--force`** |
| 推上去发现分支叫 `macos` | 裸 `git push` 推了同名分支 | 用脚本推；`git push gitee :macos` 删掉误推的分支（只在确认远端没有别的东西时） |
| `gitee 403` 但网页能开 | 代理/网络策略拦了 API，或令牌缺 scope | `./scripts/gitee.sh check` 看是读还是写失败 |
| 想确认远端到底有什么 | —— | `git ls-remote --heads gitee` |

## 7. 关联

- 版本管理总规矩 → `AGENTS.md`（§4 五条硬规矩、§6 降级路径）
- 细则与恢复手册 → `docs/GIT-版本管理规范.md`
- 另一份历史（自建裸仓库镜像，每晚 cron 推）→ `scripts/kb_push_mirror.sh`，与 Gitee 互不影响
- 这一阶段的进度与欠账 → `docs/mac/进度-安装器与壳.md`
