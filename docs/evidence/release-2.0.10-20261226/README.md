# 2.0.10 发布与本机验证记录（2026-12-26 11:00–11:12）

> 不含密钥。发布线：Mac 主线 `sync-055` → Gitee main + GitHub main；NAS 未动。
> 版本提交 `a428cc86`；证据提交（tag `v2.0.10` 指向）`da50849c`；注释 tag 对象 `d3b38c004ddb1b5e1ad00a7f904d56c27fed081c`。

## 1. 这次修了什么

- **S-597（2.0.10 新增修复）**：本机从 2.0.7 直接官方自升级到 2.0.9 后，代码已是新版，但生产 `runtime/agent-venv` 仍没有 Vision/Quartz，`doc_read._read_image` 报 `Vision OCR 失败：No module named 'Vision'`。
- 根因：S-588 的依赖同步写在“正在运行的那一版”的 `self_update.py` 里；2.0.7 的旧升级器没有这段逻辑，跨过 2.0.8 直接升级时新增的 PyObjC 不会被安装。
- 修法：新版启动器 `mac/kbctl` 在启动新智能体前调用 `mac/ensure_agent_deps.sh`，先做 `import Vision, Quartz` 探针；缺失才按 `deploy/requirements-agent.txt` 依次用清华、阿里、PyPI 镜像 `pip` 补装并复验；失败只告警、不阻断其它功能启动。已装齐的环境不跑 `pip`。
- 相关提交：S-597 代码 `9ff681d3`，版本与文档 `a428cc86`；S-194 选项 (a) 与 S-588 自升级依赖同步由 `08bc8f67` 引入并随 2.0.8 发布。

## 2. 门禁与两包

- `kb-next/scripts/check.sh`：**1466 passed + 180 passed，rc=0**（67s，峰值内存 0.94G，峰值 CPU 102%）— [full-check.txt](full-check.txt)。新增 `tests/product/test_agent_deps_bootstrap.py` 4 条回归。
- `deploy/check_release_integrity.sh . source`：版本一致 2.0.10，旧站/新智能体/混合网关与启动配置齐全 — [integrity.txt](integrity.txt)。
- `secret_scan.sh` 工作区与 `--rev HEAD`：均阻断 0 / 提示 2（公开可接受的 NAS 数据卷路径与 `trim.*` 标识）— [secret-scan-worktree.txt](secret-scan-worktree.txt)、[secret-scan-revHEAD.txt](secret-scan-revHEAD.txt)。
- `deploy/build_fpk.sh` rc=0 → **87,650,341 B**，SHA-256 `03b6f78ce5e28dcaecf3b0b6ae91a7794e05da5d24a290655ff53f278cc2faae`，载荷 3281 文件 — [build-fpk.txt](build-fpk.txt)。
- `VERSION=2.0.10 mac/installer/build.sh` rc=0 → **55,632,432 B**，SHA-256 `77c0e1cdb5130b96995dd8d747b6cad56eca809900985b02ff2798d06d66e808`，Info.plist 2.0.10，通用二进制/signature 自检通过 — [build-dmg.txt](build-dmg.txt)。
- 包内抽查：FPK 载荷与 DMG payload 均含 `mac/ensure_agent_deps.sh`，`mac/kbctl` 含 S-597 调用；requirements-agent 的 PyObjC 声明在包内 — [artifacts.txt](artifacts.txt)。

## 3. 推送、发行版与下载页

- Gitee `main` 与 `v2.0.10`（peeled `da50849c`）已推送；`kb_release.py` 首次执行即成功，日志 [release-upload.txt](release-upload.txt)。
- GitHub release **497984422**：`KnowledgeHub-2.0.10-macOS.dmg` 55,632,432、`kb-agent_2.0.10_all.fpk` 87,650,341，均 `state=uploaded`；旧 v2.0.9 已清理。
- Gitee release **1516991**：两个附件已上传；实际下载 Content-Length 均为 87,650,341 / 55,632,432（[gitee-download-sizes.txt](gitee-download-sizes.txt)）；旧 v2.0.9 已清理。
- 两站最终均只剩 v2.0.10（[release-remote-check.txt](release-remote-check.txt)）；`docs/下载.md` 自动更新并通过 `kb_download_page.py --check`。

## 4. 本机生产官方自升级（2.0.9 → 2.0.10）

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.10-20261226`（`.kb-release.json` + `config.py` + `data/`，394M，0700）。
- `POST /api/update/check`：latest **2.0.10**、remote_commit `da50849c…`、`update_available`、can_apply true（[pre-update-check-status.json](pre-update-check-status.json)）。
- `POST /api/update/apply {confirm:true}` → 操作 **`20261226-110906-a601a5`**：11:09:06 → 11:09:53 **done 2.0.10**（[apply-response.json](apply-response.json)、[self-update-status.json](self-update-status.json)）。
- 升级日志在新版启动阶段记录：
  `[agent-deps] 新智能体缺少图像文字识别组件（Vision/Quartz），尝试按依赖清单补齐…` →
  `[agent-deps] 新智能体依赖补齐完成（https://pypi.tuna.tsinghua.edu.cn/simple）`，
  随后 `健康检查 ok=True version=2.0.10 commit=da50849c88b3`。
- 升级后 `/api/about` = **2.0.10 / da50849c**；`/api/health`、`/api/version`、`/api/workdir`、`/api/classify/status`、`/?page=settings`、`/agent-settings?embed=1&only=classify` 全部 200（[prod-api-check.txt](prod-api-check.txt)）。
- 再查更新状态 = **up_to_date / latest 2.0.10 / remote_commit=local_commit=da50849c**（[post-update-check-status.json](post-update-check-status.json)）。
- 生产 `runtime/agent-venv` 现可 `import Vision, Quartz`，`pyobjc-framework-vision 13.1` 已安装；补装日志窗口 11:09:40–11:09:45。

## 5. 真实内容 OCR 验证（升级后的本机生产运行时）

| 场景 | 输入 | 生产运行时 | 结果 |
|---|---|---|---|
| 截图读字 | `docs/evidence/release-2.0.5-20261226/prod-settings.png`（281,513 B） | `runtime/agent-venv/bin/python` + 新版 launcher 的 `PYTHONPATH`，调 `doc_read._read_image` | **0.66s / 653 字 / 42 行**，含「知识中枢」「系统设置」等 — [ocr-screenshot-prod.txt](ocr-screenshot-prod.txt) |
| 扫描版 PDF 入库解析 | 用上述截图生成的纯图片 PDF（1 页、3,891,569 B；内嵌文本层 0 字） | `runtime/venv/bin/python`（旧站生产运行时），调 `doc_pipeline.convert_to_md(..., allow_ocr=True)` | **0.80s / 667 字 / 42 行**，含「知识中枢」「系统设置」 — [ocr-scanned-pdf-prod.txt](ocr-scanned-pdf-prod.txt) |

说明：第一条验证的是本次 S-194/S-597 修复的新智能体读图路径；第二条验证“扫描 PDF 进知识库”的既有入库 OCR 路径（本次未改，确认生产运行时可用）。PDF 样例与临时目录用完即删，没有写入知识库。

## 6. 边界

- 不改 NAS，不做真实 WPS/模型成稿/外部渠道/Windows 验收。
- A-01 双壳、A-03 旧文件上传、A-06 旧采集/旧对话入口、A-12 旧工作目录清理仍待用户决定；决定前不删入口与数据。
- 2.0.10 只补“旧版直达升级后的依赖自愈”；2.0.9 的目录/工作目录、自动同步、并行启动、设置入口与横幅不变。
