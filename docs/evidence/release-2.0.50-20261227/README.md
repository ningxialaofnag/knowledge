# 知识中枢 2.0.50 发布与本机升级证据（S-661）

日期：2026-12-27 02:10–02:27（Asia/Shanghai）；基线 2.0.49（`fd2d89170`）。
代码修复提交 `034461b82`（S-661）；版本/文档/壳提交 `ae71171b8`；tag `v2.0.50`
（annotated tag 对象 `86a3d467aedb4d630e5f77c2fcfb50368d78428d`，peeled `ae71171b8`）。
台账 S-661，上一版证据见 `docs/evidence/release-2.0.49-20261227/`。

## 本轮修法

- **S-661（高，Windows，代码层）**：新增 `windows/kbctl.py` 作为 Windows 本地服务入口：
  `start|stop|restart|status|logs` 管理旧站 `app.py`、检索 `api_server.py`、新产品
  `kb-next/main.py` 与混合网关 `kb-next/gateway/kb_gateway.py` 四个本地进程。
  - 读取现有知识根指针（环境变量 > 应用级指针 > 程序目录指针）；复用
    `storage_root.env_for()` 派生所有路径；知识根已配置但不存在/不可写时拒绝启动，
    不创建缺失根、不回落写程序目录。
  - 端口默认与 mac 版一致：网关 8765、旧站 8770、检索 API 8766、新产品 8771；
    支持 `KB_HTTP_PORT` 等覆盖，非法/重复端口启动前报错。
  - Python 选择工作区/运行时 `Scripts/python.exe`，否则当前解释器；服务输出写
    `<知识根>/日志` 或 `logs/`；清除本机代理；用 `rag_utils.detached_process_kwargs()`
    脱离控制台；`/health` 判就绪；pid 文件 + 端口归属 + 命令行核对脚本后才停止。
- `deploy/self_update.py::_restart_cmd()` 在 `os.name == 'nt'` 时优先返回
  `[sys.executable, windows/kbctl.py, 'restart']`，且该分支放在 `_is_mac_base` 之前：
  Windows 源码树即使带 `mac/kbctl` 也不会误判成 macOS 去调 bash；缺控制器时报明确错误。
- 新增 `kb-next/tests/product/test_windows_kbctl_s661.py` **9** 条回归。

## 测试与门禁

- S-661 定向：`test_windows_kbctl_s661.py` **9 passed**（含四个假本地服务真实子进程完成
  start → healthy → status → stop；脱离控制台参数且无 shell；知识根缺失不建空目录；
  Windows 重启分支在带 mac 文件的树上仍选 `windows/kbctl.py`）。
- `tests.test_self_update` **5 passed**（18.0s）；新代码 ruff/`py_compile` 通过。
- 完整 `kb-next/scripts/check.sh`：**1543 passed + 180 passed**（61.37s + 2.56s；
  hv 68s，峰值 0.85GB，rc=0），日志 `docs/evidence/audit-20261227/full-check-s661.log`。
  较 2.0.49 的 1534+180 增加 S-661 的 9 条，无删除/跳过既有测试。
- `./scripts/kb_ver.sh --check` 2.0.50；`git diff --check` 无输出；`kb_release.py`
  末行“下载页与发行版一致（最新 2.0.50）”。

## 发布物

- FPK：`kb-agent_2.0.50_all.fpk`，**87,603,190 B**，SHA-256
  `fdf3497e7699e0371e38555c277f627fcb1349e5a357852739468b3eee1bc141`。
- DMG：`知识中枢-2.0.50-macOS.dmg`，**52,376,823 B**，SHA-256
  `58889b671af0c7dc8c38df8789b4fc37789d1e73051c5842ffc830e5b6e33808`。
- KBShell：**410,192 B**，SHA-256
  `5ca3f7c7231c5e772b4bc035e8e864178082b411d33e654b4ee44e3df60ed53c`；
  app 可执行文件、Support/mac/KBShell、仓库 `mac/KBShell` 三处一致。
- GitHub release **498722112**（v2.0.50）附件
  `kb-agent_2.0.50_all.fpk` 87,603,190 B、`KnowledgeHub-2.0.50-macOS.dmg` 52,376,823 B；
  Gitee release **1521610**（v2.0.50）有 FPK、DMG 和两个源码包，HEAD Content-Length
  与本地一致（`remote-release-verify.txt`）。两站均只剩 v2.0.50 发行版，旧 v2.0.49
  发行版由发布脚本清理，旧 tag v2.0.49 已从本地/Gitee/GitHub 删除（`delete-old-tags.log`）。
- 下载页由脚本重生成并提交 `7400fa081`；证据/HANDOFF 收口提交在当前两站 main 顶端，
  tag 仍指向发布提交 `ae71171b8`。`docs/下载.md` 已在本地与远端一致。

## 本机官方自升级

- 升级前 `/api/about` = 2.0.49 / `3954689c4d2f574feb3b396b40563e780f4e3d43`，
  `/api/health` ok（`pre-about.json`、`pre-health.json`、`pre-update-status.json`）。
- 检查更新得到 latest 2.0.50 / `ae71171b80f6197f26c742ceb36f388f94cb55c3` /
  `can_apply=true`（`update-available.json`）。
- `POST /api/update/apply {"confirm":true}` → 操作 **`20261227-022520-33c138`**，
  从 2.0.49 到 2.0.50，`state=done`；`update-status-wait.json` 记录完成状态。
- 升级后 `/api/about` = **2.0.50 / `ae71171b80f6197f26c742ceb36f388f94cb55c3`**；
  `/api/health` = ok / 2.0.50；更新检查 `up_to_date`、`can_apply=false`
  （`post-about.json`、`post-health.json`、`post-update-status.json`）。
- 安装副本 `windows/kbctl.py`、`deploy/self_update.py`、`config.py` 与主线 SHA-256
  一致；三处壳均为 `5ca3f7c7…`（`installed-hashes-after.txt`）。
- 升级后 `/api/ingest/progress` compile = **237/237、backlog 0、100%**，docs =
  completed 237 / pending 0 / failed 0；`/api/stats` 1443 节点 / 6354 边 / 239 文档 /
  299 知识页（`post-ingest-progress.json`、`post-stats.json`）。

## 清理

- dist 只保留 `kb-agent_2.0.50_all.fpk`、`知识中枢-2.0.50-macOS.dmg` 与 `用户手册.pdf`；
  已删 2.0.48/2.0.49 四个旧包。
- `deploy/.build`、`mac/installer/.build` 已清；知识根 `系统数据/update/backups` 清空
  （上次 2.0.49 与本次 2.0.50 的升级备份均已由本次清理）。

## 边界

- **A-10 Windows 仍未关闭**：没有 Windows 安装包、桌面壳、安装器，也没有 Windows 实机；
  本版只交付源码/已装运行时上的 Windows 本地服务入口与自升级重启分支。安装包模式识别
  （非 Git/非 macOS archive 的判断）仍需 Windows 安装器落地后接入。
- NAS / Hnas 未动；本轮无 UI 改动，未重跑全页 UI 审计，沿用 2.0.42/2.0.43 的 quick UI
  基线。工程验证不代表用户个人签收。
