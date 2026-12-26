# 2.0.32：整理库浏览、待确认重试、手动归类与撤销（S-626 / 审计 A-20）

日期：2026-12-26。本版在设置 → 资料目录和文档管理页加入整理库入口，让用户不必先按路径去文件夹找，也能纠正自动分类。发布与本机升级结果见文末。

## 功能

- **两个入口**：① 旧壳「系统设置 → 资料目录 → 整理库」卡片，显示总数/已归类/待确认/可撤销，按钮「打开整理库…」「重试全部待确认」；② 「文档管理」页右上角按钮「整理库：浏览 · 重试 · 改分类」，由嵌入的文档页调用父页面的整理库弹窗打开。
- **浏览与筛选**：宽弹窗可按状态（全部/待确认/已归类）、固定 9 大类、文件名/原路径/年份关键词筛选并分页；每项显示整理副本文件名与相对路径、原件路径、大类、年份、状态、分类依据、可撤销步数、整理副本是否还在。对话整理副本只读显示，提示去「对话记录」改名/备注。
- **待确认重试**：单条或「重试全部待确认」。重新读取原件分类；能确定才移出待确认，仍拿不准继续留在待确认并显示原因，不硬塞进大类；一项失败不影响其它项。批量接口返回 `tried/done/pending/errors/remaining`。
- **手动归类**：普通文档可从固定 9 大类中选择；移动现有整理副本（不重读/不改原件），同大类重复提交不重复记账。重名不同内容自动加 `(2)`，绝不覆盖已有文件。
- **逐级撤销**：每次手动归类或重试成功会把上一版分类/位置/状态压入 `undo`（最多 20 步）；「撤销上次调整」把文件与台账一起恢复一步，再写一条新台账。每次 `previous_paths` 保留旧路径。
- **安全边界**：所有路径限制在 `<知识根>/整理库` 的真实路径内（符号链接/`..` 越界拒绝）；移动前校验整理副本 SHA-256 与台账一致；原位置已有文件时撤销拒绝覆盖；文件移好但台账写入失败会把文件移回；整理/对话整理/手动操作共用根内 `系统数据/整理/.lock` 串行化。原件库、对话原件与根外路径都不动。
- **代码**：新增 `organizer_web.py`（5 个本地接口：`/api/organized/summary|list|retry|reclassify|undo`）；`organizer.py` 增加整理锁、统计/列表、重试、手动归类、撤销；`app.py` 注册可选模块；`templates/main.html` 增加卡片、宽弹窗与交互；`kb-next/src/langbot/templates_user/main.html` 增加文档页按钮与父页调用。版本升到 2.0.32。

## 工程验证

| 项目 | 结果 | 证据 |
|---|---|---|
| 新增整理库管理回归 | `tests/test_organizer_manage.py` **35/0**：统计/筛选、手动归类、同大类幂等、重名加 `(2)`、单条与批量重试、逐级撤销、对话副本只读、越界路径拒绝、HTTP 接口 200/400 | `tests-test_organizer_manage.log` |
| 既有整理回归 | `test_organizer.py` **28/0**（原有 9 大类/年份/去重/待确认/对话整理全部保持）、`test_conv_labels.py` **50/0** | `tests-test_organizer.log`、`tests-test_conv_labels.log` |
| 存储与迁移邻近回归 | `test_storage_root.py` **39/0**、`test_storage_migrate.py` **26/0**、`test_storage_relocate.py` **37/0**、`test_storage_relocate_e2e.py` **11/0**、`test_storage_relocate_kbctl.py` **3/0** | 同目录 `tests-test_storage_*.log` |
| 全量门禁 | `kb-next/scripts/check.sh` **1479 + 180 passed**，100s、峰值 0.55 GB、CPU 89% | `full-check.log` |
| 模板脚本语法 | `templates/main.html`、`kb-next/src/langbot/templates_user/main.html` 所有内联脚本 `node --check` 通过 | `template-js-syntax.log` |
| 隔离界面巡检 | 隔离实例真实 `app.py`（临时知识根，样例待确认/已归类各 1）`tools/ui/audit.py --quick --pages settings` 6 档 **FAIL:0**，32s、峰值 0.99 GB | `ui-audit-settings.log` |
| 生产界面巡检 | 生产 2.0.32（8765）`tools/ui/audit.py --quick --pages settings,docs`：6 档 × 2 页共 12 项全部 ok，**FAIL:0**，42s、峰值 0.52 GB、CPU 35% | `ui-audit-prod-settings-docs.log` |
| 生产设置回归 | `tools/ui/settings_check.py` 5 档 × 17 节：**107 ok / 0 FAIL / SETTINGS: OK**，32s、峰值 0.50 GB | `settings-check-prod.log` |
| 生产只读核对 | 摘要 `total=479 / done=396 / pending=83 / conversations=92 / undoable=0`；待确认前 5 条与关键词「合同」25 条可查；设置页含卡片/脚本、文档页含新按钮；巡检前后摘要完全一致；`/api/storage/status` 根 `/Users/kevin/知识中枢资料` 可用、issues 空 | `prod-organized-summary.json`、`prod-organized-list-*.json`、`prod-organized-ui-contract.txt`、`post-verification-organized-summary.json`、`prod-storage-status.json` |

## 发布与本机升级

- **提交/标签**：实现提交 `d05fd96171e5edc2fb92585805ba9fd8dde3e2f5`，注释 tag `v2.0.32`。发布时 Gitee `main`、GitHub `main` 与该 tag 均指向 `d05fd961`（`remote-refs.txt` 为发布时快照）；收口文档随后另提交，`main` 继续前进，`v2.0.32` 标签始终固定在 `d05fd961`。
- **安装包**（`artifacts-sha256.txt`）：
  - FPK `kb-agent_2.0.32_all.fpk`：**88,205,513 B**，SHA-256 `994e0ba7fa463772bca6a0abef2ea2b546235423029251514dd202020942080a`；`app.tgz` 内 `kb/organizer_web.py`、`kb/templates/main.html`、`kb/kb-next/src/langbot/templates_user/main.html` 均在，`kb/config.py` 版本为 2.0.32。
  - DMG `知识中枢-2.0.32-macOS.dmg`：**58,534,714 B**，SHA-256 `3cea69d2df2b94c77740f75f9da35eed1077c5c2cdce121b79a6ed434a3eceba`；挂载后安装器 Info.plist 版本 2.0.32，构建日志签名自检通过；构建时 `v2.0.32` 已指向 `d05fd961`。
- **双站发行版**：GitHub release **498269319**、Gitee release **1519204**，各只有当前版本；Gitee 附件包含 DMG、FPK 及平台自动生成的两个源码包；旧 v2.0.31 发行版已清理。远端发行版清单见 `remote-github-releases.json` / `remote-gitee-releases.json`，上传日志 `release-upload.log` / `release-gitee-recreate.log`；`docs/下载.md` 已更新为 2.0.32，`kb_release.py` 核对通过。
- **发布过程更正**：发布脚本在远端标签尚未同步前触发了发版，平台自动把 `v2.0.32` 建在旧 `main`（`f3893eb1`）。随后把 GitHub/Gitee 的 `v2.0.32` 标签纠正到 `d05fd961`；删除并重建 Gitee 发行版后最终 id=1519204，附件重新上传并核对；GitHub 发行版保持 id=498269319。最终 `remote-refs.txt`、`remote-*-releases.json` 已核对正确。
- **本机官方自升级**：`POST /api/update/apply` 操作号 **`20261226-180642-40d4fb`**，`from 2.0.31 → 2.0.32`，最终 `state=done` / 「升级完成」，error 为空；`/api/about` = 2.0.32 / `d05fd96171e5edc2fb92585805ba9fd8dde3e2f5`；再查更新 `check.state=up_to_date`、`latest_tag=v2.0.32`、`can_apply=false`。请求/状态见 `apply-response.json`、`post-update-status.json`、`prod-about.json`。

## 边界 / 未做

- 没有在生产整理库执行任何写操作：只调用了 summary/list 只读接口做核对，没有点真实的重试、手动归类或撤销。生产摘要升级后和巡检后均为 `479 / 396 / 83 / 92 / undoable 0`，未改任何生产整理副本或台账（`prod-organized-summary.json` 与 `post-verification-organized-summary.json` 一致）。
- 真实重试/归类/撤销与重名不覆盖由隔离根 + 35 项回归测试验证；设置页和文档页巡检覆盖布局与脚本加载，没有用真实鼠标逐个点击新弹窗按钮（JS 语法、HTTP 接口与页面入口契约已覆盖）。这是工程验证，不代表用户个人签收。
- 仍待决定：旧入口去留（A-01/A-03/A-06/A-07/A-09/A-12）、真实 NAS 跨设备/Windows/真实 WPS/模型成稿/外部渠道验收；NAS/Hnas 未动。A-20 为本轮唯一新修审计项。
