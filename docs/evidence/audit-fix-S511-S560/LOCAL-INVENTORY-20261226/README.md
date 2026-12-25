# 本机数据副本 / 旧备份 / 镜像状态只读复核（S-561、发布前）

- 时间：2026-12-26 03:22–03:23 CST；分支 `sync-055`；HEAD `44052a4c`（工作区干净）；版本 2.0.0。
- 依据：用户 2026-12-26 指示「继续按当前任务和既定计划往下做，不要停、不要等确认……遇到需要用户决定的事，先做完自己能做且不越界的部分」。
- 性质：**只读复核**。未写任何数据库/清单、未启停服务、未推送、未打包、未升级生产、未改版本；所有待决点保持原样。
- 原始输出：[local-inventory.txt](local-inventory.txt)。

## 1. 上一轮动作已收尾确认

- 隔离实例端口 18765/18766/18770/18771：**无监听**；生产 8765–8768：无监听（本轮未启停）。
- 临时根 `/private/tmp/kb-final-gate-20261226`、`/private/tmp/kb-dgate-ui-audit`、`/private/tmp/kb-dgate-composer`：**均不存在**。
- `git status --short` 除本证据目录外无其它改动。

## 2. W-54 / S-561：本机可清洗对象只读盘点（补全 W-54）

| 位置 | sha256（前后一致） | 扫描 / 候选 | 说明 |
|---|---|---|---|
| 已安装数据 `~/Library/Application Support/知识中枢/data/product/langbot.db` | `fbd1cd8c…fe6b1ae` | install/version/audit 各扫 24 行；**候选 0 / changed 0** | `skill_transforms` 目录不存在（missing_dir） |
| 仓库数据副本 `data/product/langbot.db` | `f7ce6646…252e4628` | **候选 0 / changed 0** | 旧 schema 缺表（missing_table）跳过，未写 |
| 旧备份 `~/Documents/nas-backup/20261206-turn0-small.tgz` | 13.8 KB | 16 个条目；**无 .db、无 skill_transforms** | 只读列目录，未解包 |

- 结论：**本机两份数据库副本可清洗对象均为 0，旧备份不含数据库** → 本机没有需要 `--apply` 的对象，也未执行任何写入。
- 命令：`./venv/bin/python kb-next/scripts/cleanup_skill_source_urls.py --db <path> --json`（不带 `--apply`，只读）。

## 3. 其它部署（NAS）只读连通性

- 按主机别名 KFNAS 直连测试：**ping 1 发 0 收（100% packet loss）**，`nc -z -G 4 -w 4 … 22` rc=1；未登录、未读取任何 NAS 数据。
- 结论：NAS 当前网络不可达，NAS 上可清洗候选数**仍未知**；等可达时再做只读干跑（默认不改数据），是否 `--apply` 仍待用户确认。

## 4. 公开镜像只读状态（发布仍待用户决定）

- Gitee `git ls-remote gitee main` → `8336186fea853d72398fc014330e88aa367f8575`。
- GitHub API `/repos/ningxialaofnag/knowledge/branches/main` → `8336186f…`（与 Gitee 一致；本地跟踪引用 `gh/main` 为较早的 `43578ed2`，以远端为准）。
- 该提交是 HEAD 祖先；HEAD 领先 **78** 个提交。未 push、未改版本/CHANGELOG、未打包。

## 5. 仍待用户决定（未越界执行）

1. **是否发布**：推送公开镜像、升修订版本号并补 CHANGELOG、打包、升级本机 / NAS 生产。
2. **W-54 / S-561 其它部署清洗**：NAS 当前不可达；以及审计原值备份的保留期限。
3. **S-566 方案 B**：公开历史重写（未做；当前树已无阻断项）。
