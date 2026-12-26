# 2.0.13 发布与本机验证（2026-12-26 11:42–11:50）

> 发布线：Mac 主线 `sync-055` → Gitee main + GitHub main；NAS 未动。
> 版本提交 `3ab8a0acd96e2b9bba075089992a71c53e3e9ab3`；tag `v2.0.13`（注释 tag 对象 `940ac7cde6e15b96ae050aafc959973380d24294`）。

## 1. 修复内容

- **S-599（切换工作目录后上传/同步仍写旧目录）**：用户实际选了 `/Users/kevin/知识库文档` 后，`/api/workdir` 已显示新目录，但 `data/config/system.json` 里出厂保存的 `upload.doc_dir` 仍指向旧的 `sources/workdocs`，`upload_handler._docdir()` 继续用它。修复：`workdir.set_primary` 同时更新保存的 `upload.doc_dir`；`config_manager.load()` 在工作目录已选定（`_WORKDOCS_SAVED`）时让 `upload.doc_dir` 跟随；失败回滚清单首行。代码提交 `0f0c7312`。根工程 `tests/test_workdir.py` 39 项通过/0 失败、`tests/test_config_env_1212.py` 全部通过。
- **S-600（没点同步就自动复制）**：用户只添加了 `SynologyDrive` 目录、还没确认目标目录时，程序已开始复制。根因两处：前端 `dsSave` 保存后无条件调用 `dsScan`；`mac/env.mac.sh` 默认开启 `KB_DIRSYNC_IN_APP=1` 的应用内定时扫描。修复：保存只登记不再扫，去掉自动频率选项并显示“仅手动同步”，`recheck_min` 存 0；`app.py` 不再启动目录自动同步线程；`mac/env.mac.sh` 强制 `export KB_DIRSYNC_IN_APP=0`。提交 `7f1c8dc0` + 补漏 `bf980213`。新增 `test_manual_dirsync_contract.py` 4 条。
- 说明：2.0.12 先发了 S-599/S-600 初版，随后发现自升级时旧 app 进程的 `KB_DIRSYNC_IN_APP=1` 会继承给新版启动器，导致自动线程仍启动；2.0.13 强制关闭并删除启动块，取代 2.0.12。2.0.12 的发行版已被清理。

## 2. 门禁与两包

- `kb-next/scripts/check.sh`：**1474 passed + 180 passed，rc=0**（80s，峰值内存 0.49G，CPU 97%）— [full-check.txt](full-check.txt)。
- 根工程：`tests/test_workdir.py` **39 通过 / 0 失败**、`tests/test_config_env_1212.py` **ALL PASS**（证据见 `docs/evidence/s599-workdir-docdir-20261226/`）。
- 模板 `node --check`：旧壳/新壳/writing 三个模板全部 script 块 0 错误；测试 `test_desktop_dialog_contract.py` 4 passed、`test_manual_dirsync_contract.py` 4 passed（在完整门禁里）。
- integrity OK（2.0.13）、secret_scan 工作区阻断 0/提示 2 — [integrity.txt](integrity.txt)、[secret-scan-worktree.txt](secret-scan-worktree.txt)。
- FPK：**87,652,601 B**，SHA-256 `4c6d24e258ad29fb0d2f7b09324b47533df7017735f3350b772c8e431b7e49d8` — [build-fpk.txt](build-fpk.txt)、[artifacts.txt](artifacts.txt)。
- DMG：**57,789,232 B**，SHA-256 `d46d2f1594715ef33745e02d8fa8ffde42c1d82e3c025e7ccea4db9e816718be`，Info.plist 2.0.13，Shell 编译通过 — [build-dmg.txt](build-dmg.txt)。
- 包内实测：`mac/env.mac.sh` 为 `export KB_DIRSYNC_IN_APP=0`；`app.py` 中 `Thread(target=_dirsync_auto_loop` 出现 0 次；旧壳/新壳模板含“仅手动同步”且 `dsSave` 内无 `dsScan(`。

## 3. 发行版与下载页

- GitHub release **498010127**、Gitee release **1517179**；均只保留 v2.0.13（旧 v2.0.12 已清理）。
- GitHub 附件大小 87,652,601 / 57,789,232（均 `uploaded`）；Gitee 实际下载 Content-Length 同为该两值 — [release-upload.txt](release-upload.txt)、[release-remote-check.txt](release-remote-check.txt)、[gitee-download-sizes.txt](gitee-download-sizes.txt)。
- `docs/下载.md` 自动更新为 2.0.13，`kb_download_page.py --check` ✓。

## 4. 本机升级与用户目录现场

- 2.0.11→2.0.12、2.0.12→2.0.13 两次官方自升级均完成；2.0.13 操作 **`20261226-114746-897c7e`**：11:47:46 → 11:48:31 **done 2.0.13** — [pre-update-check-status.json](pre-update-check-status.json)、[apply-response.json](apply-response.json)、[self-update-status.json](self-update-status.json)。
- 现场修复（在 2.0.11 上先做）：用户选定 `/Users/kevin/知识库文档` 后，通过 `/api/workdir/set` 保存并完成首次复制（当时 120 文件 / 6.4MB，旧目录保留 120）；随后重启服务使新目录生效。之后发现 `upload.doc_dir` 仍旧导致新复制仍进旧目录；把生产 `system.json` 的 `upload.doc_dir` 改为新目录后，下一轮「立即同步」新目录从 180 → 240 个文件、旧目录保持 180（[s599 prod-state](../s599-workdir-docdir-20261226/prod-state.txt)）。
- 2.0.13 升级后实测（[prod-api-check.txt](prod-api-check.txt)）：`/api/about` = **2.0.13 / 3ab8a0ac**；`/api/workdir` current/saved = `/Users/kevin/知识库文档`，pending=false；`/api/config` upload.doc_dir = `/Users/kevin/知识库文档`；文件 new=240、old=180、inbox=0；app 进程环境 **KB_DIRSYNC_IN_APP=0**；升级后 app.log 启动段只有 `bind first`/`ready`，**没有**“资料目录自动同步线程已启动”；`dirsync.last_scan` 仍为 11:29:57、`running=False`，即升级后没有自动再复制。
- 说明：当前新目录共 240 个文件，其中 60 个是首次自动重复同步时留下的 `.old.*` 旧版本备份（真实文档 180 个）；未擅自删除。是否清理这 60 个重复备份可另定。
- 用户此前未点同步时已发生的 60 份自动复制来自 S-600 旧行为；新版本保证保存目录不再自动复制，需点「立即同步」才开始下一轮。

## 5. 边界

- NAS 系统 cron 未改（不属本次 Mac 改动）。
- A-01/A-03/A-06/A-12/A-13/A-10 等待用户或另排期项不变；真实 WPS/模型成稿/外部渠道/Windows 未验收。
- 当前 `ingest` 状态显示 119/180 已检索完成、61 待处理；这是此前同步 + 本机多次重启时转入的文件，尚未完成索引，未把它写成“全部可检索”。
