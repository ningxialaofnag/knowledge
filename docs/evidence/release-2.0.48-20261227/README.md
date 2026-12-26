# 知识中枢 2.0.48 发布与本机升级证据（S-656）

日期：2026-12-27 01:35–01:52（Asia/Shanghai）；基线 2.0.47（`14b8b48cb`）。
发布提交 `f308e52ac7b638e00ad5cb4579cdf76e079a7dba`，tag `v2.0.48`。
台账 S-656；上一版证据见 `docs/evidence/release-2.0.47-20261227/`。

## 现象与根因

- **S-656（Windows，中）**：2.0.47 的 S-653 只消费上传产生的 `.compile_kick`；Windows
  没有 `night_run.sh`/cron，如果已有文档积压、夜间没有新上传，仍不会自动编译。
  `app.py::_compile_kick_loop()` 仅在 marker 存在时调用 `windows_compile_kick_once()`。

## 修法

- 新增 `upload_handler.windows_compile_tick()`：app 的编译信号线程在 Windows 每轮调用；
  已有 marker 时照常消费；没有 marker、`enable_night` 打开、当前在设置窗口内，且
  `night_state.json` 有积压或无状态时，自动写 `night-schedule` 信号并以
  `sys.executable` 运行 `night_worker.py`；白天、关闭开关、`backlog=0` 不自动启动；
  上传信号优先；批次沿用 `schedule.doc_batch`。
- POSIX 分支不变（marker + night_run 锁检查 + bash）。版本全源升 2.0.48，CHANGELOG、
  README、README.en、docs/README、用户手册、说明书、技术架构、macOS / 飞牛 NAS 安装说明
  对齐；重建通用壳并构建 FPK/DMG。无 UI 改动，未重跑全页 UI 审计。

## 测试与门禁

- 新增 `kb-next/tests/product/test_windows_night_schedule_s656.py` 4 条；旧代码临时 worktree
  `4 failed` → 修后 `4 passed`（`docs/evidence/audit-20261227/s656-before.log`）。
- 连同 S-646/S-647/S-649–S-654 相邻 Windows 回归 21 passed。
- 全量 `kb-next/scripts/check.sh` 等价命令：**1525 passed, 21 warnings** +
  **180 passed, 7 warnings**；`kb-check-2048-final` 用时 60.8s+3.6s / 峰值 0.81GB / rc=0
  （`full-check.log`）。
- `./scripts/kb_ver.sh --check` 2.0.48；`bash deploy/check_release_integrity.sh . source` OK；
  `scripts/secret_scan.sh` 阻断 0 / 提示 2；`git diff --check` 无输出。

## 发布物

- 版本 `2.0.48`，发布提交 `f308e52ac7b638e00ad5cb4579cdf76e079a7dba`，tag `v2.0.48`
  （`dd1cc2280` 代码+版本、`e1dbe3fa1` 通用壳重建）。
- FPK：`kb-agent_2.0.48_all.fpk`，**87,591,849 B**，SHA-256
  `f80c7f55640ef902a9a42d109b82262b27f5229ef297c8d4fb99306e3dc86517`。
- DMG：`知识中枢-2.0.48-macOS.dmg`，**53,107,948 B**，SHA-256
  `db1bfabf63ecf9528b264d32f02068b4ab7e09507989e0b6358c608eef53b312`。
- KBShell：**410,192 B**，SHA-256
  `deb0dddd6b1d4c1bdbbfa9195175e25a1e1aae8b905c1e7bfba8d7e0350e9878`；
  升级后 app 可执行文件、Support/mac/KBShell、仓库 mac/KBShell 三处一致。
- GitHub release **498682070**（v2.0.48）附件 `kb-agent_2.0.48_all.fpk` 87,591,849 B、
  `KnowledgeHub-2.0.48-macOS.dmg` 53,107,948 B；Gitee release **1521497**（v2.0.48）
  有两个产品包和两个源码包。两站列表均只有 v2.0.48；旧 v2.0.47 发行版已清；两站及
  本地旧 tag v2.0.47 已删（`remote-release-verify.txt`、`push-and-tag-replace.log`）。
- **Gitee 首次上传超时**：`upload-attempt1.log` 显示 FPK 最终上传成功，但随后的列表
  核对在 700s 后失败（当时 API 暂不可用）并保留旧发行版；01:49:47 重跑 `kb_release.py`，
  已有附件全部跳过、12 秒内核对 Gitee/GitHub 成功并更新 `docs/下载.md`（`upload.log`、
  `upload.hv.txt`）。重跑后 `--check-docs` ✓。
- 下载页由 `scripts/kb_download_page.py` 重生成；`kb_release.py --check-docs` ✓。

## 本机官方自升级

- 升级前 `/api/about` = 2.0.47 / `610df4ccb`（`pre-about.json`）；health ok。
- POST `/api/update/check` 等 1 次可用后返回最新 v2.0.48、can_apply=true、mode=archive；
  POST `/api/update/apply` `{confirm:true}` → 操作 **`20261227-015018-1aa41a`**，
  from 2.0.47 / target 2.0.48（`apply-response.json`、`update-status-wait.json`）。
- `/api/about` = 2.0.48 / `f308e52ac7b638e00ad5cb4579cdf76e079a7dba`
  （`post-about.json`）；`/api/health` = ok / 2.0.48（`post-health.json`）；
  update status state=`done`；再查更新 `up_to_date`、`can_apply=false`。
- 三处壳均为 `deb0dddd…`；安装运行副本 `upload_handler.py` 与源码 SHA-256 一致
  `b28417ef…`（含 `windows_compile_tick`）；`app.py` 一致 `64122ec7…`。
- 升级后 `/api/ingest/progress` 仍 **237/237、backlog 0、100%**；`night_run.sh` 与
  `app.py` watcher 在跑，worker 空闲（`night.log` 01:49:54 `[IDLE] 没有待编译的文档`）。
  本轮未手工发起批量编译。

## 边界

- **A-10 Windows 仍未关闭**：没有 Windows 安装包/桌面壳/安装器；没有 Windows 实机；
  `self_update._restart_cmd()` 的 Windows 重启入口、Box Windows 路径仍未验收，不宣称
  Windows 实机可用。
- 无上传时依赖 `night_state.json` 判断积压；该状态由 worker 写入，Windows 真机首次接触
  真实文档目录后仍需复核。
- NAS / Hnas 未动；本轮无 UI 改动，沿用 2.0.42/2.0.43 的 quick UI 审计基线。
