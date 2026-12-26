# S-591（审计 A-04）：Mac 应用进程内按频率自动同步资料目录

日期：2026-12-26（Asia/Shanghai）

## 问题

- 旧站/新壳的资料目录都有“多久检查一次”（10 分钟～每天/只手动）选项，旧设置还宣传“之后按上面的频率自己扫”。
- 实际检查：NAS 有 `/etc/cron.d` 的 `*/10 * * * * dirsync.py --if-due`；
  本机 macOS 的 `crontab -l`、`~/Library/LaunchAgents`、`launchctl list` 都没有这条调度。
  Mac 上只有点击“立即同步”才会跑，频率设置不生效。
- 新规则不允许另开独立常驻服务/端口；目录同步调度应挂进已有应用进程。

## 改动

- `dirsync.py` 新增 `run_due_once(limit)`：只扫描“到点”的启用来源（`only_due=True`），与 CLI cron 共用同一把 `LOCKF` flock；持锁时若正在跑就返回 skipped；复制后调用既有 `_process_inbox`；不新建队列。
- `app.py` 新增 `_dirsync_auto_loop` 守护线程，仅在环境变量 `KB_DIRSYNC_IN_APP=1` 时随 `python app.py` 启动；退出随应用进程关闭。
  默认启动 45 秒后开始，之后每 300 秒检查一次（到点的来源才真正扫描）；
  可用 `KB_DIRSYNC_START_DELAY` / `KB_DIRSYNC_TICK_SECONDS` 测试加速，不改变生产默认。
- `mac/env.mac.sh` 默认 `export KB_DIRSYNC_IN_APP=1`；NAS 不设此变量，仍走原有 cron/CLI，不重复调度。
- `tests/test_workdir.py` 新增 `run_due_once` 回归：只扫到点来源、复制后交给既有入库流水线。

## 实测（隔离实例，独立端口 20865/20866/20870/20871，临时数据）

1. 以 `KB_DIRSYNC_IN_APP=1 KB_DIRSYNC_START_DELAY=2 KB_DIRSYNC_TICK_SECONDS=2` 启动。
2. `POST /api/dirsync/add` 添加 `/private/tmp/kb-autosync-test-20261226/home/docs`（未点“立即同步”）。
3. 等自动轮询：`state-after-auto.json` 显示 `last_scan=2026-12-26 10:35:06`、
   `last_result.copied=1`、`last_result.ingested=1`；文件已到
   `.../kb/sources/workdocs/自动测试目录/auto.txt`。
4. `app-scheduler.log`：`目录自动同步：1 个来源，复制 1，入库 1`。
5. 停止实例 `mac/kbctl stop`：gateway/agent/app/api 全部停掉，没有额外常驻进程。

旧站离线测试（含新增回归）**37/0** 通过，见 `old-tests-auto.txt`；`isolated-start.log` 是四进程并行启动日志。
