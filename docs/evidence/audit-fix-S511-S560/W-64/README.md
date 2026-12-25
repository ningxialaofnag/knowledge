# W-64 / S-483 只读复核 + S-577（git commit-graph 缓存修复）— 2026-12-26 05:57–06:00

**只做仓库维护，不改任何代码；版本仍 2.0.0，未推送/未发布。**

## 1. S-483 只读复核：私有更新 ref 已恢复有效

- `git show-ref refs/kb-update/tag` → `950ba1381a96fde659deda860f12dd0309ec4918 refs/kb-update/tag`；`git cat-file -t` = `tag`（合法对象）；它正是 `refs/tags/v2.0.0` 指向的 annotated tag 对象（解到提交 `ea211e2b`，2026-12-25 11:22:22「公开发行 2.0.0」）。
- `.git/gc.log` 不存在；`git show-ref` 不再报 `bad ref`。
- 链路：`update_engine.py` 第 383 行每次检查更新时 `fetch --no-tags <remote> +refs/tags/<tag>:refs/kb-update/tag`；2026-12-25 之后的一次检查（v2.0.0）已用有效对象覆盖该 ref → **S-483 描述的悬空 ref 已不存在，无需代码修复**（只读结论）。
- 证据：[repo-health-log.txt](repo-health-log.txt)。

## 2. 新登记 S-577（操作副作用，已修）：split commit-graph 缓存引用 65 个已清理提交

- 经过：复核 S-483 时为了确认 repack 可用，执行了 `git repack -adn`。**`git repack -n` 不是 dry-run**（帮助：`-n do not run git-update-server-info`）；实际在 05:57:20 做了 `-a -d` 重打包：3 个 pack + 512 loose → 1 个 pack 46,629 对象（原 48,025）。旧 pack 里 1,396 个不可达对象（含 65 个提交）随旧包被移除。
- 现象：`git fsck --full` **rc=16**、130 行输出：65 个对象 `error: Could not read <oid>` + 65 行 `failed to parse commit <oid> ... for commit-graph`；`git commit-graph verify` 同样报错。来源是 04:12 生成的 split 基座 `graph-41bf84f4….graph` 仍把 65 个提交记在提交图里，而它们的对象刚被清理。
- 安全性核对：这 65 个 OID 与 `git rev-list --all`（所有 ref 可达提交）交集 **0**；与 `git reflog --all`（723 个 OID）交集 **0**；`git log --all`、`git show-ref`、`git status` 全部正常。属不可达旧对象，无可达历史丢失；清理后 `git fsck` 除这 65 个提交图条目外无 missing/dangling 其它错误。
- 修法（只动派生缓存，不动任何 ref）：
  1. 备份 `.git/objects/info/commit-graphs`（chain + 2 个 graph 文件）到 `/private/tmp/kb-cg-backup-20261226/removed-commit-graphs/`，记 sha256；
  2. 将该目录移出 `.git/objects/info/`；
  3. `git commit-graph write --reachable --no-progress` → 生成单一 `.git/objects/info/commit-graph`（1,370,492 字节），write rc=0。
- 结果：`git commit-graph verify` **rc=0**；`git fsck --full` **rc=0、0 行输出**；`git count-objects -v`：in-pack 46,629 / packs 1。证据：[fsck-errors-before-fix.txt](fsck-errors-before-fix.txt)（130 行）、[commit-graph-missing-oids.txt](commit-graph-missing-oids.txt)（65 个 OID）、[repo-health-log.txt](repo-health-log.txt)。

## 3. 边界

- 未改产品代码/模板/网关/服务/配置/端口/数据/版本（仍 2.0.0）；未推送、未打包、未发布、未动 NAS；未删除或改写任何 ref、未执行历史重写。
- 因 `-n` 误判导致的一次真实重打包已如上如实记录；备份留在 `/private/tmp/kb-cg-backup-20261226/`（不属仓库）。
- 待决不变：① 发布 2.0.1；② S-566 B 历史重写（需同时豁免禁强推）；③ S-573 换密码/清旧值；④ S-561 其它部署清洗口径（NAS 不可达）；⑤ 是否升级生产 2.0.0。
