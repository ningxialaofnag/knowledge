# 独立 QA 回归摘要（@qa，2026-12-26）

范围：知识中枢 2.0.34 / S-627 / S-616 残留，只读生产核对 + 隔离离线回归；未改源码/配置/数据库，未 stage/commit，未触发升级。

## 结论

- P0：无。P1：无。P2：3 项（见下）；两处后续需用户口径/另行排期。
- QA 观察窗口 20:40–20:42：`/api/about`=2.0.34 / `adedd72728583cc56defd53f2a8b6a56f437fef4`；8765 `/health`+`/` 200、8766 `/health` 200（sources=1707、chunks=28548）、8767 `/health` 200、8768 `/health` 200。App 实体在 `/Applications/知识中枢.app`，`~/Applications/知识中枢.app` 为软链；三处壳 SHA-256 均为 `b5706db0…`。
- 存储：`configured=true, usable=true, writable=true, marker_ok=true, legacy_present=false, issues=[]`；程序目录 data/logs/sources/inbox/知识库位置.txt 均不存在（退出后复查同样不存在）。旧残留目录 manifest 77 文件逐个 sha/大小与 manifest 一致；74 个旧技能文件与知识根同内容 74/0 差异。
- 升级链：2.0.33→2.0.34 操作 `20261226-203831-2b92fb` done，20:38:31→20:39:40，error 空；`update.log` 记预检通过、程序文件切换 6312/旧6371、健康检查两次 ok version=2.0.34 commit=adedd7272858、升级完成；壳备份链 `9e797917…`→`f8dc6233…`→live `b5706db0…` 正常。
- 发布物：dist 只有 FPK 88,005,420 B / DMG 52,281,411 B（+用户手册）；SHA-256 与证据及 GitHub digest 一致；DMG 只读挂载核对安装器/payload 版本 2.0.34、payload mac/KBShell=b570…；FPK manifest 2.0.34、内层 config.py 2.0.34；GitHub release 498396863、Gitee 1519942，Releases 均仅 v2.0.34，附件大小一致（Gitee HEAD dmg 52281411 / fpk 88005420）。
- 测试（全部 rc=0）：test_archive_update 24 OK；test_update_engine 11 OK；test_storage_root 40/0；test_release_integrity 22/0；pycheck 588 OK。
- 未测：UI 审计、新用户 DMG/FPK 冷安装、Gatekeeper 开启新机、NAS。QA 清理了全部 /tmp 测试目录/挂载点，无残留进程。

## P2

1. **P2-1 远端 Git tags 未删**：GitHub/Gitee Releases 各仅 v2.0.34，但 tags 各 284 个。既有规则 `kb_release.py` 是“旧发行版清理，Git 标签与 CHANGELOG 保留”，是否连历史 tag 也删待用户确认。
2. **P2-2 DMG 安装器 strict 校验失败**：`codesign --verify --strict` 因 payload 中 `docs/shots -> ../shots` 悬空符号链接失败；普通 `--verify`/`--deep` 通过，安装器复制不受影响，ad-hoc 签名；非本轮引入。已登记 **S-628**，未扩范围修。
3. **P2-3 遗留 1.0.0 旧 FPK**：`static/knowledgehub.fpk`、`static/知识中枢.fpk`、`_nas-deploy/kb-app/knowledgehub.fpk`；已按用户“旧版全部删掉”清理，当前本机只剩 dist 的 2.0.34 两个包。

## 环境事件

- 20:42:48 App 收到 AppKit 正常 `terminate:`，之后 8765–8768 无监听、无服务进程；QA 未执行 kill/restart，属外部正常退出。Lead 随后重新打开 App，并按 S-627 独立实测了一次 2.0.34 壳退出清理（`exit-cleanup.txt`：壳 +0.11s、四监听 +0.37s、服务进程 +3.16s 全部消失），再次打开保持运行。
