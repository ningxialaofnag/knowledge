# 2026-12-26 发布产物 / 升级前备份清理（运维，非产品改动）

- 依据：用户 2026-12-22 清理授权（旧安装包、旧构建产物、旧备份、临时文件）；用户 2026-12-26 连续指令「继续按当前任务和既定计划往下做」。
- 背景：当日连续发布 2.0.0→2.0.7 并逐版升级本机，`dist/` 累积 8 个版本包（约 2.2G）；`~/Library/Application Support/知识中枢-backup-pre-2.0.1..7-20261226/` 累积 7 份升级前手动备份（约 2.4G）；`/private/tmp` 还留着旧 DMG 验证用的挂载目录（72M）等。
- 清理前 / 后与已删清单：[before.txt](before.txt)、[after.txt](after.txt)、[removed.txt](removed.txt)。

## 删了什么、留了什么

| 项 | 处理 |
|---|---|
| `dist/` 2.0.0–2.0.6 的 FPK + DMG（14 个文件） | 删除；保留 **2.0.7 的两包**与 `用户手册.pdf` |
| `知识中枢-backup-pre-2.0.1..2.0.6-20261226`（6 份，当日升级前手动备份，仅含 `config.py` + `data/`） | 删除；保留 **pre-2.0.7（394M，最新回滚快照）** |
| `/private/tmp/kb-prod-205`、`/private/tmp/kb-dmg-202` | 删除；保留 `/private/tmp/kb-cg-backup-20261226`（2.8M，S-577 的备份） |
| 被忽略的构建中转目录 `deploy/.build`（238M）、`mac/installer/.build`（4.1M） | 删除（构建脚本会重新生成），见 [removed-build-staging.txt](removed-build-staging.txt) |

约释放 **3.85 GB**；未触碰其它路径，未动生产/版本/发布状态/NAS。

## 实际清理时遇到的两件事（记下来防复现）

1. `rm -rf` 备份目录时遇到技能包的只读目录（`manifest.json`/`SKILL.md` Permission denied）；只对明确要删的 6 个备份目录 `chmod -R u+w` 后删除成功。
2. `/private/tmp/kb-dmg-202` 不是普通目录，是只读 DMG 挂载卷（`Read-only file system` / `Resource busy`）；确认挂载点后 `hdiutil detach /dev/disk8s1`，再删除空目录。

## 顺带核对（只读）

- 生产 08:31 `POST /api/update/check`（`X-Requested-With: kb-update`）→ `current_version=2.0.7 / latest_version=2.0.7 / version_relation=same / update_available=false / can_apply=false`，`/api/about` 200 → 升级到 2.0.7 后已是最新。
- NAS（KFNAS）与 Hnas 的 22/5666 端口、ping 仍不可达 → S-561/S-573 的现场核验仍做不了（未访问其数据）。

## 后续约定

- 每次发布只保留**当前版本**的 `dist/` 两包；升级前手动备份只保留**最近 1 份**（生成新备份并确认升级成功后清掉更早的），避免再次一天累积数 GB。
