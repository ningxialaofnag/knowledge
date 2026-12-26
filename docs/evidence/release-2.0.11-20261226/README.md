# 2.0.11 发布记录（2026-12-26 11:17–11:24）

> 发布线：Mac 主线 `sync-055` → Gitee main + GitHub main；NAS 未动。
> 版本提交 `1612aca5ec6c640b2822abadabeb827cabd466c9`；tag `v2.0.11`（注释 tag 对象 `6a440f1f153449a6e36d9a810b46a2ae7aedf24a`）。

## 1. 修复（S-598）

- 用户选好工作目录 `/Users/kevin/知识库文档` 后点「保存并复制资料」无反应；服务端日志没有任何 `POST /api/workdir/set`。
- 根因：macOS 桌面壳 `AppShell.swift` 声明了 `WKUIDelegate` 但没实现 `runJavaScriptAlertPanel/ConfirmPanel/TextInputPrompt`；WKWebView 中页面调用原生 `confirm()` 后没有可见弹窗，保存流程在确认步骤停住。`otool -oV` 显示已安装的 `Shell` 类只有 4 个 webView delegate，没有三种 JS 弹窗方法。
- 修法：旧壳/新壳 `main.html` 新增页面内 `kbConfirm`（Promise + 遮罩 + 取消/确定），替换两模板共 14 处原生 `confirm`；`writing.html` 的 7 处 `alert` 改为页面内 `kbNotice`；`AppShell.swift` 补齐三种 `WKUIDelegate` 原生弹窗（新 DMG 生效）；新增 `test_desktop_dialog_contract.py` 4 条回归。
- 代码提交 `e45adce0`；版本与文档 `1612aca5`。

## 2. 门禁与两包

- 全量 `kb-next/scripts/check.sh`：**1470 passed + 180 passed，rc=0**（67s，峰值内存 0.75G，峰值 CPU 98%）— [full-check.txt](full-check.txt)。
- integrity OK、secret_scan 工作区与 `--rev HEAD` 均阻断 0/提示 2 — [integrity.txt](integrity.txt)、[secret-scan-worktree.txt](secret-scan-worktree.txt)、[secret-scan-revHEAD.txt](secret-scan-revHEAD.txt)。
- FPK `dist/kb-agent_2.0.11_all.fpk`：**87,652,064 B**，SHA-256 `07d968bd52d2574ea892ab3cad9f5eeae9c4dd2fb3bcf6f86c423a231a026a7c`，载荷 3281 文件 — [build-fpk.txt](build-fpk.txt)。
- DMG `dist/知识中枢-2.0.11-macOS.dmg`：**59,141,316 B**，SHA-256 `a342c6d7482709e085b9a26cfd8214a09e9d0abeed715577d5006ce079a5aa46`，Info.plist 2.0.11，Shell 编译成功（308K）— [build-dmg.txt](build-dmg.txt)。

## 3. 发行版与本机升级

- GitHub release 497993415、Gitee release 1517073，两站只保留 v2.0.11（旧 v2.0.10 已清理）；Gitee 实际下载 Content-Length 与本地字节数一致 — [release-upload.txt](release-upload.txt)、[release-remote-check.txt](release-remote-check.txt)、[gitee-download-sizes.txt](gitee-download-sizes.txt)。
- 本机 2.0.10 → 2.0.11 官方自升级操作 `20261226-112257-b1a694`：11:22:57 → 11:23:54 **done**；升级后 `/api/about` = 2.0.11 / 1612aca5 — [apply-response.json](apply-response.json)、[self-update-status.json](self-update-status.json)。
- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.11-20261226`（398M，0700）。

## 4. 发布后紧接着发现的关联问题（已另修，进 2.0.12）

- **S-599**：用户实际点保存成功前，服务端 `/api/workdir/set` 被我们通过接口代为执行后发现：`upload.doc_dir` 仍在 `data/config/system.json` 里记着旧默认目录，后续目录同步继续把新文件搬回旧工作目录。已在 `workdir.py`/`config_manager.py` 修，并修复本机配置/补齐文件；详见 `docs/evidence/s599-workdir-docdir-20261226/`。
- **S-600**：用户反馈没有点「立即同步」就开始复制。根因是 `dsSave` 自动调用 `dsScan`，且 `mac/env.mac.sh` 默认开启应用内自动调度（`KB_DIRSYNC_IN_APP=1`）。已改为保存只登记、手动点「立即同步」才复制、应用内调度默认关闭；见 2.0.12 发布记录。
