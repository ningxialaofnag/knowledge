# 知识中枢 2.0.45 发布与本机升级证据（S-655）

日期：2026-12-27 00:31–00:56（Asia/Shanghai）；基线 2.0.44（`4c8b753a6`）。
发布提交 `7f6b600aae2b5bfb62c914306fd5b509b4fb5921`，tag `v2.0.45`。
台账 S-655；上一版证据见 `docs/evidence/release-2.0.44-20261227/`。

## 现象与根因

2.0.44 升级后 night_worker 自动编译时，`/api/ingest/progress` 的 compile
`total = compiled + backlog + dead` 从 8/238 涨到 25/255、57/287（实际总量不变）：
`night_worker` 只在批开始 `state['backlog'] = len(candidates)` 算一次，成功一篇只
`state['compiled'].append(path)`，不同步减 backlog → 首页显示越来越不对劲。

## 修法

- `night_worker.py` 每成功编译一篇（含“已入库文档的另一份副本，并到同一节点”）
  即时 `state['backlog'] = max(0, int(state.get('backlog') or 0) - 1)`；
- 失败到 `MAX_ATTEMPTS`（不再算候选）也即时扣减；
- 批开始仍按候选重算，批结束后的 backlog/compiled/dead 一致。
- 不改用户设置、不改变自动编译行为。版本全源升 2.0.45，CHANGELOG / README /
  用户手册 / 说明书 / 安装说明 / 旧审计说明书当前版本同步，重建 KBShell。
- 该小版本只改 `night_worker.py`（+6 行）与版本文档，无 UI 改动、无新模型调用。

## 测试与门禁

- `py_compile night_worker.py` OK。
- 全量 `kb-next/scripts/check.sh`：**1510 passed + 180 passed**（69s，峰值 0.81GB；
  `docs/evidence/release-2.0.45-20261227/full-check.log`）。
- `bash deploy/check_release_integrity.sh . source` OK（`integrity.txt`）；
  `scripts/secret_scan.sh` 阻断 0 提示 2（`secret-scan.txt`）；`git diff --check`
  无输出（`diff-check.txt`）；`kb_ver.sh --check` 2.0.45 通过。
- 说明：本机 PATH 的 Homebrew Python 3.15 仍有 `_dup3`，全程用
  `PATH="$PWD/venv/bin:$PATH"` 的仓库 Python 3.12；未改用户系统环境。

## 发布物

- 版本 `2.0.45`，发布提交 `7f6b600aae2b5bfb62c914306fd5b509b4fb5921`，tag `v2.0.45`。
- FPK：`kb-agent_2.0.45_all.fpk`，**87,572,212 B**，SHA-256
  `e9e60ef82f86f409c60cc0b5287f90cd701d7f797e5b06faf46eb84a3bb26a8f`。
- DMG：`知识中枢-2.0.45-macOS.dmg`，**51,465,269 B**，SHA-256
  `66762e8fd1c1e651f63f36bd6d32f8a32b338110c8c924dc80c188f0d5f53350`。
- KBShell：**410,192 B**，SHA-256
  `403d263a7de3d85c391ac8a6572bc3860fd169c67be9f8a0797fa16703a22fac`；
  随 2.0.45 重建并入库。
- GitHub release **498623730**（v2.0.45）附件：kb-agent_2.0.45_all.fpk 87,572,212 B、
  KnowledgeHub-2.0.45-macOS.dmg 51,465,269 B；Gitee release **1521297**（v2.0.45）附件同名同大小。
  两站只剩 v2.0.45；旧 v2.0.44 发行版已清理；旧 tag v2.0.44 已删
  （`remote-release-verify.txt`、`push-and-tag-replace.log`）。
- **网络说明**：上传期间本地代理多次 `CONNECT tunnel failed, response 403`
  （GitHub/Gitee 大附件上传都在成功前反复失败）；用 curl 重试后两站两个附件均
  上传成功，并用 API 逐个核对大小。GitHub 上传前误建了一个 `__probe__.txt`
  （上传探针），已 DELETE（HTTP 204）；旧 release 498612204 DELETE（HTTP 204）。
  没有把失败日志当证据；最终状态以 `remote-release-verify.txt` 与两站 API 为准。
- 下载页由 `scripts/kb_download_page.py` 重新生成，`--check` ✓（最新 2.0.45）；
  `kb_release.py --check-docs` ✓。下载页提交 `cd7d62a2c`。

## 本机官方自升级

- POST `/api/update/check`（`X-Requested-With: kb-update`）→ `update_available`：
  current=2.0.44 / latest=2.0.45 / can_apply=true（`update-status-after-check.json`）。
- POST `/api/update/apply` `{confirm:true}` → 操作 **`20261227-004805-e96ce7`**，
  `from_version=2.0.44` / `target_version=2.0.45`（`apply-response.json`）。
- `/api/about` = `2.0.45` / `7f6b600aae2b5bfb62c914306fd5b509b4fb5921`（`post-about.json`）；
  `/api/health` = `ok / 2.0.45`（`post-health.json`）；再查更新 `up_to_date`、
  `can_apply=false`（`post-update-check-status.json`）。
- 三处壳 SHA-256 全部 `403d263a…`：`/Applications/知识中枢.app/Contents/MacOS/知识中枢`、
  `~/Library/Application Support/知识中枢/mac/KBShell`、仓库 `mac/KBShell`
  （`launcher-hashes-after.txt`）。

## S-655 生产读回（已验证）

- 2.0.45 安装时，2.0.44 的旧 `night_worker`（PID 87372，批 2）还在跑；`app.log`
  00:48:50 `编译信号监视线程已启动`，它不会重复拉 night_run（lockdir 仍在）。
- 旧进程 00:50:18 完成第 2 批 50 篇并转入补知识页，直到 00:56 左右退出；其间旧代码
  读数仍是 `compiled=107, backlog=180, total=287`。
- **新进程 PID 4447，00:57:06 启动**（用磁盘上的 2.0.45 `night_worker.py`）。新批
  重算 backlog 后读回：
  - 00:57:26 `compiled=110 backlog=127 total=237`
  - 00:57:46 `compiled=113 backlog=124 total=237`
  - 00:58:10 `compiled=115 backlog=122 total=237`
  同时 `compiled` +5、`backlog` −5，**total 稳定在 237**；`night.log` 00:58:09
  `[8/50] ✓ ...`。S-655 修复生效（`auto-compile-after-upgrade.txt`）。
- 另：night_worker 补知识页时日志重复出现 `知识页解析失败 ... No module named
  'markitdown'`，但随即走 `doc_pipeline.convert_to_md(..., allow_ocr=True)` 兜底，
  `系统数据/knowledge_pages` 已有 55 个文件、00:52 仍有新页写入；这是无害的 INFO
  噪音（与 S-631 的 fast_compile read_text 同因），本轮未改，留观察。

## 边界

- 无 UI 改动，未重跑全页 UI 审计；无 Windows 实机/安装包（A-10 未关）；S-653、S-646、
  S-647 等未修项仍登记在台账。未改 NAS/Hnas；自动编译继续按用户既有 enable_night 设置运行。
