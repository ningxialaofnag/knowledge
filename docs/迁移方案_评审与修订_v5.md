# 迁移方案评审与修订建议 v5

**基线文档**：《OpenClaw 彻底清理 · 三系统独立化方案 v4（送审版）》
**评审方**：本机（KFNAS 192.168.1.18）内运行的 agent，评审时身份 uid=990(trim.openclaw)
**评审方式**：只读核对。未改动任何文件、未重启任何服务、未停任何进程。
**评审时间**：2026-12-06 18:40–19:10 CST
**结论**：v4 的骨架保留，三条结构性前提需修正，另补 11 项漏项。修正后可作为执行基线。

---

## 0. 这份文档是什么

不是替代 v4，是**对 v4 的逐条修订**。结构：

- 第 1 节：只读核对到的机器事实（带命令，可复现，供对方独立验证）
- 第 2 节：三条结构性修正（不修正则无法执行）
- 第 3 节：逐节修订条款（对应 v4 章节号）
- 第 4 节：v4 未覆盖的漏项
- 第 5 节：修订后的阶段与门禁
- 第 6 节：开放问题（需双方对齐，共 7 条）
- 第 7 节：明确不改动的部分（避免对方误以为全盘推翻）

标注约定：**【修正】**必须改，不改会失败；**【补】**v4 未覆盖；**【确认】**需对方回答或双方实验；**【保留】**v4 原样是对的。

---

## 1. 只读核对到的事实

以下每条都可用给出的命令复现。这是修订的事实依据。

### 1.1 执行身份（最关键的缺失前提）

```
$ id
uid=990(trim.openclaw) gid=989(trim.openclaw) groups=989,988(OfficialAppUsers),994(docker)

$ ls -la /vol2
ls: cannot open directory '/vol2': Permission denied

$ getent passwd ai
（空，用户不存在）
$ getent passwd 980
docker-tt-music:x:980:docker-tt-music
```

结论：

- 三套系统全部运行在 **uid 990 trim.openclaw** 之下，**不在 sudo 组**。
- v4 要求的 `useradd` / `chown -R` / `systemctl restart` / 写 `/etc/systemd` / 写 `/etc/nginx` / `crontab -u` 用这个身份**全部做不了**。
- v4 里 `useradd --system -u 980` 会**直接失败**：980 已被 `docker-tt-music` 占用。
- `/vol2` 的 mode 是 `d---------`（root 拥有、0 权限），但实测**能进入** `/vol2/@appdata` —— 说明 fnOS 走的是 ACL（挂载参数含 `trimacl`），**不是传统 mode**。这意味着"新账号能否穿越 /vol2"**必须实测，不能靠 chmod 推断**。
- 990 在 `docker` 组，所以 docker 命令可用（docker inspect 可做）。

### 1.2 三套系统没有任何一个是被 systemd 正式管理的服务

```
$ cat /proc/311265/cgroup     # app.py（8765 知识中枢主站）
0::/system.slice/dsh-web.service

$ cat /proc/10045/cgroup      # api_server.py（8766）
0::/system.slice/cron.service
$ cat /proc/17098/cgroup      # kb_gateway.py（飞牛入口桥）
0::/system.slice/cron.service
$ cat /proc/9515/cgroup       # wbbus.cjs（WorkBuddy 桥，28950）
0::/system.slice/cron.service

$ systemctl show dsh-web.service -p KillMode -p MainPID -p Type
Type=simple  MainPID=148151  KillMode=mixed
$ systemctl status dsh-web.service | grep -E 'Tasks|Memory'
Tasks: 63   Memory: 11.6G
```

四个常驻进程，三个不同的"父"：

| 进程 | 端口 | 实际 cgroup | 由谁拉起 |
|---|---|---|---|
| `app.py` | 8765 | **dsh-web.service** | 某次 agent 会话的 bash（继承 cgroup） |
| `api_server.py` | 8766 | cron.service | `health_guard.sh` 每 2 分钟 / `start.sh` |
| `kb_gateway.py` | (socket) | cron.service | 同上 |
| `wbbus.cjs` | 28950 | cron.service | cron 每 3 分钟探活 + dispatch |
| `dsh web` | 18790 | dsh-web.service | 正式 unit，`run-web.sh` |
| `entry.js` | 18791 | dsh-web-entry.service | 正式 unit |

**后果一（最严重）**：`KillMode=mixed` + 8765 在 `dsh-web.service` 的 cgroup 里 →
**今天任何一次 `systemctl restart dsh-web` 都会连带杀掉知识中枢主站。**
这不是迁移引入的问题，是现在就存在的隐式耦合。

**后果二**：v4 的"P1/P2/P3 分段停机、互不影响"不成立。停 DSH 会带走 KB 主站。

**后果三**：三套系统目前靠 `health_guard.sh`（cron `*/2`）和 `run_app.sh` 自愈维持，不是靠服务托管。
`health_guard.sh` 里还带 RSS>7800MB 主动重启、连续 2 次失败才重启、`data/.maintenance` 维护窗口等逻辑
—— 这些"生活智慧"是围绕"孤儿进程"设计的，服务化之后要重新评估是否还需要。

### 1.3 目录与空间

```
$ du -sh $OC/rag-stack         31G
$ du -sh $OC/rag-stack/sources 17G
$ du -sh $OC/kb-backups        22G   （硬链接快照）
$ du -sh /vol2/@apphome/trim.openclaw  2.2G
$ df -h /vol2 → 795G 总 / 131G 用 / 662G 可用（17%）
$ df -h /vol1 → 44T 总 / 20T 用 / 25T 可用（45%）
$ findmnt -T /vol2 → btrfs, rw,relatime,ssd,discard=async,trimacl,space_cache=v2,subvolid=5
```

**【修正】**v4 写 ext4，实际是 **btrfs**。同子卷 `mv` 是 rename（瞬时、不占额外空间），这点有利；
但硬链接快照在 btrfs 上的行为、以及 `trimacl` 的 ACL 语义要按 btrfs 处理，不要照 ext4 的经验。

`$OC` 顶层实际有 **15 项**，v4 只列了 5 项：

```
app.pid  backups  cache  dsh  dsh-0.2.2-20261206-100619  .dsh-wiki-rag
fix-entry.sql  home  info.log  kb-app  kb-backups  kb-census
kb-drop  kb-rehearsal2  legacy-migration.json  logs  nginx
rag-stack
```

其中 `kb-app`、`.dsh-wiki-rag`、`nginx`、`dsh-0.2.2-*` 都需要单独判定（见 4.2）。

### 1.4 cron 实际 23 条，不是 12 条

```
$ crontab -l | grep -vcE '^\s*#|^\s*$'
23
```

其中 **6 条指向 `/vol2/@apphome/trim.openclaw/`**（这是 OpenClaw 的 apphome，卸载应用时会一起消失）：

```
*/5 * * * * …/@apphome/trim.openclaw/data/home/.openclaw/skill-vetter/gateway-watchdog.sh check
*/5 * * * * …/@apphome/trim.openclaw/data/workspace/wechat-watchdog.sh
0 3 * * *   …/@apphome/trim.openclaw/data/home/.openclaw/skill-vetter/memory-maintenance.sh
0 2 * * *   bash …/@apphome/trim.openclaw/data/workspace/opencode-backup.sh
@reboot     cd /tmp && nohup python3 searxng-proxy.py
（另有一条 gateway-watchdog 重复注册）
```

**【补】**这 3 个看护脚本（gateway / wechat / memory）是 DSH 微信通道和网关的生命线。
v4 的 P5 直接卸载 OpenClaw，**卸载即删掉这些脚本，微信断了没人拉起**。
必须在 P5 之前把它们迁到新位置并改写 cron（见 4.3）。

另外两条与知识中枢强相关，容易被漏：

```
*/2 * * * *  $OC/rag-stack/health_guard.sh          # 2 分钟自愈
@reboot sleep 25 && $OC/rag-stack/start.sh          # 自启
*/15 * * * * $OC/rag-stack/kb_ingest_daemon.sh      # 入库守护
*/3 * * * *  cd …/rag-stack && dsh_conv_sync.py     # 会话同步
0 6 * * *    …/rag-stack/restart_app.sh daily       # 每日重启
30 8 * * *   cd …/rag-stack && wiki_engine.py optimize
```

### 1.5 没有 /etc/nginx 站点；nginx 有两层

```
$ ls /etc/nginx/sites-enabled   （空）
$ ps -ef | grep nginx → /usr/trim/nginx/sbin/nginx（fnOS 自带，8 workers）
$ ls $OC/nginx → kb.conf（744B, 600）
$ ps -ef | grep 1panel → /vol2/@appcenter/1Panel/bin/1panel
```

**【修正】**v4 第 5.4 节 S1 假设有 `/etc/nginx` 站点。实际入口在
**`$OC/nginx/kb.conf` + fnOS 自带 `/usr/trim/nginx`**，且这台机器装了 **1Panel**
（`/vol2/@appdata/1Panel` 需 root 才能读，反向代理可能在其中配置）。

### 1.6 容器清单里有大量无关容器

```
crawl4ai       unclecode/crawl4ai:latest        Up 5h (healthy)   ← KB 在用
searxng        searxng/searxng:latest          Up 5h             ← 待定
sshwifty       niruix/sshwifty:latest          Created
aria-test-3    aria-server:backup-pre-20260711 Up (unhealthy)
owntone        owntone/owntone:latest          Up (unhealthy)
jellyfin       …                               Exited 4 months
daphile_vm     ubuntu:22.04                    Created
lms            lyrionmusicserver:latest        Up 5h
quizzical_khayyam  alpine:latest               Up 5h
chromium       trim-chromium:latest            Up 5h
```

**【修正】**v4 的 S5「其它 openclaw 相关容器，P0 出清单→确认→删」太粗。
明显无关的至少 8 个（jellyfin / lms / owntone / aria / chromium / daphile_vm / sshwifty / quizzical_khayyam）。
**删除清单必须逐个列出镜像名+容器名+用途，由用户逐条勾选，禁止按名字猜。**

### 1.7 WorkBuddy 是两层，v4 当成了一层

```
$ ps -ef | grep workbuddy
workbuddy ... /vol2/@appcenter/workbuddy/adapter/server.mjs
workbuddy ... /vol2/@appcenter/workbuddy/adapter/daemon-entry.cjs
workbuddy ... runtime/sandbox/5.11.8/sandbox-center --app_home /vol2/@appdata/workbuddy/.workbuddy
workbuddy ... betterleaks serve --config /vol2/@appdata/workbuddy/.workbuddy/security/…
workbuddy ... editor_sdk --port 39099 --log_dir /vol2/@appdata/workbuddy/.workbuddy/logs

trim.openclaw ... node wbbus.cjs    ← 桥，属于我们，跑在 990 下
```

**【修正】**必须区分：

- **客户端** = `@appdata/workbuddy` + `@appcenter/workbuddy` 的 fnOS 已装应用，**独立 uid=workbuddy，自带 sandbox / betterleaks / editor_sdk，绝对不能动**（v4 的 W 系列若连它一起 mv 会弄坏 WorkBuddy）。
- **桥** = `$OC/wb-upgrade`（wbbus.cjs + dispatch.sh + mcp-wb-bus.cjs），跑在 990 下，**这个才要搬**。
- 两者的契约是 28950 端口 + `/health`，搬迁只影响桥，不影响客户端，前提是**端口不变**。

### 1.8 入库队列是活的

```
$ curl -s 127.0.0.1:8765/health
{"chunks":147224,"docs":8890,"edges":36030,"nodes":13219,"rss_mb":6039,"status":"ok",…}

$ curl -s 127.0.0.1:8765/api/stats
{"doc_status":{"completed":7880,"failed":8,"pending":65,"processing":1},…}

$ ps -ef | grep bulk_ingest
bulk_ingest.py --shards 2 --shard 1 --cpus 2,3,4 --threads 3 …
bulk_ingest.py --shards 2 --shard 2 --cpus 5,6,7 --threads 3 …

$ uptime → load average: 15.81, 16.42, 17.31
```

**【补】**迁移前必须处理：`pending 65` + `processing 1`，两个分片正在跑。
处理方式三选一（P0 定）：
(a) 停分片 → 等 processing 归零 → 搬；
(b) 停分片 → 把 processing 那条标记为待重试 → 搬；
(c) 等队列自然跑空（不可控，不推荐）。

**【修正】**v4 第 10 节的"数值基线"必须加队列计数（pending/processing/completed/failed），
否则搬完看不出"少了几条"。

### 1.9 没有内核沙箱，"受限"的真因是账号权限

```
$ cat /sys/module/apparmor/parameters/enabled → Y
$ cat /proc/self/attr/current → （空，无 profile 约束）
```

**【修正】**v4 的立论暗含"我们被沙箱限制"。实测：
**文件层面没有沙箱拦截，限制来自"uid 990 是个普通应用账号，没有 sudo，不是平台管理员"**。
搬到新目录**不会改变这一点**。要让工作权限真正变大，只有两条路：
给这个账号 sudo，或所有需要特权的动作由 root 执行。
这一条必须在方案里明确写出来，否则用户会以为搬完就自由了。

### 1.10 内存与负载

- `dsh-web.service` cgroup 现状：Tasks 63 / Memory 11.6G（**包含所有 agent 会话进程 + KB 主站 6.0G**）
- KB 主站 RSS 6039MB；`health_guard.sh` 有 RSS>7800MB 主动重启的硬保险
- 当前 load 15.8（两个 bulk_ingest 分片在跑）

**【修正】**v4 说"KB 常驻约 6G，整机 31G"基本对，但漏了一点：
**agent 会话进程全在 dsh-web.service 的 cgroup 里**，所以"重启 DSH"不只是重启一个网页服务，
而是杀掉所有在场 agent 的工作现场。这条要写进停机影响。

---

## 2. 三条结构性修正

### 2.1【修正】先定执行身份，再谈其它

v4 全文没有"谁来做、用什么身份"这一节，而它的命令清单**大部分需要 root**：

| v4 操作 | 需要的权限 | 990 能否做 |
|---|---|---|
| `useradd` / `usermod` | root | ✗ |
| `chown -R` 31G | root | ✗ |
| `mkdir /vol2/@appdata/kb` | root（@appdata 是 root:root 755） | ✗ |
| 写 `/etc/systemd/system/*.service` | root | ✗ |
| `systemctl restart` | root（或 polkit） | ✗ |
| `crontab -u <其他用户>` | root | ✗ |
| 写 `/etc/nginx`、读 1Panel 配置 | root | ✗ |
| `mv` 31G 到 /vol2/新目录 | 需要对源目录父目录写权限 | ✗（父目录 root:root） |
| `docker inspect` | docker 组 | ✓ |
| 读自己 crontab、读 unit 明文、读 /proc | 普通 | ✓ |

**建议（给用户拍板）**：

- **方案 A（推荐）**：迁移由 root 执行一次；**不给 990 sudo**；长期三套服务以 `User=trim.openclaw` 运行。
  最小权限、日常可控、迁移完即恢复原状。
- 方案 B：给 990 `sudo`（或加入一个受限 sudoers 条目）。方便 agent 自助运维，但等于把 agent 提到 root，
  与"个人 NAS、但别把机器交出去"的取向有冲突。
- 方案 C：新建专用管理员账号。**不推荐**：见 2.3（穿越 /vol2 与 chown 31G 的代价换不到实际收益）。

### 2.2【修正】"三个独立系统"的真正含义是三个 service，不是三个目录

现状（1.2）是三套系统全部靠 cron 和自愈脚本维持的孤儿进程，其中 KB 主站还挂在 DSH 的 cgroup 下。
**只搬目录不建服务，搬完还是这个结构**，用户"不独立、不好用"的感受不会有任何改善。

反过来说：**这一步本身就能立刻产生用户可感知的改善，而且不需要搬任何文件、不需要停机。**

建议新增 **P-1 阶段（拆服务）**，在 P0 之后、P1 之前：

1. 新建 `kb.service`（`Type=simple`, `User=trim.openclaw`, `WorkingDirectory=…/rag-stack`,
   `ExecStart=…/start.sh`，`Restart=always`），接管 8765 + 8766 + gateway。
2. 新建 `wb.service`（`ExecStart=…/wbbus.cjs`, `Restart=always`），接管 28950。
3. `dsh-web.service` 只保留 18790；`dsh-web-entry.service` 保留 18791。
4. 从 crontab 移除"起进程"的条（`*/2 health_guard`、`@reboot start.sh`、`*/3` WB 探活），
   **只保留"探活告警"职责**，避免 cron 与 systemd 抢着拉起（这是双拉起冲突的经典来源）。
5. 验证：`systemctl restart dsh-web` 后 `curl 8765/health` 仍 ok；`systemctl restart kb` 后 DSH 页面仍 ok。

**收益（可立即验证，与搬迁解耦）**：

- 重启 DSH 不再杀知识中枢（现在会）。
- 三套可独立重启、独立停机，v4 的"三段停机"才成立。
- agent 会话进程不再和 KB 主站挤在同一个 cgroup（现在 Tasks 63 / 11.6G 混在一起）。

**风险**：拆服务要动 cron 和 systemd，是唯一可能"改坏现状"的步骤，但它可独立回滚（恢复 crontab 快照 + `systemctl disable` 新 unit）。

### 2.3【修正】目标根不要放在 @appdata，且不建议新建用户

v4 目标 `/vol2/@appdata/{dsh,kb,wb}` 有三个问题：

1. **`@appdata` 是 fnOS 平台保留区**（内容是 `trim.knowledgehub`、`workbuddy`、`1Panel`、`nodejs_v22/v24`、`Jellyfin` 这类按 appid 命名的应用目录）。放三个裸名 `dsh`/`kb`/`wb` 进去：仍是平台目录；建目录要 root；将来 appid 撞名有风险；并没有真正脱离想脱离的子树。
2. **`/vol2` 本身 mode 是 0，`@appdata` 是 root:root 755** —— 新账号能否穿越必须实测；`mkdir` 必须 root。
3. **换新用户（ai）的隐含代价**：`useradd`（uid 冲突）+ `chown -R 31G`（btrfs 遍历）+
   可能要动 `/vol2` 或 `@appdata` 的 ACL（**那是 fnOS 平台根，动它有被系统升级重置或影响其他应用的风险**）。
   换来的收益只是"目录名好看"，**权限一点没变**（见 1.9）。

**建议**：

- 目标根改为 **`/vol2/ai-hub/{dsh,kb,wb}`**（root 建一次 + `chown -R trim.openclaw:`）。
  同子卷 → `mv` 是 rename，瞬时且不额外占空间；备份/快照仍在同一卷。
  备选 `/vol1/ai-hub`（25T 可用），但跨子卷 `mv` 变成真拷贝（31G+22G），耗时与风险都上升，**不推荐**。
- 保留旧账号 `trim.openclaw`，只把它的角色从"应用账号"升格为"独立服务账号"（`User=` 写它即可）。
- 若用户坚持要改名，作为**独立的后续动作**（`usermod -l` + 全量 `chown`），不与本次搬迁绑在一起。

### 2.4【补】软链垫片：把 G2 从"门禁"降为"收尾目标"

v4 把"旧路径引用清零（G2）"放在 P1 结束，意味着**要在 10–15 分钟停机窗口内把 30+ 处引用全部改对**，
一处漏就触发它自己列的"cron 静默空转"或"venv shebang 失效"。这是这份方案最大的执行风险。

**建议**：搬完目录后，在旧叶子路径留软链，让旧引用继续生效：

```bash
mv $OC/rag-stack   /vol2/ai-hub/kb/rag-stack
ln -s /vol2/ai-hub/kb/rag-stack  $OC/rag-stack

mv $OC/dsh     /vol2/ai-hub/dsh/app   && ln -s /vol2/ai-hub/dsh/app   $OC/dsh
mv $OC/home    /vol2/ai-hub/dsh/home  && ln -s /vol2/ai-hub/dsh/home  $OC/home
mv $OC/node24  /vol2/ai-hub/dsh/node24 && ln -s /vol2/ai-hub/dsh/node24 $OC/node24
mv $OC/wb-upgrade /vol2/ai-hub/wb/app && ln -s /vol2/ai-hub/wb/app   $OC/wb-upgrade
```

效果：

- `venv/bin/*` 的 shebang、`activate` 里的 `VIRTUAL_ENV`、DB 里的绝对路径、cron、unit、
  `run-web.sh` 里的 `CFG=` —— **全部继续可用**，P1 只需验证"服务在新路径真实运行"，不必赢一场改写竞赛。
- G2 的定义改成：**除这 5 条垫片软链外，其余旧路径引用 0 命中**。清零动作可以分散到 P4 观察期完成。
- P5 卸载 OpenClaw 的前置条件变成"引用清零 + 删除垫片"，此时才真正断开。

**必须实测的两点（P0 做）**：

1. 通过软链调用 `venv/bin/python` 时 `sys.prefix` / `sys.executable` 的行为。
   预期：`sys.prefix` 会显示软链路径，文件解析到新位置，功能正常；但 pip 安装位置、
   `.pth` 文件、`sys.path` 打印值都会显示旧路径。**若出现 site-packages 错乱，改用 `realpath` 包装脚本。**
2. systemd 的 `WorkingDirectory` / `ExecStart` 指向软链路径时的行为（预期正常，`ExecStart` 会解析到真实路径）。

**不把垫片当替代**：能一条 `sed` 批量改的（unit、cron、`run-web.sh`、`start.sh`、`config.py`）
仍然照 v4 的 K/D/W 系列改掉；垫片是安全网，不是最终态。

---

## 3. 逐节修订条款（对应 v4 章节）

### 3.1 §1 平台边界【保留】

"是两套命令、禁止在 Mac 上验装"——**全对，保留**。补充一条：
NAS 是 **btrfs + trimacl**，Mac 是 APFS，ACL 与硬链接语义也不同，这条差异 v4 没列。

### 3.2 §2 风险模型【保留 + 补一条】

五种形态（立即报错 / 起得来缺功能 / cron 静默空转 / 不报错读错数据）判断准确，**保留**。

【补】第六种：**双拉起冲突**。
现在 `@reboot start.sh`、`*/2 health_guard.sh`、`*/3` WB 探活 各自都会拉起进程，
若同时引入 systemd 服务，会出现"cron 和 systemd 抢着起同一个进程"，
表现为端口反复 bind 失败 / 进程反复被杀。P-1 拆服务时必须同步削减 cron 的"起进程"职责。

### 3.3 §3 目标形态【修正】

```
/vol2/ai-hub/
├── dsh/    app/ node24/ home/ etc/dsh-web.env(600) backup/
├── kb/     rag-stack/ kb-backups/
├── wb/     app/ logs/ etc/wbbus.env(600)
└── (旧路径 $OC 保留 5 条垫片软链，P5 时删除)
```

- 用户：**沿用 trim.openclaw(990)**，不新建 ai（见 2.3）
- 入口端口不变：8765/8766/18790/18791/28950 —— **保留，这是对的**（客户端和用户书签都不用改）
- 依赖关系图**保留**，但要按 1.2 修正为"现状是 cron 托管"，并注明拆服务后的目标关系

### 3.4 §4 执行流程【修正】

新增 P-1（拆服务，见 2.2）。原 P0–P6 保留，但：

- P0 从 45 分钟延长到 **90 分钟**（新增 8 项勘察，见 4.1）
- P1 的验收标准改为"新路径真实运行 + 垫片可用"（不再要求 P1 内清零）
- 时间盒与自动回滚线**保留**，P1 可从 25 分钟放宽到 **40 分钟**（因为不再有时间压力去抢改引用）

### 3.5 §5 迁移矩阵【修正 + 补】

**K 系列**：

- K1 目标改 `/vol2/ai-hub/kb/rag-stack`，`mv` 后加垫片软链
- K2/K3（venv shebang/activate）：**降级为 P4 收尾项**（有垫片兜底）；仍建议批量 `sed`，但不阻塞上线
- K4 `config.py` 常量：**保留**，这条是关键（它是路径的单一真相源）
- K5 六个脚本内路径：**保留**
- K7 kb-backups：`mv` 同卷 rename，**但 btrfs 上要用 `mv` 而不是 `cp -a`**，否则 22G 硬链接快照会被打散
- K8 `kb.sock` 软链：**保留**，并确认目标路径在 `/var/apps/trim.knowledgehub/`（需 root 写）
- K9 cron 迁移：**条数改为 23，按 1.4 分类处理**（KB 相关 6 条、@apphome 看护 6 条、WB 桥 2 条、其余判归属）
- K10 DB 旧路径：**保留**，并补充"先 `cp` 备份 db 再 UPDATE + `PRAGMA integrity_check`"
- K12 crawl4ai 挂载：**保留**
- K13 micro_app 定义：**保留**，实际路径在 `/var/apps/trim.knowledgehub`（需 root 读）

**D 系列**：

- D1–D3 **保留**，加垫片
- D4 Key 抽到 `dsh-web.env`：**保留**，但要确认 `run-web.sh` 里 `python3 -c` 读 JSON 那段改成读 `EnvironmentFile` 后，**Key 缺失时不要静默启动**（现在 `[ -n "$KEY" ]` 判空后照常启动，会表现为"能开网页但答不了话"）
- D7 两个 unit：**保留**，注意 `dsh-web-entry.service` 有 `After=dsh-web.service`，改路径要同步
- D11 最近工作区：**保留**
- D12 会话历史：**保留 v4 的"不重写"判断**，垫片能兜住旧会话

**W 系列**：

- **必须先按 1.7 划清"桥 / 客户端"边界**，W 系列只动 `$OC/wb-upgrade`
- W2 `node_modules/.bin` shebang：**保留**，但先 `grep -rIl` 出真实文件数（v4 假设的是全量）
- W5 客户端配置：**客户端地址是 IP:28950 就不动**；这一条要 P0 确认（见 4.1 第 7 项）
- W6 内部 DB：**保留 v4 的"P0 摸清再填"**（不要现在编表名）

**S 系列**：

- S1 改为：`$OC/nginx/kb.conf` + fnOS `/usr/trim/nginx` + **1Panel**（见 1.5）
- S3 searxng：**不能直接删**。先 `grep -rn '8080\|searxng' rag-stack` 判定是否被 KB 引用（v4 的 U6 已列，正确）
- S5 容器：**改为逐条清单 + 用户勾选**（见 1.6），禁止"其它 openclaw 相关"这种模糊口径
- S6 删用户：**保留"可选"**，但注意 990 若被删，三套服务全停 —— 建议**永不删用户**，只停用

### 3.6 §6 旧路径清零【修正】

判定改为：**5 条垫片软链之外，六类扫描全 0**。
增加一类扫描：`systemctl cat` 所有相关 unit + `crontab -l` 的 grep（v4 只有文件系统扫描）。

### 3.7 §8 权限与运行环境【修正】

- "ai 能穿越 /vol2" → **改为 trim.openclaw 能否穿越 + 是否保持现状**（不新建用户就不要这项）
- 增加：**root 能得到吗？通过什么通道（SSH / fnOS 面板 / 本地终端）？** 这是执行前提
- 增加：**sudo 是否存在、`/etc/sudoers.d` 是否可写**（若选方案 B）
- 增加：btrfs 的 `trimacl` ACL 现状（`getfacl /vol2/@appdata`）
- 保留：docker 组、`/var/apps` socket 权限、内存余量、soffice 缺失

### 3.8 §11 从零重建验证【保留】

在 NAS 上用临时目录 + 1xxxx 端口验证，**保留，这条对**。
补充：临时目录放 `/vol2/ai-hub/rebuild-test/`（不要放 `@appdata`）。

### 3.9 §12 回滚【保留 + 加一条】

- `rollback.sh` 的反向 `mv`：**有垫片后回滚更简单**——删软链 + 反向 `mv` 即可，不需要恢复 DB 改动（因为 K10 的 DB 改写可以延后到 P4 才做）
- **关键改进**：把"DB 路径改写（K10）"和"venv shebang 改写（K2/K3）"**移出 P1 停机窗口**，
  放到 P4 观察期做（有垫片兜底）。这样 P1 的回滚面从"改过 DB + 改过 89 个文件"缩到"只做了 mv 和软链"，
  **回滚成功率从"看运气"变成"确定"**。

---

## 4. v4 未覆盖的漏项

### 4.1【补】P0 必须新增的勘察项

1. **入库队列 drain 方案**（1.8）：停分片顺序、processing=1 的处置、`kb_ingest_daemon.sh` 是否会重新拉起。
2. **`$OC` 15 项逐项判定**（1.3）：`kb-app`、`.dsh-wiki-rag`、`kb-census`、`kb-drop`、`kb-rehearsal2`、`dsh-0.2.2-*`、`nginx`、`backups`、`cache`、`app.pid`、`info.log`、`fix-entry.sql`、`legacy-migration.json` —— 哪些是活依赖、哪些是历史残留、哪些可直接归档。
3. **@apphome 6 条 cron 的归属与迁移**（1.4）：脚本内容、依赖什么、迁到哪。
4. **`$OC/nginx/kb.conf` 与 `/usr/trim/nginx` 的关系**（1.5）：是 include 还是独立 server 块、端口映射、`/app/trim.knowledgehub` 入口链路。
5. **1Panel 里是否有反代/证书/域名配置**（需 root）。
6. **docker 容器逐条归属**（1.6），列镜像+容器+用途+是否 KB 依赖，交用户勾选。
7. **WorkBuddy 客户端连接地址是 IP:28950 还是写死路径**（决定 W5 是否要动客户端）。
8. **`kb_gateway.py` 的 socket 路径与 `/var/apps/trim.knowledgehub` 的权限**（需 root 读）。
9. **root 获取通道**（SSH 端口/账号/密钥，或 fnOS 面板）。这是执行前提。
10. **`venv` 通过软链调用时的 `sys.prefix` 行为实测**（2.4 第 1 点）。
11. **btrfs 快照/子卷现状**：`btrfs subvolume list /vol2`、是否有 `@appdata` 专属子卷、`kb-backups` 的硬链接计数。

### 4.2【补】v4 迁移矩阵未覆盖的目录

| 路径 | 判定 | 建议 |
|---|---|---|
| `$OC/kb-app` | 知识中枢的应用入口相关（疑似） | P0 判定；若活，随 KB 搬 |
| `$OC/.dsh-wiki-rag` | 疑似 DSH 的 wiki 索引/配置 | P0 判定；若活，随 DSH 搬 |
| `$OC/nginx/kb.conf` | **活依赖**（入口） | 随 KB 搬，或改为 `/vol2/ai-hub/kb/nginx/` 并更新 include |
| `$OC/dsh-0.2.2-20261206-100619` | 旧版本目录（100MB 级） | 归档后删 |
| `$OC/kb-census` / `kb-drop` / `kb-rehearsal2` | 历史勘察产物 | 归档后删（先确认没有被代码引用） |
| `$OC/backups`（700） | 备份 | 并入 `kb-backups` 或独立保留 |
| `$OC/cache`（700） | 缓存 | 可不搬，重建 |
| `$OC/app.pid` / `info.log` / `fix-entry.sql` / `legacy-migration.json` | 运行残留 | 归档后删 |
| `$OC/logs`（700） | 日志 | 随各自系统搬 |

### 4.3【补】微信 / 网关看护脚本的迁移（v4 完全没提，但会导致微信长期断线）

`@apphome/trim.openclaw/data/` 下有：
`home/.openclaw/skill-vetter/gateway-watchdog.sh`、`memory-maintenance.sh`、
`workspace/wechat-watchdog.sh`、`opencode-backup.sh`。

这三个 watchdog 是"发现通道挂了就拉起来"的兜底。卸载 OpenClaw 时 `@apphome` 会被清，
**cron 里 6 条立刻变成"文件不存在 + 静默失败"**，微信通道挂掉后无人拉起，用户只会觉得"微信不回话了"。

处理：P2（搬 DSH）时顺手把这几个脚本迁到 `/vol2/ai-hub/dsh/bin/`，改 cron 指向新路径，
**并在 P5 卸载前单独验证一次**（手动 kill 微信进程，看 5 分钟内是否自动恢复）。

### 4.4【补】agent 会话本身是迁移对象

我（以及所有并行会话）的 `cwd` 在 `$OC/rag-stack`，进程在 `dsh-web.service` 的 cgroup 里，
会话文件在 `$OC/home/.dsh/sessions/`。

- P1/P2 执行时**必须没有 agent 会话在跑**，否则：`lsof` 占住文件、`mv` 撞上打开的文件、我的 cwd 失效。
- 执行必须由 **SSH 独立会话**完成，不能由 DSH 内的 agent 自己执行。
- 搬完后 DSH 内已有会话的 cwd 会失效，需要重开会话（会话历史保留，只是工作目录指向旧路径）。

这条 v4 没有，但它是"执行时不翻车"的必要条件。

---

## 5. 修订后的阶段与门禁

| 阶段 | 内容 | 停机 | 时长 | 门禁 |
|---|---|---|---|---|
| **P-1** | 定执行身份 + 拆 service（kb/wb 独立，削减 cron 起进程职责） | 0（可 30s） | 60–90 min | 重启 dsh-web 后 8765 仍 ok；重启 kb 后 DSH 仍 ok |
| **P0** | 只读勘察（11 项新增）+ 双归档 + 基线（含队列计数） | 0 | 90 min | 归档校验一致；执行单齐备；现状全绿 |
| **P1** | 搬 KB（mv + 垫片 + 服务指新路径） | 10–15 min | 40 min | 8765/8766 新路径 ok；入口 302；垫片可用 |
| **P2** | 搬 DSH（app/node24/home + 微信看护脚本） | 3–5 min | 40 min | 18790/18791 ok；微信收发；无纸化读写；旧会话不崩 |
| **P3** | 搬 WB 桥（不动客户端） | 1–2 min | 30 min | 28950 ok；客户端端到端实跑 |
| **P4** | 观察 + 改写收尾（DB 路径、venv shebang、cron 全量改）+ pathcheck | 0 | 3–7 天 | 六类扫描（除垫片）0 命中；每条 cron 真跑过；一次重启验自启 |
| **P5** | 拆垫片 + 卸载 OpenClaw + 清容器 | 0 | 40 min | 删垫片后全绿；回归三端口 |
| **P6** | 旧树归档 2–4 周后删 | 0 | 5 min | df 回收 |

关键改动：

1. **P-1 提前**：让"三系统独立"成为可验证的事实，而不是搬完才有的希望。
2. **P1 只做 mv + 垫片**：把 89 个 shebang、DB 改写、23 条 cron 全量改**推到 P4**。
   P1 的回滚面从"改过一堆文件"缩到"只 mv 过"。
3. **P4 变成实质阶段**（原 v4 是"观察"）：收尾改写在此完成，有 3–7 天窗口，出错不影响线上。
4. **P5 前置条件加一条**：垫片删除 + 微信看护脚本已迁走且验证过。

门禁（修订）：

- **G1 搬完**：三套进程 `cwd`/`exe` 全在新路径（`/vol2/ai-hub/`）
- **G2 清零**：**5 条垫片之外**，六类扫描 0 命中（P4 结束时才要求）
- **G3 跑稳**：**72 小时**（v4 的 7 天偏长；条件是 pathcheck 已装 + 每条 cron 真跑过一次 + 一次重启验自启）
- **G4 可重建**：双归档校验 + NAS 临时目录重建跑通（保留 v4，这项对）
- **G5 新增·独立性**：`systemctl restart dsh-web` 后 8765/8766/28950 均不受影响（验证 P-1 的成果）

---

## 6. 开放问题（需双方对齐，共 7 条）

1. **执行身份**：root 一次性执行（推荐）还是给 990 sudo？
   → 这决定 2.1 的方案 A/B，也决定 P0 里哪些勘察由谁做。
2. **目标根**：`/vol2/ai-hub`（推荐）还是坚持 `/vol2/@appdata/{dsh,kb,wb}`？
3. **是否先做 P-1 拆服务**（推荐）还是只搬目录？
   → 若不做，用户"不独立"的体感不会改变，且 P2 重启 DSH 仍会杀 KB。
4. **垫片软链用不用**（推荐用）？若不用，v4 原方案的风险（cron 静默空转、shebang 失效）需由对方给出同等强度的对策。
5. **用户模型**：沿用 990（推荐，省 useradd/uid 冲突/chown 31G/穿越 ACL 四件事）还是新建 ai？
6. **观察期**：72 小时（推荐）还是 7 天？
7. **DB 路径改写（K10）与 venv shebang（K2/K3）能否推迟到 P4**（推荐推迟）？
   → 这是"P1 回滚是否确定成功"的关键。

另需用户本人拍板（不属于技术分歧）：

- **停机窗口**：现在 load 15.8、两个入库分片在跑，建议 23:00 后，且 P1/P2/P3 可拆三晚。
- **微信重扫的接受度**：若 `auth` 搬过去需要重扫二维码，用户必须在场（不能排在凌晨无人时）。
- **容器删除清单**：必须逐条勾选（见 1.6）。

---

## 7. 明确不改动、予以保留的部分

避免误解，以下 v4 内容**我认为是对的，不要改**：

1. **两段式执行**（先审方案 → 再交《实弹执行单》→ 批了才动手）。
2. **禁止在 Mac 上验证"从零可装"**，理由与结论都对。
3. **每阶段时间盒 + 自动回滚线**，以及"超时即反向 mv，不硬扛"。
4. **每阶段 3 行报告 + 用户回"继续"才进下一段**。
5. **旧路径总账（附录 A）逐条打勾**的形式。
6. **归档清单与恢复顺序（附录 C）**，以及"小文件归档、大文件可重建"的划分。
7. **门禁 G4（可重建）** 与"在 NAS 临时目录 + 1xxxx 端口验证"的做法。
8. **端口全部不变**（8765/8766/18790/18791/28950），这条对用户体验很重要。
9. **P5 卸载时不勾"删除数据"**、旧树改名留 2–4 周。
10. **数值基线（§10）逐项对齐**的思路，只需补队列计数（1.8）。

---

## 8. 一句话总结

v4 是"把东西搬走"的方案，缺的是"先让三套系统真的成为三个系统"和"谁有权限动手"。
建议：**先拆服务（P-1，零停机、可立即验证收益）→ 再由 root 搬目录 + 留软链垫片 → 收尾改写放到有缓冲期的 P4 → 最后卸载**。
这样每一步的回滚都是确定的，而不是靠时间盒赌。

---

### 附：本评审用到的只读命令（供对方复现）

```bash
id; getent passwd ai; getent passwd 980
ls -la /vol2; stat -c '%U:%G %a %n' /vol2 /vol2/@appdata /vol2/@appdata/trim.openclaw
findmnt -T /vol2 -o TARGET,SOURCE,FSTYPE,OPTIONS
df -h /vol2 /vol1; du -sh $OC/rag-stack $OC/rag-stack/sources $OC/kb-backups
systemctl cat dsh-web.service dsh-web-entry.service
systemctl show dsh-web.service -p KillMode -p MainPID -p Type
systemctl status dsh-web.service --no-pager | grep -E 'Tasks|Memory|CGroup'
for p in $(pgrep -f 'app.py|api_server|kb_gateway|wbbus'); do echo -n "$p: "; cat /proc/$p/cgroup; done
crontab -l | grep -vcE '^\s*#|^\s*$'; crontab -l
ls -la $OC; ls -la $OC/nginx; ls -la $OC/wb-upgrade/bridge
ps -eo user,pid,args --sort=-rss | grep -E 'dsh|rag|kb_|wbbus|workbuddy'
docker ps -a --format '{{.Names}}\t{{.Image}}\t{{.Status}}'
curl -s 127.0.0.1:8765/health; curl -s 127.0.0.1:8765/api/stats
cat /sys/module/apparmor/parameters/enabled; cat /proc/self/attr/current
uptime
```
