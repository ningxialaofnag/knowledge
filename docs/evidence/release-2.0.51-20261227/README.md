# 知识中枢 2.0.51 发布与本机升级证据（S-662 / S-663）

日期：2026-12-27 02:42–02:51（Asia/Shanghai）。基线 2.0.50（`ae71171b80f6197f26c742ceb36f388f94cb55c3`）。
发布提交 **`b6358a12cf2bb9523c0951a760f479f97a2c3d7a`**；tag `v2.0.51`
（annotated tag 对象 `a9c13a600eb226d79890acc5649e6bc1bdc65b08`，peeled `b6358a12c`）。
修复/安装提交见 `docs/evidence/audit-20261227/s662-windows-install.md` 与 CHANGELOG。

## 本版内容

- **S-662（高，Windows，首次安装器；A-10 未关闭）**：新增 `windows/setup.py` 与
  `windows/安装知识中枢.cmd`、`启动知识中枢.cmd`、`停止知识中枢.cmd`、`查看状态.cmd`；
  首次运行先选知识根（应用级指针 `%APPDATA%\知识中枢\知识存储位置.txt`），建
  `runtime/venv` 与 `runtime/agent-venv`，按 `deploy/requirements-windows.txt`
  与 `requirements-agent.txt` 装依赖，下载并 SHA-256 校验 ONNX / tokenizer，实际编码
  与 `import langbot` 自检后调 `windows/kbctl.py start` 并打开 8765。
  不依赖 bash/git/管理员；重复运行跳过已完成项；`--check` 为只读预检。
- `deploy/requirements-windows.txt`：与 macOS 同用 ONNX/tokenizer 而不是
  torch/sentence-transformers；去掉 PyObjC 与 gunicorn，加入 `paddlepaddle==3.3.1`
  和 `paddleocr==3.8.0` 供 Windows OCR。
- **S-663（中，Windows，自升级入口）**：`deploy/self_update.py` 在 `os.name == 'nt'`
  时比较/安装 `deploy/requirements-windows.txt`，旧版没有该文件时按依赖变更处理，
  回滚旧版没有时退回 server 清单；`_agent_python()` 查 `Scripts/python.exe`。
  `update_engine` 与 self_update 将 `windows/kbctl.py + windows/setup.py` 的无 `.git`
  源码安装识别为 archive 更新目标。
- `windows/build_zip.py`：把 Git 已跟踪的源码打成 Windows 源码 zip；检查必需文件，
  排除顶层 runtime/venv/models/data/dist，不混入 `.git`。
- `scripts/kb_release.py` / `scripts/kb_download_page.py`：把 Windows zip 纳入
  当前版本第三附件、GitHub ASCII 名与下载页自动表。

## 本轮修正

- 升 2.0.51 后第一次 DMG 构建报 `mac/KBShell` 哈希不一致（壳内嵌版本号），按既有门禁
  运行 `mac/installer/build_shell.sh` 重建并提交（`e32c48121`），新壳 410,192 B /
  SHA `a0fdc657c0e18da1176013a21938fb61fc7731b2690e1fc25e150f86f0caa9c9`。
- 第一次 DMG 构建还发现隔离真实服务测试遗留在 `kb-next/gateway/run/kb.sock` 的
  Unix socket，`codesign` 报 `unsupported resource found`；已删该临时 socket 后重跑
  构建成功。Windows 上网关不走 Unix socket；这次是本机隔离测试脚本未指定
  KB_GATEWAY_SOCKET 留下的工作区残留，清理后已恢复干净。
- Windows zip 构建脚本的两处显式检查在首次自测中误报（`.gitignore` 被 `.git` 前缀
  命中；上游 `langbot_plugin/runtime/` 目录被任意位置匹配命中），已分别改成只拦
  `.git/` 与只拦顶层 runtime/venv/models/data/dist/`__pycache__`/.venv，提交
  `23124e451`、`ddb071e1a`，并把产物 chmod 0644（`b6358a12c`）。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.51_all.fpk` | 87,598,949 | `8022227f745c264dae08e69b684119881c1655dfbb1d690a85378523366c9fba` |
| `知识中枢-2.0.51-macOS.dmg` | 51,521,872 | `da257f1ac6274bbf40b64e448e7a735f4f8e45c2ca1294e0b42fb3aa9ffa58a1` |
| `知识中枢-2.0.51-Windows-x64.zip` | 93,208,371 | `abfccfcb3784dfbbb6384d7dc13d5a82b136c717021d7672f389fe0d2d64784f` |

- FPK 载荷 3330 文件（`build-fpk.log`）；DMG 通用二进制、payload 70M / 1896 `.py`、
  strict 签名与挂载后 strict 自检均通过（`build-dmg.log`）；Windows zip 必需文件/
  顶层目录检查通过（`build-windows-zip.log`）。
- KBShell：410,192 B，SHA `a0fdc657c0e18da1176013a21938fb61fc7731b2690e1fc25e150f86f0caa9c9`；
  仓库、安装副本、`/Applications/知识中枢.app/Contents/MacOS/知识中枢` 三处一致
  （`installed-hashes-after.txt`、`build-shell.log`）。

## 双站发布

- GitHub release **498742145**（v2.0.51）：附件 `kb-agent_2.0.51_all.fpk`
  87,598,949 B、`KnowledgeHub-2.0.51-macOS.dmg` 51,521,872 B、
  `KnowledgeHub-2.0.51-Windows-x64.zip` 93,208,371 B；旧 v2.0.50 发行版已清理。
- Gitee release **1521660**（v2.0.51）：FPK、DMG、Windows zip 与源码包；三个用户
  附件的公网 HEAD Content-Length 均为 200 且与本地一致（`remote-release-verify.txt`）。
- 发布上传时 main 与 tag 在 Gitee/GitHub 均为 `b6358a12c` / annotated tag object
  `a9c13a600eb226d79890acc5649e6bc1bdc65b08`（`remote-release-verify.txt`）；随后收口文档
  提交使 main 前进，tag v2.0.51 仍固定指向发布提交 `b6358a12c`。
- 旧 tag `v2.0.50` 已从本地、Gitee、GitHub 删除（`delete-old-tags.log`）；
  四个站点发行版只留 v2.0.51，`docs/下载.md` 已由脚本重新生成三平台表。
- 上传日志：`release-upload.log`（GitHub/Gitee 各 3 个附件成功、旧发行版清理、下载页核对）；
  GitHub 镜像推送日志 `gh-push.log`。

## 本机官方自升级

- 升级前 `/api/about` = 2.0.50 / `ae71171b80f6197f26c742ceb36f388f94cb55c3`
  （`pre-about.json`）；检查更新得到 latest 2.0.51 /
  remote `b6358a12cf2bb9523c0951a760f479f97a2c3d7a` / `can_apply=true`
  （`update-available.json`）。
- `POST /api/update/apply {"confirm":true}`（带更新面板要求的 `X-Requested-With:
  kb-update` 头）→ 操作 **`20261227-024826-780129`**，`state=done`，
  message「已升级到 2.0.51」（`apply-response.json`、`update-status-wait.json`）。
- 升级后 `/api/about` = **2.0.51 / `b6358a12c`**，`/api/health` status=ok
  （`post-about.json`、`post-health.json`）；`/api/update/status` 为
  `current_version=2.0.51`、`state=up_to_date`、`can_apply=false`、latest=2.0.51
  （`post-update-status.json`）。
- 安装副本 `windows/setup.py`、`windows/kbctl.py`、`deploy/self_update.py`、
  `deploy/requirements-windows.txt`、`config.py` 的 SHA-256 与主线一致
  （`installed-hashes-after.txt`）。
- `/api/ingest/progress`：compile **237/237、100%**；`/api/stats`：nodes=1443、
  edges=6354、docs=239、kpages=299（`post-ingest-progress.json`、`post-stats.json`）。

## 清理

- `dist/` 只保留 `kb-agent_2.0.51_all.fpk`、`知识中枢-2.0.51-macOS.dmg`、
  `知识中枢-2.0.51-Windows-x64.zip`（及 `.sha256`）与 `用户手册.pdf`；已删 2.0.50 两包。
- `deploy/.build`、`mac/installer/.build` 已清；知识根 `系统数据/update/backups` 清空。

## 边界

- **A-10 仍未关闭**：没有 Windows 实机，没有 Windows 桌面壳/卸载器/开机启动；
  Windows 上的安装、启动、自动升级重启、文件权限、Paddle OCR 首次模型下载与识别
  均未实机验收；ARM64/32 位不支持。前端界面无改动，未重跑全页 UI 审计。
- NAS / Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍留给用户决定或另排期。
- 工程验证不等于用户个人签收。
