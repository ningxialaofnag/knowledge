# 知识中枢 2.0.42 发布与本机升级证据（S-634：僵尸 PID 挡住第二次编译）

日期：2026-12-26 22:19–22:28（Asia/Shanghai）

## 现象与根因

2.0.41 真实编译成功 1 篇（22:16:51「完成 成功1 失败0 节点43 边92」）后，再
`POST /api/run_task {"task":"compile_docs","limit":1}` →
`{"error":"任务 compile_docs 正在运行 (PID 17039)","ok":false}`；`/api/task_status` 也报
`alive:true`。实际 `ps -o pid,ppid,stat -p 17039` → `17039 15920 Z <defunct>`（父进程 15920
是 app.py）。要重启 App 才能再点。

根因：`api_run_task` 用 `subprocess.Popen` 起任务后从不 `wait()`，子进程退出成僵尸；`os.kill(pid, 0)`
对僵尸仍成功 → 判活为真 → 409。`/api/task_status`、`/api/settings/status` 也是同一裸 `kill(0)` 判活。

## 修法（2.0.42）

- `app.py::_pid_alive()`：先 `os.kill(pid, 0)` 确认存在；再 `os.waitpid(pid, os.WNOHANG)`
  回收本进程已退出的子进程并判 False；`ChildProcessError`（非本进程子进程）仍按存在处理。
- `api_run_task` 的 409 门、`api_task_status` 的 `alive`、`api_settings_status` 的
  `running_tasks` 全部改用 `_pid_alive`。
- 新增 `kb-next/tests/product/test_task_pid_alive_zombie.py` 3 条：
  真实子进程僵尸被回收（并确认回收后 `os.kill(pid,0)` 不再找得到）/ 运行中子进程与自身为真 /
  `api_run_task` 不再用裸 `os.kill`。

## 测试与门禁

- 先红：旧 `app.py` 下 2 failed（僵尸仍判活、`api_run_task` 未用 `_pid_alive`）→ 修后 3 passed；
  ruff clean；`py_compile app.py` OK。
- 全量 `kb-next/scripts/check.sh`：**1494 passed + 180 passed**（65s，0.78GB，CPU 99%，rc=0）；
  integrity OK；secret_scan 阻断 0；`git diff --check` rc=0。
- 修复前生产证据：`docs/evidence/compile-real-20261226/s634-zombie-409.txt`。

## 发布物

- 版本 `2.0.42`，发布提交 `038d934dcbd745349f6b6868374ba96e9e7c27e5`，tag `v2.0.42`。
- 壳 SHA-256 `f616d198a37d225b3937d1649ff62cabbca6410c6f1241e4b396ccd8c91b0c03`（410,192 B）。
- FPK：`87,347,886 B`，SHA-256 `4da2234e54b0839d1a3b7c1a7237a86119709a3274381255e860c96ca1ce7500`。
- DMG：`52,150,467 B`，SHA-256 `9e478580e509224ee3f8ed150725e6acaad1370d2ee1601924df1cdceb85bf49`；
  strict rc=0、dangling=0、Info.plist 2.0.42、payload app.py 含 `os.waitpid(n, os.WNOHANG)`。
- GitHub release 498494866 / Gitee 1520540；两站旧发行版 v2.0.41 已清。
- `release-upload.log`、`push-and-tag-replace.log`、`remote-verify.txt`。

## 本机升级与生产复核（S-634 闭环）

- 官方自升级操作 **`20261226-222411-faf198`**：2.0.41 → 2.0.42 done；`/api/about` = 2.0.42 / 038d934dc。
- 三处壳 SHA 一致 `f616d198…`（`launcher-hashes-after.txt`）；`/api/health` ok / 2.0.42。
- 22:25:10 第一次 `POST compile_docs limit=1` → `{"ok":true,"pid":30471}` →
  22:25:32「成功1 失败0 节点47 边118」。
- `/api/task_status`：`compile_docs.alive = False, pid = 30471`（回收成功）。
- 22:25:34 第二次 `POST compile_docs limit=1` → **`{"ok":true,"pid":30957}`（未被 409）** →
  22:26:00「成功1 失败0 节点66 边148」。
- 最终 `/api/stats`：compiled=6, nightly.compiled=7, nodes=66, edges=148,
  kpages=2, kpage_covered=2, doc_status={completed:237, failed:0, pending:2, processing:0}；
  `night_state.json` compiled=7 失败=0；剩余候选 222（docx 174 / pdf 40 / pptx 5 / xlsx 3）。
- 证据：`compile-run1-start.json`、`compile-run2-start.json`、`compile-two-runs.log`、
  `task-status-after-run1.json`、`docs/evidence/compile-real-20261226/README.md`。

## 清理

- 删 dist 旧包 2.0.39/2.0.40/2.0.41 六件，dist 只剩 2.0.42 两包 + 用户手册；
- `系统数据/update/backups/` 两次升级备份（22:15、22:24 各约 163M）已删，目录为空；
- `deploy/.build`、`mac/installer/.build`、`/private/tmp/kb-*`、`/tmp/kb-*` 已删。
- 见 `cleanup.txt`。

## 未做 / 边界

- 全页 quick UI 审计的 14 项 nebula 失败**未重跑**：本机 Playwright Chromium 缓存
  （`~/Library/Caches/ms-playwright`）已不存在，`./venv/bin/python tools/ui/audit.py --quick`
  在启动浏览器时失败（`Failed to launch chromium because executable doesn't exist at /usr/bin/chromium`，
  见 `ui-audit-quick-attempt.log`，hv 3s rc=1）。**未记为通过**；需先重装 Playwright Chromium 再复查。
- 剩 222 篇候选未再批量编译（未获“跑全量”指令，本轮只做小批真实验证）。
- 未动 NAS / Hnas、旧入口去留、Windows、WPS、外部渠道；A-14 截图仍未重做。
