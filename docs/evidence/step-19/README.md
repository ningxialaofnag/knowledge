# 第 19 步证据：全量回归、备份恢复与 1.0.0-rc.1 候选

日期：2026-12-20；候选版本：**1.0.0-rc.1**（正式 1.0.0 待 G5 用户确认）；代码基线见同批次提交（候选标签 `v1.0.0-rc.1`）。

## 自动化回归

全部在临时数据根/只读测试知识根上运行，不碰生产 rag-stack、旧服务与旧 worker。

| 冒烟 | 结果 | 证据 |
|---|---|---|
| `smoke_step4_knowledge.py` | 通过（检索 3.62s，混合检索 5 条，无 8765/8766 自调用） | `smokes/smoke_step4.log` |
| `smoke_native_agent.py --no-plugin-runtime` | 26 项 CHECK 全 true；kb_search 真实检索；同进程/零 plugin RPC/零 MCP | `smokes/smoke_native_agent.log`、`native_agent_transcript.txt` |
| `smoke_native_core.py --no-plugin-runtime` | 通过（step-2 inherited） | `smokes/smoke_native_core.log`、`smokes/native_core/report.json` |
| `smoke_webchat.py` | 通过（webchat/会话/stream/transcript） | `smokes/smoke_webchat.log` |
| `smoke_writing.py --profile notice --expect pass` | 第二次运行 pass（第一次真实模型终审 JSON parse_error，fail-closed；已加固解析） | `smokes/smoke_writing_pass.log`、`writing_pass_transcript.txt` |
| `smoke_writing.py --profile notice --expect fail` | 通过，强制未通过不假通过 | `smokes/smoke_writing_fail.log`、`writing_fail_transcript.txt` |
| `smoke_writing_route.py` | 通过（渠道路由到默认写作 Workflow，终审未通过时如实未通过） | `smokes/smoke_writing_route.log`、`writing_route_transcript.txt` |
| `smoke_step10.py` | 通过（10 项） | `smokes/step10.json` |
| `smoke_step11.py` | 通过（13 项；首次 EXIT=139 打印 pass 后退出，重跑 2 次 EXIT=0，见 S-376） | `smokes/step11.json` |
| `smoke_step12.py` | 通过（38 项） | `smokes/step12.json` |
| `smoke_step12_data_root.py` | 通过（10 项） | `smokes/step12_data_root.json` |
| `smoke_step13.py` | 通过（37 项，模型迁移/角色/投影） | `smokes/step13.json` |
| `smoke_step14.py` | 通过（42 项，旧会话/资料/迁移） | `smokes/step14.json` |
| `smoke_step16.py` | 通过（44 项，用户壳/入口） | `smokes/step16.json` |
| `smoke_step18.py` | 通过（53 项，扩展中心） | `smokes/step18.json` |
| `smoke_settings.py` | 通过（28 项） | `smokes/settings.json` |
| `smoke_skills.py` | 通过（23 项） | `smokes/skills.json` |
| `smoke_channel.py` | 通过（31 项，模拟 iLink；真实微信待第 20 步窗口） | `smokes/channel.json` |
| `./scripts/check.sh` | EXIT=0：733 passed + 54 passed | `check.log` |

UI 证据沿用第 18 步复核第 2 轮（该轮之后只有写作解析、版本号、冒烟脚本与备份脚本改动，未改界面）：`docs/evidence/step-18/ui-audit/audit.json`、`ui-matrix/matrix.json` 各 100 项 FAIL:0，浏览器交互 `ui-interactions.json` pass。

## 备份/恢复演练

- 脚本：`scripts/backup.sh`（目录 tar 快照 + manifest sha256）、`scripts/restore.sh`（归档 sha256 → 清单逐文件 → SQLite integrity）。
- 真实数据根演练：`kb-next-dev/langbot-data`，71 个文件、11,341,320 字节；归档 sha256 `f8441828…`；恢复后清单 71/71、SQLite integrity ok（`backup-restore/backup.log`、`restore.log`、`manifest.json`）。
- 确定性副本演练：源复制到 `/tmp` 后备份/恢复，`diff -r` 0 行；恢复不留下 `-wal/-shm`（`backup-restore/backup-copy.log`、`restore-copy.log`、`diff-copy.log`、`manifest-copy.json`）。
- 旧数据/旧服务未动：旧 `kb-app`、`kb-gw` 仍 active，旧 cron `/etc/cron.d/trim-kb` 仍在；旧 `/api/about` 200。**注意：`kb-api.service` 实际在重启循环（MainPID=0，NRestarts=1043；journal 当日 1048 次 Address already in use），8766 实际由 PID 2016 的孤儿 `api_server.py` 服务（10:57:24 启动，早于第 19 步，属旧系统既有问题 S-378）**。新 `kb-next-gw` inactive。

## 待办（G5 未通过前不写成通过）

- 用户真实验收 3–5 稿、终审失败稿、渠道窗口实测。
- G5 独立复核。
- 用户确认正式版本号与是否切换生产（第 20 步需另行明确确认）。
- 第 20 步真实微信扫码/收发窗口、旧 worker 连续性观察。
