# 2.0.30：多个 WorkBuddy / 多个 DSH 会话的来源标识、改名与备注（S-622，最终收口）

日期：2026-12-26。**当前公开版本与本机生产：2.0.30 / `91c37d76`**；GitHub release `498225490`，Gitee release `1518834`，两站各两个附件，旧版本发行版已清理（`v2.0.26`–`v2.0.29` 的发行版均被后续修订取代，tag 保留）。

## 版本演进

S-622 在 2.0.26 首次上线，随后生产验证发现旧导出消息来源归属引起的显示/重复问题，连续修订到 2.0.30：

| 版本 | 提交 | 本机自升级操作 | 说明 |
|---|---|---|---|
| 2.0.26 | `8eb1f785` | `20261226-162009-1ba5ef` | 来源标识、自定义显示名/备注、对话页「本日会话」改名、整理副本跟随改名 |
| 2.0.27 | `1ea7c3a1` | `20261226-164246-7c3fa0` | 旧 WorkBuddy 导出消息按唯一 session 来源补身份，避免同一会话显示成历史归档与本机两张卡 |
| 2.0.28 | `90a88ba4` | `20261226-165038-18652a` | 补来源时按 `(session, seq, 目标来源)` 去重，清理被合并的旧历史整理副本 |
| 2.0.29 | `9ed076a0` | `20261226-165833-484916` | 回填规则版本门控，已回填过的安装仍按新规则重跑一次 |
| **2.0.30** | **`91c37d76`** | **`20261226-170624-200453`** | 先对所有已带来源消息查重（2.0.27 已把旧消息补成 `wb-local`，旧检测找不到）；回填规则版本 3 |

最终生产验证：升级 2.0.30 后官方自升级 `done`，`/api/about` = 2.0.30 / `91c37d76`；再查更新 `can_apply=false`。触发一次全量同步 10.1 秒；`wb_state.legacy_duplicates_removed=1`、`origins_backfill_version=3`；对话归档 **27919 条 / 唯一键 27919 / 重复 0**（豆包 20058、DSH 7802、巴比 59）；整理库对话 Markdown 共 163 份，含 `来源：WorkBuddy（历史归档）` 的文件 0 份。见 `prod-verification.json`、`prod-conv-sync-now.json`、`prod-about.json`、`post-update-status.json`。

## 功能

- 新同步消息写入稳定 `origin_id/origin_label`：本机 WorkBuddy 老版与 AI 新版按数据目录区分，本机 DSH、跨设备来源（`remote_sources`）按来源 id 与用户起的当前名称区分；旧归档只在能唯一对应来源时补身份，两台设备同前缀无法判断则不猜。
- `conv_labels.py` 在 `<知识根>/系统数据/config/conversation_labels.json` 按 `(origin_id, session)` 保存显示名与备注；重复同步保留改名，同名会话不互相覆盖，两字段留空保存恢复默认。
- 对话页某天消息上方有「本日会话」栏，显示来源/显示名/备注/条数，点击可改名或加备注；`/api/conv/session_meta` 提供 GET/POST。
- 整理库对话 Markdown 的 H1、文件名与备注跟随自定义名；只改知识中枢自己的整理副本，不改源 JSON、原件、远端文件，不回写 WorkBuddy/DSH。来源合并后被取代的旧历史归档整理副本会清理掉；来源已删除或无法判断来源的副本保留。

## 门禁与构建

- `tests/test_conv_labels.py`：**50/0**（`test-conv-labels.log`）
- `kb-next/scripts/check.sh`：**1479 passed + 180 passed**（`full-check.log`）
- `tests/test_conv_dedupe.py`、`test_conv_auto.py`、`test_conv_sync_lock.py`、`test_conv_sync_simplify.py`、`test_remote_sources.py`、`test_workbuddy_sources.py`、`test_organizer.py` 通过
- `deploy/check_release_integrity.sh . source` OK；`node --check` 页面脚本 rc=0
- UI 审计：`tools/ui/audit.py --quick --pages dash,agent,search,docs,wiki,eval,settings` **FAIL:0**（`ui-audit-7pages.log`）；完整快速审计有 **14 项既有的 nebula `live=False` 失败**（星图独立页，与本轮无关；`ui-audit-full.log`）。对话页不在当前 audit 的 `PAGES` 菜单清单中，本轮对该页做的是后端接口与生产数据字段验证、页面脚本语法检查；未另写临时浏览器脚本。
- 安装包：DMG **59,776,152 B**（SHA-256 `db526ff9…fff7`），FPK **87,825,616 B**（SHA-256 `3b722170…400a`）；完整哈希见 `artifacts-sha256.txt`。首次发布 API 两站 HTTP 0，重试一次两站上传成功并清理 v2.0.29；日志见 `release-upload-attempt1.log` / `release-upload.log`。

## 未做/边界

- 真实 NAS 的挂载目录/SSH 拉取仍未实测（NAS 坏且在海南、当前不可达）；多设备跨设备来源的改名/备注用离线假远端目录与本地同名会话回归覆盖。
- 2.0.26 升级后首次全量同步把此前尚未归档的本机 DSH 会话（40 个 / 7796 条）首次入库；这是正常首次归档，经 `session+seq+origin_id` 校验无重复。
- `tests/test_conv_sources.py` 6 项断言因仍只改旧 `imp.BASE` 而已过期，登记 S-624；本轮未改该测试，其余相关回归全过。
- 旧目录 `/Users/kevin/Library/Application Support/知识中枢/data` 与 `/Users/kevin/知识库文档` 仍保留，未清理；等待用户决定。
