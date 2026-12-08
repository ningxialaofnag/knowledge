# 知识中枢 · 交接单（HANDOFF）

更新时间：**2026-12-08 13:25**（19:00 起由 GLM 5.4 接续，12-08 10:00 增补版本管理机制，10:05 补第二份历史）　｜　写单原因：微信里这一轮上下文太长，用户用 `/new` 开新会话。
新会话**没有**上一轮的对话记忆，只有这份文件和 `~/.dsh` 里的记忆快照 —— 先读完再动手。

---

## 0.1 最新一次交接（2026-12-08 13:25，lead）

用户：「它的输出格式都是…写成一个文档存在一个地方发给你，这个不是很理想，他应该在对话框里
把原文打出来……如果放在一个文件里边，那么这个文件要能打开啊……因为现在是远程嘛，
不在同一个IP段打开这个文件是有困难的」。已做：

1. **正文进对话框**：`pipeline._report` 带 `final_text`；`_writing_answer` 返回 `body`，
   交付物只列名字不再印 `/vol2/…`；前端回答最上面是「定稿正文 · N 字」，可复制、可收起、
   可点「预览」。
2. **文件在线看**：新增 `doc_preview.py`（docx→mammoth / xlsx→openpyxl / md→markdown）
   + `/api/out?run=&f=`，四件交付物都能在同一页里看，不经过下载；`_dl_links` 每条同时给
   `preview` 与 `url`，前端「点行=看，右侧 ⬇=下载」。
3. **预览层**：全屏、自己滚、可复制文字、可关；浏览器返回键也能关（`#outView` 进了
   `ovlAnyOpen`）。
4. **顺手的**：交付文件名不再印整句口语（`_title_of` 剥「包括…」「我看一看效果怎么样」）。

实测（真实出稿 run `20261208_131107_2692f8`）：正文 1057 字回到接口、DOM 1016 字；
四件 `/api/out` 全 200，越权/未知 400/404；360/390/768/1440 四档 `bad=0 docOverflow=0`，
顶栏一行 38px；预览层 iframe 内可滚（0→400）、“复制文字”可用；`tests/test_out_view.py`
24 项、`tests/test_title.py`、`tests/test_writing_v2.py` 全过；`tools/ui/audit.py` FAIL:0。

还剩什么：
- **预览 ≠ 排版预览**：分页/页边距/红头版记要看下载的 docx；若要做真排版，可接
  `dsh-office-kit` 的 wasm 渲染（仓库已有用它的地方），代价是多一层依赖。
- 微信内置浏览器仍可能拦 `attachment` 下载；要「文件直接进微信」得走公众号/客服消息。
- 标题仍是「从原话里切」，建议下一步让需求解析直接产 `spec.title`，并允许出稿后改标题。
- 出稿后没有「在服务器上打开 exports 目录」的入口（原来的绝对路径被去掉了）。

---

## 0.1 最新一次交接（2026-12-08 12:50，lead）

用户要「出稿后能往下拉，看见它到底引用了哪些对话记录/材料/标准」。已做：

1. **依据数据**（`writing_v2/pipeline._evidence`）：逐条素材（库/标题/来源/锚点/标准号/
   摘录/字数 + 是否真进了定稿）+ 核查表逐条（原文片段/规范原文/问题/建议/来源库）+ 冲突，
   写进 `report['evidence']`；`app._writing_answer` 带回接口（此前恒为空）。
2. **手机上看得到**（`templates/main.html`）：回答下面铺「依据与引用」区块，按来源库分组，
   第一行是引到的内容，第二行是出处；点行看摘录，默认 6 条 + 展开全部，整块可收起。
   桌面侧栏同步列出素材。
3. **清理工具**（`tools/purge_worklib.py`）：`--grep` 改正则并打印命中片段——字面匹配
   `2239` 会连正确的 `22239` 一起命中，要用 `(?<!\d)2239(?!\d)`。

实测：run `20261208_124143_184886` 出 18 条素材/2 条进定稿/5 条核查；390 与 360 宽 0 越界，
区块可收成 36px；`tools/ui/audit.py` → `== FAIL: 0 ==`。

还剩什么：
- 「进定稿」是标准号/摘录命中的启发式，不是逐句引用映射；要精确得在起草时记录引用 id。
- 「规范原文」一列偶尔落成素材原文（audit 既有），下一步区分「规范命中/素材命中」。

---

## 0.1 最新一次交接（2026-12-08 12:44，lead）

用户定调：**成稿库只收定稿正文，过程产物不要**（原话「只收藏定稿啊，过程产物不需要，这个是对的」）。

改了什么：
1. **入库口径**（`work_library.is_artifact` + `add_output` 拒收）：审稿意见、合规差异核查表、
   疑点清单、素材索引、运行报表这类过程产物进不了成稿库；`tools/kb_ingest.py` 同一道门槛。
   理由写在代码注释里：过程产物进库 → 下一轮当 Tier1 过往定稿召回 → 系统引用自己的过程输出
   （12:33 那条 2239 笔误就是这么转起来的）。
2. **出库能力**（`work_library.forget` + `tools/purge_worklib.py`）：索引/正文 md/向量块/知识页
   四处一起删，`--grep` 按字样定位、默认 dry-run。
3. **清理线上污染**：删掉 3 份被打坏的「通知_定稿」（oba1920fa / o75713c1d / o13a49962），
   删后 `--grep 2239` 无匹配、3 个知识页不存在、向量库残留来源 `[]`。
4. 测试 `tests/test_worklib_policy.py`（22 项）；台账 `docs/ISSUES.md` 2026-12-08 12:44 条。

还剩什么：
- 拦截只按字面词（审稿/核查表/疑点…），要更严可改成白名单（只放 `*_定稿`）。
- 短信/微信内置浏览器对 `<a download>` 仍可能只预览不落盘（上一条遗留项）。

---

## 0.1 最新一次交接（2026-12-08 12:30，lead）

改了什么：
1. **交付标题**不再照抄口语（`writing_v2/pack.py:_title_of` 重写，提交 80b67db）——
   事故原句「…以及他提的一些建议以及我的一些想法，然后生成一个智能中枢。升级的一个方案。」
   现在出「智能中枢升级方案」；公文文种保留「关于…的通知」里的「的」。测试 `tests/test_title.py`（16 项）。
2. **手机上看不见回答**（提交 996001a）：`.agent-flow` 在 ≤900px 改成单行横滑，
   对话区兜底 `min-height:min(46vh,380px)`；渲染后把最后一条消息顶部对齐可视区上沿。
   实测 360 宽：流程条 375→36px、对话区 66→405px。
3. **交付物可下载**（提交 996001a / fd9d4ae）：新增 `/api/dl?run=&f=`（只认运行记录里登记的
   四个键，拒绝任意路径），答案前渲染四颗按钮。真实出稿 run `20261208_122817_903158` 四个 URL 全 200。

还剩什么：
- 微信内置浏览器对 `<a download>` 多半只预览不落盘；要「文件直接进微信」得走公众号/客服消息发文件。
- 流程条横滑才能看全部 14 步，可考虑手机上折成「14 步 · 68s ▾」。
- 「无依据句」仍按取样块判定（见上一节遗留）。

---

## 0.1 最新一次交接（2026-12-08 11:20，lead）

改了什么：对话类任务取料从「全库向量检索 + 事后按日期裁剪」换成「先按来源+日期取块」。
新文件 `writing_v2/convfetch.py`；`router.route` 在「点名来源（豆包/小蜜/DSH）+ 时间范围」时走它；
答案与素材清单按天报「哪天几块、几点到几点」。连带修三处：审稿/终审素材不再只给前 8 条、
无依据句不再按高严重度重复扣分、起草门禁缺要素不再整单判死。

实测（线上 `/api/ask`）：同一句「用这个豆包这两天跟我的对话写个知识中枢提升方案」
素材 21 条全部来自 对话/豆包（12-07 93 块、12-08 29 块），50 秒出稿、终审通过、合规 100。
细节与证据见 `docs/ISSUES.md` 2026-12-08 11:15 条。

还剩什么：取样只取 21/122 块，没入选的块被引用时仍会判「素材里查无依据」（本轮 1 处）。
要彻底消掉，得把「无依据」判定从「看取样块」改成「回查全区间」。

---

## 0. 三十秒上手

| | |
|---|---|
| 访问 | <http://192.168.1.18:8765/>（局域网；飞牛 App 里也有入口） |
| 代码 | `/vol2/@appdata/trim.knowledgehub/rag-stack`（属主 kevin，venv 在 `./venv`） |
| 服务 | `kb-app`（网页 8765）/ `kb-api`（检索 API 8766）/ `kb-gw`（飞牛入口 socket） |
| 看状态 | `systemctl status kb-app --no-pager`、`curl -s 127.0.0.1:8765/health` |
| 重启 | `./restart_app.sh "原因"`（2 秒级；会写维护窗口 `data/stability/maintenance.jsonl`） |
| 改前端 | **不用重启**：`templates/main.html` 按 mtime 热载（`app.py: main_page()`） |
| 验收 | `venv/bin/python tools/ui/audit.py` → 末行必须 `== FAIL: 0 ==`（全套 30–60 分钟；日常先跑 `--quick`） |
| 版本管理 | 开工先 `git log --oneline -10 && git status --short`；收工 `./scripts/kbc.sh "标题"` + 打 tag + 更新本文件。规矩见根目录 `AGENTS.md`。历史有两份：本仓 `.git` + 裸仓库 `/vol2/@appdata/trim.knowledgehub/kb.git`（每晚 03:40 自动推，也可手动 `./scripts/kb_push_mirror.sh`）。参考点：`baseline-v0` = 基线，`handoff-*` = 每次交接 |

---

## 1. 现在的状态（2026-12-07 10:38 实测）

```
health: docs 7224 · chunks 95159 · nodes 13065 · edges 35094 · rss 1655MB
入库进度: total 5530 · completed 5530 · pending 0 · processing 0 → 100.00%
workdocs 5530 · kpages 852 · 对话 395 天 14187 条
```

10 个页面：知识工作台 / 知识问答 / 语义检索 / 文档管理 / Wiki知识库 / 知识图谱 /
外部采集库 / 评估与优化 / 对话记录 / 系统设置。

---

## 2. 最近做了什么

**2026-12-06**：家目录从 `trim.openclaw` 迁到 `trim.dsh`（详见 `docs/接手说明-2026-12-06.md`）。

**2026-12-07 早**：入库/内存/GPU 优化（见 ISSUES 07:00–07:30 几条：OCR 批处理、内存上限、GPU 启用）。

**2026-12-07 09:20–10:20：问答页 UI 按设备档位整体重做**（本轮主活，用户逐条反馈驱动）

1. **三条退路**：资料提供区/历史对话在窄屏改左右抽屉，抽屉三明治结构——
   顶栏「← 返回对话」+ 底栏「← 返回对话」固定，中间 `.ap-scroll` 自己滚；
   遮罩可点；新增**返回守卫** `ovlGuard()/ovlRelease()`（`main.html` 约 5506 行），
   手机返回键只关层、不退出页面，关层时把历史记录还回去（80ms 去抖，左右抽屉对切不打乱）。
2. **提交材料入口**：输入框左侧常驻「＋ 附件」（带份数角标）+ 已附材料胶囊；
   两个标签的空态各有一行「＋ 上传材料 / 粘贴文字」。
3. **标签不丢内容**：`AGENT.threads` 为「问答 / 素材汇编」各存一份消息。
4. **断点重排**：问答页三栏断点 **1100 → 1200**（1101–1200 三栏时中间列只剩 350–480px，
   头部挤成三行）；新增 `≤400` 极窄层（检索范围横滑不折行、头部压两行、文档操作组组内换行）、
   `max-height:480` 矮屏层（横屏对话区 65px → 167px）；全站固定高度容器补 `100dvh` 回退。
5. **新增回归门** `tools/ui/audit.py`：16 个真实档位 × 10 页 + 交互断言
   （按钮可见可点、检索范围不折行、抽屉两条返回在屏内、弹窗按钮在屏内、
   对话区 ≥110px、返回键只关层、切标签不丢对话、0 console 报错）。

最近一版证据（全部最后一轮复跑）：

- `tools/ui/audit.py`：16 档 × 10 页 = **160 组合全 ok**，`== FAIL: 0 ==`，console 报错 0
- `tools/ui/matrix.py`：5 档 × 10 页 + 抽屉展开态 = 60 组合，`== 0 ==`
- 抽屉专项：20 项 + 对切/叠层 7 项，全 PASS
- 台账：`docs/ISSUES.md` 2026-12-07 09:26 / 09:46 / 10:42 三条；规矩：`docs/UI-RESPONSIVE.md`

**2026-12-07 10:22–10:40：入库掉到 97% 的排查与修复**（用户上午发现的）

1. 现象：首页进度条 100% → 97.34% 卡住；后台无入库进程；`reingest_doc.log` 连续 10 轮 `成功0 失败146`。
2. 根因是两个缺陷叠加：`tools/reingest_legacy_doc.py` **先 delete 后 ingest**（失败即丢文档）；
   `tools/profile.py` **顶掉标准库 `profile`**，导致 torch 加载 cProfile 失败，
   外层显示成误导性的 `Could not import module 'PreTrainedModel'`。
3. 修法：去掉多余的 `delete_source`；两个脚本从 `sys.path` 摘掉 `tools/`；
   新增 `tools/recover_missing.py`（只补不删）。
4. 结果：补齐 161 篇，`completed 5383 → 5530`，进度 **100.00%**，`failed 0`。
5. 台账：`docs/ISSUES.md` 2026-12-07 10:30 条。

---

## 3. 关键文件（动手前先看这些）

| 文件 | 说明 |
|---|---|
| `templates/main.html` | 单页前端（约 5900 行，全部界面）。CSS 在一个 `<style>`，JS 分两个 `<script>` |
| ↗ 断点 | 样式尾部 `@media 1500 / 1280 / 1200 / 900 / 560 / 400 / max-height:480` |
| ↗ 抽屉与返回 | `.agent-side` `.agent-right` `.ap-hd` `.ap-ft` `.ap-scroll`；`ovlGuard/ovlRelease`（约 5506 行） |
| ↗ 问答 | `setAgentMode` `renderAgentChat` `agentAttach` `openMaterialsPanel` |
| `app.py` | Flask 主站（8765）；页面模板按 mtime 热载；`/api/*` 一大堆 |
| `agent/`、`agent_materials.py` | 智能体、资料提供区（上传/粘贴/档案）后端 |
| `qa_engine.py`、`hybrid_search.py` | 检索与问答 |
| `tools/ui/audit.py` | 多设备一体巡检（**改界面必跑**） |
| `tools/ui/matrix.py` | 越界细查 + 逐档截图 |
| `tools/recover_missing.py` | 补齐「磁盘有、库里无」的文档（只补不删；`--dry-run` / `--include-failed`） |
| `tools/reingest_legacy_doc.py` | 老格式（.doc/.wps）干净重入库（**已修掉先删后写的坑**） |
| `tests/*.py` | 后端单测；跑单个：`venv/bin/python tests/test_xxx.py` |
| `docs/UI-RESPONSIVE.md` | 断点表与硬规矩 |
| `docs/ISSUES.md` | 缺陷台账（现象→根因→修法→状态），**新缺陷必须补一条** |
| `deploy/build_fpk.sh` | 打 fpk 安装包（rsync 整个仓库，模板自动带入；**现在不要打**） |
| `deploy/reanchor.py` | 把 systemd/cron 的**绝对路径**重新锚定到安装位置（不是同步模板） |

---

## 4. 必须守的规矩（违反就是返工）

1. **界面一次过所有尺寸**：手机/平板/电脑同步设计，不是做完大屏再补小屏；改完 `audit.py` 0 FAIL 才算完成。
2. **全屏浮层必须三条退路**：可见的带字返回按钮（不是只有一个 ✕）、点遮罩关闭、返回键关闭；
   返回按钮**不许被滚走**（顶/底固定）。
3. **断点按「中间列宽度」定**：三栏布局中间列 < 500px 就必须改单列 + 抽屉。
4. **缺陷当场修**：修完要有实测/测试证据并记进 `docs/ISSUES.md`；不口头留「以后修」。
5. **不打安装包（fpk）**：等用户本人验收通过、明确要求后再打；中途 dist 只算自测包。
6. **CPU 时段**：工作日 08:30–12:00 与 14:30–18:00 不要占满机器；其余时间可全速。
7. **别让 `tools/*.py` 和标准库同名**：`tools/profile.py` 已踩过一次雷（见 ISSUES 10:30 条）。
   凡新增 `python tools/xxx.py` 这种直接执行的入口，脚本里必须把
   `sys.path` 中的脚本目录摘掉（或改成 `python -m tools.xxx`），否则 torch/cProfile 会崩。
8. **动代码必留痕**：改动走 `./scripts/kbc.sh "标题"`（提交信息含现象/根因/修法/证据），
   收工打 `handoff-<名字>-<时间>` tag 并更新本文件。`data/ sources/ logs/ shots/ venv/` 永不进 git；
   手打 `cp x.py x.py.bak.*` 不再使用（git 就是第二套历史）。细则见根目录 `AGENTS.md`。

---

## 5. 常用命令

```bash
cd /vol2/@appdata/trim.knowledgehub/rag-stack

curl -s 127.0.0.1:8765/health            # docs/chunks/nodes/rss
curl -s 127.0.0.1:8765/api/stats         # 入库状态、对话、知识页
./restart_app.sh "改了什么"               # 重启主站（写维护窗口）
systemctl restart kb-app                 # 等效的 systemd 方式

venv/bin/python tools/ui/audit.py        # 16 档 × 10 页 + 交互断言（全套 30–60 分钟）
venv/bin/python tools/ui/audit.py --quick          # 关键 6 档（先跑这个）
venv/bin/python tools/ui/audit.py --pages agent    # 只验一页
venv/bin/python tools/ui/matrix.py       # 越界细查 + 截图（约 8–12 分钟）

tail -40 docs/ISSUES.md                  # 最近修了什么
pgrep -af "bulk_ingest|kpage"            # 有没有后台作业在跑
```

---

## 6. 微信这边怎么开新会话

微信里发 **`/new`**（等价 `/session new`）：在当前工作目录
`/vol2/@appdata/trim.knowledgehub/rag-stack` 建一个空白会话并绑定过去
（若已有空白会话则复用）。**新会话不带上一轮的对话记忆**，所以它醒来只会看到：

- 本文件 `docs/HANDOFF.md`
- `~/.dsh` 的 USER.md / MEMORY.md 记忆快照
- 工作区里的代码与文档

其它有用命令：`/session list`（列会话）、`/session switch <n>`（切回旧会话，旧上下文都在）、
`/status`（会话/agent 状态）、`/help`（全部命令）。

> 想接着旧对话干活就别开新会话，直接 `/session list` 找到那一轮切回去。

---

## 7. 还没做的（下一轮从这里开始）

1. **等用户验收** 2026-12-07 这一轮 UI 改动（他会在手机/平板/电脑上分别试，有问题会直接报）。
2. 用户提出「平板、电脑上也可能出问题」→ 已按 16 档跑过并通过；
   但他实际设备上如果仍看到异常，**先要截图和尺寸**（他习惯发截图），再按 `audit.py --profiles <宽x高>` 复现。
3. 打包（fpk）**不要先做**：等用户明确说「可以打包」再 `./deploy/build_fpk.sh`。
   模板会被 rsync 自动打进 `app.tgz`，不需要额外同步（旧台账里「打包前跑 reanchor.py 同步模板」这句是错的，别照做）。
4. `docs/ISSUES.md` 里历史遗留项（Q-12～Q-17 已修，新的看台账末尾）。

---

## 8. 变更记录

- **2026-12-08 10:05** 补「第二份历史」：建裸仓库 `kb.git` + `scripts/kb_push_mirror.sh` + cron
  `40 3 * * *` 每晚推送；打 tag `baseline-v0`、`handoff-dsh-flash-20261208-1000` 并推远端。
  用 cron 干净环境实测两个脚本退出码 0，排除「手动能跑、crontab 跑不了」。
- **2026-12-08 10:00** 建立版本管理机制（基线 `d426d76`）：新增 `AGENTS.md`（+`CLAUDE.md`/`.cursorrules` 软链）、
  `docs/GIT-版本管理规范.md`、`scripts/kbc.sh`、`scripts/kb_snapshot.sh`、`scripts/pre-commit`；
  cron 每 30 分钟自动存档、重启前自动快照、体检新增「版本库」检查。规矩见 §4 第 8 条。
- **2026-12-07 10:42** 补 §1 状态、§2 入库修复、§4 第 7 条（sys.path 陷阱）、§3 新文件。
- **2026-12-07 10:20** 本文件重写（Migrate 到新路径后的第一份当前版交接单）。
  旧的 12-05 版内容已被 `docs/接手说明-2026-12-06.md`（迁移说明）与 `docs/ISSUES.md`（逐条台账）取代，
  本文件只保留「当下能用」的信息。


---

## 第一轮（2026-12-07 18:58 起，进行中）—— 消灭「静默死亡」

计划书：`docs/ROUND1.md`。台账：`docs/ISSUES.md` 最后 4 条。

已修（都有实测证据）：

1. **夜间编译断四天**——cron 补 `5 * * * *` 每小时兜底拉起、`chmod 755`、`doctor.py` 新增「夜间编译 / 图谱新鲜度」两行，
   现在链路停了当天就能看见。
2. **190 篇「永久放弃」是幽灵**——全是迁移前 `/vol2/@appdata/trim.openclaw/...` 的旧路径，盘上一篇都不在。
   `tools/dead_report.py --purge-stale` 已清 251 条，真死信 0。新增按 sha 自动复活、按原因归类（`fail_reason`）。
3. **碎片合并闸门只比增量**——275 个碎片被判「不用合并」；且 `cleanup=10min` 每合一次让库翻倍（303→597MB）。
   改成绝对闸门常开 + `cleanup=0`，实测 **275→1 个碎片、597→298MB、4.2s、行数不变**。
4. **JSON 解析无兜底 / 对话导入 3 分钟一写**——解析失败先剥围栏再重试一次；对话导入降到 `*/10`。

还在跑：夜间编译清 259 篇积压（窗口 18:00–08:30，每批 30 篇，约 15–20s/篇）。

验收口径（第二轮开始前必须满足）：
- `doctor.py` 结论 `全部正常`
- `night_state.json` 的 `backlog` 归零（或只剩明确不可编译的）
- `向量库碎片` 稳定在个位数～几十个
- 上面三条都成立后，再动检索质量/界面

**别踩的坑**：`pkill -f night_run.sh` 会连自己一起杀（命令行里含同样字符串），要按 PID 杀；
`night_state.json` 的键是绝对路径，目录再迁移时必须同步重建 `failed_attempts`，否则又会长出幽灵死信。
