# 知识中枢 2.0.59 发布与本机升级证据（S-679）

日期：2026-12-27 05:10–05:30（Asia/Shanghai）。基线 2.0.58（`582de2c40`，tag `v2.0.58`）。

## 本版内容

- **S-679（高，Windows 卸载器退出后清理批处理卡住；Windows 11 实机复现）**：
  2.0.58 的 `windows\卸载知识中枢.cmd --yes` 输出「已安排退出后删除 runtime」后，
  8 秒、90 秒后 runtime 仍在；`--remove-program` 的清理 cmd（PID 812）90 秒后仍
  运行、`C:\kbinst\kbapp` 未删；手动 `rmdir` 即时成功。
  根因：退出后清理的 .cmd 用 `tasklist /FI "PID eq <pid>" | find <pid>` 轮询父进程，
  该循环在 Windows 11 父进程退出后不结束，后面的 rmdir 永远到不了。
  修法：`cleanup_batch_text()` 去掉 tasklist/标签/变量循环；固定 `ping` 等约 3 秒后，
  对每个目标线性做 4 次 `if exist ... rmdir /s /q`（每次约 1 秒）；仍保持先删深目录、
  自删临时 cmd。`test_windows_uninstall_s670.py` 的清理契约同步更新（10 条）。
- 2.0.58 的 Windows 升级端口修复（S-678）、2.0.57/2.0.56 的旧 worker 兼容
  （S-677/S-676）与 2.0.54–2.0.55 的登录启动/卸载器/首装修复全部保留。

## 代码提交

- `a7f937e58` S-679
- `af4d67430` 版本/说明升至 2.0.59
- `eaaef2fc1` 重建 2.0.59 通用 macOS 壳
- 本发布提交：`（提交后写回）`

## 工程验证

- Windows 相关 `test_windows_*.py`：**89 passed**（8.00s，
  `docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions-2.0.59.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s679`）：
  **1593 passed + 180 passed**（65.88s + 1.98s；rc=0，
  `docs/evidence/audit-20261227/full-check-s679-raw.log`）。
- **Windows 11 实机**：
  - 2.0.58 正式包完成官方升级 **2.0.54→2.0.58**：operation state=done，
    version=2.0.58、commit `582de2c401be`，`/api/about`=2.0.58、`/api/health` ok、
    `/` HTTP 200、kbctl status 四服务正常（`windows-vm-test-20261227/update-wait-2.0.58.txt`、
    `update-status-wait-2.0.58.jsonl`、`api-about-2.0.58.json`、`kbctl-status-2.0.58.txt`）。
  - 2.0.58 上官方卸载默认删 runtime 与 `--remove-program` 都卡住（S-679），见
    `uninstall-default.txt`、`uninstall-remove-program.txt`、`uninstall-keep-runtime.txt`；
    手动 `rmdir runtime` 成功（仅作为根因验证，不计为卸载通过）。
  - 将修复后的 `uninstall.py` 覆盖到 2.0.58 剩余程序目录实机重测：
    `卸载知识中枢.cmd --yes --remove-program` 15 秒内 `APP_DIR_REMOVED`，
    `C:\kb-root\日志\update.log` 与知识根指针仍在
    （`uninstall-remove-program-fixed.txt`）。
- `kb_ver.sh --check` ✓ 2.0.59；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.59_all.fpk` | 87,633,890 | `35a70eccaf7e13505b7893e1689a0a2f9b2f637b9ea99b06126f312b22b2edf5` |
| `知识中枢-2.0.59-macOS.dmg` | 53,537,574 | `9eeb3840e40a68cf87ea0c66665addf685dc15b8b860d02f4bf55624418ff36c` |
| `知识中枢-2.0.59-Windows-x64.zip` | 93,472,124 | `73b655f9cfcfc498c92c5d91e04847db5bdf721fb1d9d6ec96c9a561be82b6a7` |

- KBShell：410,192 B，SHA-256
  `06ed8a46c84069bb1456b034a254386dd13d647ed73bb2c891da8b99cbfd10c3`。
- 三包由 `eaaef2fc1` 源码树构建；构建日志 `build-fpk.log`、`build-dmg.log`、
  `build-windows-zip.log`。

## 双站发布与本机升级（待补）

待上传后补：GitHub/Gitee release ID、公网附件核对、本机官方自升级读回与壳哈希、
清理结果。Windows 11 最终 2.0.59 包未再次从零安装；S-679 用与 release 相同的
`uninstall.py` 在 2.0.58 实机目录上重测通过，2.0.58 官方升级链路已实机验证。
A-10 仍未关闭（无 Windows 原生桌面壳；Windows 10/ARM64/32 位、OCR 等未验收）。

## 2.0.59 实际上传、本机自升级与清理

- **双站上传**：Gitee `--site gitee`（05:16:50 起 49s，hv `kb-release-2059-gitee`）：
  发行版 **1521872**，三附件齐全，清理 v2.0.58（1521858）；因 GitHub 未发完，下载页
  暂不一致。GitHub `--site github`（05:17:41 起 61s，hv `kb-release-2059-github`）：
  发行版 **498868972**，三附件齐全，清理 v2.0.58（498859739）；下载页与 `--check-docs`
  ✓。两站当前只留 v2.0.59；日志 `release-upload-gitee.log`、`release-upload-github.log`。
- **本机官方自升级**：从 **2.0.53 / `78b08de41`**（`pre-about.json`）检查更新得到
  latest 2.0.59 / `can_apply=true`（`update-check-response.json`）；`POST
  /api/update/apply {"confirm":true}` 的操作状态 queued→fetching→checking→updating→
  restarting→**done**，`05:20:03`「已升级到 2.0.59」（`apply-response.json`、
  `update-wait.txt`）。升级后 `/api/about` = **2.0.59 / `7d1a5751f041b94c2a9ea178a05af5ae549587db`**，
  `/api/health` status=ok/version=2.0.59，`/api/update/status` current=latest=2.0.59/
  can_apply=false（`post-about.json`、`post-health.json`、`post-update-status.json`）。
- **本机安装副本核对**：`config.py`、`windows/setup.py`、`windows/kbctl.py`、
  `windows/autostart.py`、`windows/console.py`、`windows/uninstall.py`、
  `update_engine.py`、`deploy/self_update.py` 与主线逐字节 SHA-256 一致
  （`installed-hashes-check.txt`）；KBShell 三处（仓库、安装副本、`/Applications`）均
  `06ed8a46…`（`kbshell-hashes.txt`）。升级后 `/api/stats` nodes=1443 / edges=6354 /
  docs=239 / kpages=299 / compiled=237（`post-stats.json`），与升级前一致。
- **清理**：`dist/` 只留 2.0.59 三包（及 Windows `.sha256`）与 `用户手册.pdf`；
  `deploy/.build`（3373 文件）、`mac/installer/.build`（8 文件）与知识根
  `系统数据/update/backups/20261227-051853-1bfa74`（7790 文件、167M）已删。
- **Windows 11 实机**：2.0.58 官方升级 2.0.54→2.0.58 已成功（见 2.0.58 证据），
  `--remove-program` 用与 2.0.59 相同的 uninstall.py 重测通过（15 秒内程序目录删除，
  知识根日志与指针保留）。2.0.59 没有重新从零安装；Windows 11 实机仍为 SYSTEM、
  非交互桌面。**A-10 未关闭**：无 Windows 原生桌面壳，Windows 10/ARM64/32 位、OCR 等
  未验收；测试后已删除 VM 的 `C:\kbinst`、`C:\kb-old53-check`、`C:\kb-root` 和临时
  测试用户/文件，并恢复自动共享摄像头/蓝牙设置（config.pvs 中均已为 on）；关闭 VM 已发出，但测试结束时 Parallels 状态仍为 stopping（prl_vm_app 未回收），已在 Windows 实机说明记录。
