# 知识中枢 2.0.52 发布与本机升级证据（S-664 / S-665 / S-666）

日期：2026-12-27 03:03–03:13（Asia/Shanghai）。基线 2.0.51（`b6358a12c`，tag `v2.0.51`）。
发布提交 **`3a4983f08`**（版本 2.0.52 + CHANGELOG + 台账/审计证据）；壳重建提交
`7574d9179`；文档对齐提交 `d803a25a8`；下载页提交 `254dcde39`。
tag **`v2.0.52`**（annotated tag 对象 `d9e16d3acf64997879098397bc585861c0828892`，
peeled `d803a25a851132d1e3d72c78e5161afd0b0d500a`）。

## 本版内容

- **S-664（高，Windows，自升级重启；代码层；A-10 未关闭）**：`windows/kbctl.py` 的
  `_stop_one` 会 terminate app 的全部子孙；Windows 的 `DETACHED_PROCESS` 不改变父子
  关系，自升级调用链 `app → self_update worker → kbctl` 的 worker 与 kbctl 自己被
  一起杀掉，升级停在重启中。新增 `_caller_guard()` 保护 kbctl 自身与全部祖先 pid，
  只停止 guard 之外的子孙；等待退出改为 0.05–0.2s 短轮询 `is_running()/status()`，
  已退出或僵尸立即跳出。新增真实进程树回归 `test_windows_kbctl_worker_tree_s664.py`
  （旧代码失败、修后 passed）。
- **S-665（高，Windows，首次安装依赖探针；代码层；A-10 未关闭）**：首装只用
  `find_spec('langbot')` 判断智能体依赖，而 `_agent_env()` 把 `kb-next/src` 加入
  PYTHONPATH，本地源码总能被找到 → 误判已装、跳过 `deploy/requirements-agent.txt`。
  `windows/setup.py` 新增 `AGENT_BASE_MODULES`（quart/hypercorn/litellm/aiocqhttp/
  pydantic/sqlalchemy 等 12 个第三方包）与 `agent_deps_missing()`，安装决策、安装后
  自检、`--check` 共用；新增 `test_windows_setup_agent_probe_s665.py` 2 条真实全新
  venv 回归（旧代码 2 failed）。
- **S-666（中，Windows，环境页；代码层；A-10 未关闭）**：2.0.51 已有 Windows 首次
  安装器，但 `/env` 在 Windows 仍返回 `mode=unsupported`、页面写「知识中枢没有
  Windows 版」、Windows venv 探针也没有 PaddleOCR。现 Windows 返回只读 `managed`，
  `start` 指向 `windows\安装知识中枢.cmd`，文案按 Windows 首次安装器说明；venv 用
  `Scripts/python.exe` 或 `sys.prefix`，并额外检查 paddle/paddleocr。新增
  `test_windows_env_page_s666.py` 3 passed。

## 工程验证

- 定点回归：`test_windows_kbctl_worker_tree_s664.py`、`test_windows_kbctl_s661.py`、
  `test_windows_setup_agent_probe_s665.py`、`test_windows_setup_s662.py`、
  `test_windows_env_page_s666.py` 共 **26 passed in 1.88s**（03:05 复跑）。
- 完整 `kb-next/scripts/check.sh`（hv，02:59:44 起）：ruff / compileall /
  check_no_flask / check_no_cloud 通过；**1560 passed + 180 passed**
  （66.03s + 2.08s，hv 71s / 峰值 0.87GB / 100% 单核，退出码 0）。
  日志 `docs/evidence/audit-20261227/full-check-s664-s666.log`，
  详证 `docs/evidence/audit-20261227/s664-s666-windows.md`。
- 升版本后 `kb_ver.sh --check` ✓ 2.0.52；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK。
- 文档对齐：README / README.en / 文档中心 / 三平台安装页 / 用户手册 / 说明书 /
  技术架构 / 逐功能审计的当前版本段都改为 2.0.52 并写清三项修复与 A-10 未关闭
  （`d803a25a8`）；`docs/下载.md` 自动表随发行版生成 2.0.52 三平台（`254dcde39`）。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.52_all.fpk` | 87,606,364 | `08c4a56bb82adac2a2fedd83ba4e5dc7cf57a43dd6896a5b87a64ac34e177ac9` |
| `知识中枢-2.0.52-macOS.dmg` | 52,144,806 | `ba5e753389a509ee62d9177aef8ff6c849dad997e7ad6da753c44b9d7ca81fb8` |
| `知识中枢-2.0.52-Windows-x64.zip` | 93,250,218 | `d2ac963d1068e6162e6a797d127f9cf70313fcb44b9496cc812674123e6a2efc` |

- FPK 载荷 3330 文件（`build-fpk.log`）；DMG 通用二进制、payload 70M / 1896 `.py`、
  安装器与挂载后 strict 自检通过（`build-dmg.log`）；Windows zip 必需文件/顶层
  目录检查通过（`build-windows-zip.log`）。
- 三包均在 03:04–03:05 以发布提交 `3a4983f08` 的源码树构建；之后的 `d803a25a8`
  文档对齐、`254dcde39` 下载页与收口文档只改文档，不改代码。Windows zip 以
  `build_zip.py --ref 3a4983f08` 重生成后与已上传附件字节一致（93,250,218 /
  `d2ac963d…`）。
- KBShell：410,192 B，SHA `dbdc913fdb98219484e5c5878e3d9664978d0b3ce253787c18bd0bc8230cec0a`；
  仓库、安装副本、`/Applications/知识中枢.app/Contents/MacOS/知识中枢` 三处一致
  （`build-shell.log`、`installed-hashes-after.txt`）。

## 双站发布

- GitHub release **498759559**（v2.0.52）：附件 `kb-agent_2.0.52_all.fpk`
  87,606,364 B、`KnowledgeHub-2.0.52-macOS.dmg` 52,144,806 B、
  `KnowledgeHub-2.0.52-Windows-x64.zip` 93,250,218 B；旧 v2.0.51 发行版已清理。
- Gitee release **1521707**（v2.0.52）：FPK、DMG、Windows zip 与源码包；三个用户
  附件的公网 HEAD 均 200 且 Content-Length 与本地一致（`remote-release-verify.txt`）。
- 发布时 main 与 tag 在 Gitee/GitHub 均为 `d803a25a8` / annotated tag 对象
  `d9e16d3ac…`；随后下载页与收口文档提交使 main 前进，tag v2.0.52 仍固定指向
  `d803a25a8`。
- 旧 tag `v2.0.51` 已从本地、Gitee、GitHub 删除（本地 `git tag -d`、双站
  `:refs/tags/v2.0.51`）；两站发行版只留 v2.0.52，`docs/下载.md` 已由脚本重生成
  三平台表并 `--check` ✓。

## 本机官方自升级

- 升级前 `/api/about` = 2.0.51 / `b6358a12cf2bb9523c0951a760f479f97a2c3d7a`
  （`pre-about.json`）；更新检查得到 latest 2.0.52 / `can_apply=true`、mode=archive
  （`update-available.json`）。
- `POST /api/update/apply {"confirm":true}`（带 `X-Requested-With: kb-update`）→
  操作 **`20261227-030918-2822a5`**：`state=done`，message「已升级到 2.0.52」
  （`apply-response.json`、`update-status-wait.json`）。
- 升级后 `/api/about` = **2.0.52 / `d803a25a851132d1e3d72c78e5161afd0b0d500a`**，
  `/api/health` status=ok；`/api/update/status` 为 `current_version=2.0.52`、
  `latest_version=2.0.52`、状态 `up_to_date`、`can_apply=false`
  （`post-about.json`、`post-health.json`、`post-update-status.json`）。
- 安装副本 `windows/setup.py`、`windows/kbctl.py`、`env_web.py`、
  `templates/env.html`、`deploy/self_update.py`、`config.py`、`mac/KBShell`、
  `CHANGELOG.md` 的 SHA-256 与主线一致（`installed-hashes-after.txt`、
  `installed-hashes-match.txt`）。
- `/api/ingest/progress`：compile **237/237、100%**；`/api/stats`：nodes=1443、
  edges=6354、docs=239、kpages=299（`post-ingest-progress.json`、`post-stats.json`）。

## 清理

- `dist/` 只保留 `kb-agent_2.0.52_all.fpk`、`知识中枢-2.0.52-macOS.dmg`、
  `知识中枢-2.0.52-Windows-x64.zip`（及 `.sha256`）与 `用户手册.pdf`；已删 2.0.51 旧包。
- `deploy/.build`（239M）、`mac/installer/.build`（5.3M）已删；知识根
  `系统数据/update/backups` 的旧备份（167M）已清空（`cleanup.log`）。

## 边界

- **A-10 仍未关闭**：没有 Windows 实机，没有 Windows 桌面壳/卸载器/开机启动；
  Windows 上的安装、`kbctl restart` 升级重启、pip 安装、PaddleOCR 首次模型下载与
  识别、环境页真实渲染均未实机验收；ARM64/32 位不支持。
- 本版无界面代码改动（只有 S-666 的 Windows `/env` 文案/形态），未重跑全页 UI 审计；
  NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍留给用户决定或另排期。
- 工程验证不等于用户个人签收。
