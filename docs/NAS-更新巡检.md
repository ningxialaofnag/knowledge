# NAS 更新巡检 · 定时任务说明

**目标**：NAS（KFNAS）上的 DSH 会自己审计、改代码、提交。本机每小时去看一眼：

- 它还在改（工作区有未提交改动）→ **不动它**，只报告；
- 它提交了但这一轮没做完（HEAD 上没有 `handoff-*` 标签）→ **先不同步**，只报告；
- 它收工了（HEAD 干净、有 `handoff-*` 标签、有本机没有的提交）→ **同步、发版、推两个镜像、更新下载页与文档**。

> 规矩来自 `AGENTS.md`：NAS 上的智能体收工必须 `git tag handoff-<名字>-<时间>` 并更新 `docs/HANDOFF.md`。
> 没有这个标签 = 还在干，别把半成品发出去。

## 定时任务怎么建的

- 工具：DSH 的定时任务（schedule）。目标：**新建一个会话**（`new_once`），每次巡检消息都投到同一个巡检会话里。
- 频率：**每小时一次**（整点）。改频率/暂停：在 DSH 的「定时任务」里改。
- 消息内容（给巡检会话的指令）见本节末尾。
- 本机另有一个 launchd 任务 `com.kevin.kbsync`（每 30 分钟）只把**已经提交到主线**的改动同步到 Gitee / GitHub 镜像——
  它不管 NAS 有没有新东西，也不会发版。两者分工不同。

巡检消息（模板，修改时保持这五步）：

```
【知识中枢 · NAS 巡检】检查 NAS（KFNAS）上的 DSH 是否完成了新一轮更新并同步发布。
1. cd /Users/kevin/知识中枢 && ./scripts/kb_nas_check.sh
2. STATUS=error → 只报告 SSH 失败；不上报任何"已同步"。结束。
3. STATUS=up-to-date → 只回一句"NAS 无新提交"，不改文件、不推送。结束。
4. STATUS=updating 或 NAS_ROUND_DONE=no → 只报告"NAS 仍在改/本轮未收工"（文件数、HEAD、版本），不合并、不发布。结束。
5. STATUS=new-commits 且 NAS_ROUND_DONE=yes 且 LOCAL_DIRTY=0 → 严格按 docs/NAS-更新巡检.md 执行：
   ./scripts/kb_nas_fetch.sh → 审阅 nas-import 的提交 → 合并到主线 → 版本号/CHANGELOG → 测试 →
   打两个包 → 提交 → 推 Gitee 与 GitHub（kb_gh_push.sh）→ kb_release.py 上传并重生成下载页 →
   更新 docs/HANDOFF.md → 校验（kb_ver.sh --check、kb_download_page.py --check、kb_release.py --check-docs、
   secret_scan）→ 汇报结果。
若 LOCAL_DIRTY != 0：只报告"本机还有未提交改动，跳过本轮"，不动任何文件。
任何合并冲突、测试失败、推送失败：停下来报告，不发布半成品。
不登录修改 NAS；NAS 有未提交改动绝不合并。
```

## 巡检脚本（只读）

首次使用先在本机写配置（**不进仓库**，主机地址与 NAS 上的仓库路径都属于本机信息）：

```bash
mkdir -p ~/.config/knowledgehub
printf 'KB_NAS_HOST=<NAS 地址>\nKB_NAS_REPO=<NAS 上知识中枢仓库的绝对路径>\n' \
  > ~/.config/knowledgehub/nas-watch.env
chmod 600 ~/.config/knowledgehub/nas-watch.env
```

```bash
./scripts/kb_nas_check.sh
```

输出一组 `KEY=VALUE`，判断看 `STATUS`：

| 字段 | 说明 |
|---|---|
| `NAS_HEAD` / `LOCAL_HEAD` | NAS 与主线当前提交 |
| `NAS_BRANCH` / `LOCAL_BRANCH` | 一般为 `master` / `sync-055` |
| `NAS_VERSION` / `LOCAL_VERSION` | 两边 `config.py` 里的版本号 |
| `NAS_DIRTY` / `LOCAL_DIRTY` | 工作区未提交文件数 |
| `NAS_LAST` | NAS 最后一次提交时间 |
| `NAS_HANDOFF` | 指向 NAS HEAD 的 `handoff-*` 标签（空 = 没贴收工标签） |
| `NAS_ROUND_DONE` | `yes` / `no`（有收工标签 = yes） |
| `STATUS` | `up-to-date` / `new-commits` / `updating` / `error` |

退出码 0 = 正常（无论 STATUS 是什么）；2 = 本机缺 `~/bin/nas` 或 SSH 拿不到 NAS 状态。

## 同步步骤（人工 / 巡检智能体照着做）

### 1. 取回提交（不合并）

```bash
./scripts/kb_nas_fetch.sh
```

它会在 NAS 上打 `git bundle`（只读仓库）→ `scp` 回本机 → `git fetch` 到本地分支 `nas-import`。
NAS 工作区脏时脚本拒绝取（`--force` 才取，只读已提交历史）。

### 2. 审阅再合并

```bash
git log --oneline HEAD..nas-import        # 看这一轮都改了什么
git diff --stat HEAD...nas-import
git merge --no-ff nas-import
```

常见冲突只有 4 个：`config.py` / `CHANGELOG.md` / `README.md` / `docs/HANDOFF.md`。
处理原则：**代码以 NAS 为准，版本号与发版记录以主线为准**；两边都改了的文档合并保留，不丢内容。
禁止 `git reset --hard` / `git checkout -- <文件>` 丢改动（`AGENTS.md` 第 5 节）。

### 3. 版本号

公开序列不能撞号（0.0.63 曾与 NAS 内部版本撞过，后来统一取 0.0.76）。

```bash
./scripts/kb_ver.sh --show               # 当前版本
python3 scripts/kb_download_page.py --check | head -3   # 已公开发行的最新版本
```

- 合并后 `config.py` 里的版本 **必须大于已公开发行的最新版**；等于或小于就用 `./scripts/kb_ver.sh` 递增。
- 把这一轮的内容写进 `CHANGELOG.md` 顶部的版本条目（现象/改了什么；内部分批号对照写进 `docs/HANDOFF.md`）。
- 只改文档/页面、不动软件时可以不发版、不递增版本号，但更新下载页后必须 `kb_download_page.py --check` 通过。

### 4. 验证

```bash
./venv/bin/python tools/pycheck.py                       # 全仓语法 + 未定义名字，必须 OK
./venv/bin/python -m unittest tests.test_xxx             # 本轮涉及的测试（NEW 或 MODIFIED 的 tests/*.py）
# 改了界面才需要：
./tools/ui/audit.py --quick                              # 末行 FAIL: 0
```

NAS 提交信息里写了它跑过的测试与结果；本地至少复跑 `pycheck` 与新增/修改的测试。
UI 改动还要看 1440/390 截图（NAS 的 `docs/shots/` 或本机重截）。
若本轮改了界面：从 NAS 提交里的截图或本机重截一组，更新 `docs/screenshots/`，
并替换 `README.md` / `docs/下载.md` / `docs/README.md` 里对应过时的图——公开页面上的图必须等于当前界面。

### 5. 打包

```bash
./deploy/build_fpk.sh        # dist/kb-agent_<版本>_all.fpk（约 67MB）
./mac/installer/build.sh     # dist/知识中枢-<版本>-macOS.dmg（约 20MB）
```

两个脚本都从 `config.py` 读版本号，分别在 `deploy/.build`、`mac/installer/.build` 里构建，产物在 `dist/`（不进 git）。

### 6. 提交、推送、发版

```bash
git add -A && git diff --cached --stat                    # 先看清单，确认没有 data/、dist/、venv/
./scripts/kbc.sh "标题"                                    # 提交 + 台账
git tag v<版本>
git push gitee sync-055:main
./scripts/kb_gh_push.sh                                    # GitHub 镜像（SSH over 443，脚本自己选通道）
python3 scripts/kb_release.py                              # 上传两个附件到两边发行版
python3 scripts/kb_download_page.py                        # 重生成下载页并检查
git add docs/下载.md docs/HANDOFF.md && ./scripts/kbc.sh "v<版本> 发版记录：..."
```

注意：`kb_release.py` 的发行版说明取自 `CHANGELOG.md`；GitHub 附件名会自动改成 ASCII（`KnowledgeHub-<版本>-macOS.dmg`）。
推送后必须核对远端 `main` 的 SHA == 本地 HEAD；`kb_release.py` 跳过了同名同大小的附件，要看输出确认 2 个附件都在。

### 7. 更新交接单

`docs/HANDOFF.md` 顶部写：这一轮来自 NAS 的哪些提交/标签、改了什么（数量与要点）、验证结果、发版证据
（发行版 id、附件是否两站齐全、旧发行版是否清理、下载页当前版本）、部署状态（NAS 跑的是不是这一版）、下一步。
提交并推送后，`git status` 必须干净。

### 8. 收尾自检

```bash
./scripts/kb_ver.sh --check
python3 scripts/kb_download_page.py --check
python3 scripts/kb_release.py --check-docs
./scripts/secret_scan.sh --rev HEAD
```

四条都要通过；把结果写进回报（哪条命令、什么输出）。

## 失败时怎么办

| 情况 | 做法 |
|---|---|
| SSH 拿不到 NAS | 报告具体错误，等下个整点再查；不要绕过网络限制 |
| NAS 工作区脏 / 没贴 handoff 标签 | 只报告（`NAS_DIRTY` / `NAS_HANDOFF` 均已有字段），不动 |
| 合并冲突解不了 | `git merge --abort`，报告冲突文件，不发版 |
| 测试失败 | 不提交、不发版；把失败测试与输出写清楚 |
| 推送/上传失败 | 分类报告（Gitee / GitHub / uploads），重试一次，仍失败就停；版本号不退回，下次补齐 |
| 发版后下载页校验失败 | 先别推送页面，查是发行版附件没传全还是页面没重生成 |
