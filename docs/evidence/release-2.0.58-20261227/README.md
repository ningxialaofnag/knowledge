# 知识中枢 2.0.58 发布与本机升级证据（S-678）

日期：2026-12-27 05:00–05:20（Asia/Shanghai）。基线 2.0.57（`2a68aa45d`，tag `v2.0.57`）。

## 本版内容

- **S-678（高，Windows 升级端口误用 mac 环境；Windows 11 实机复现）**：
  2.0.54→2.0.57 官方 `apply`（operation `20261227-045958-9e6d9d`）下载、解压、
  pycheck、替换程序文件成功，restarting 仍失败并回滚：`kbctl` 报「四个本地端口不能
  相同：{'http': 8765, 'legacy': 8770, 'api': 8771, 'agent': 8771}」。根因：Windows
  全仓 zip 含 `mac/kbctl` 与 `mac/env.mac.sh`，旧 `self_update._restart_env()` 的
  `_is_mac_base()` 误判 macOS，把 `RAG_API_PORT` 设为 `verify_url` 端口 8770+1=8771，
  覆盖 8766 并与 agent 8771 冲突；旧 worker 无法被新包自身替换。
  修法：`_restart_env()` 在 `os.name=='nt'` 时返回 None；`windows/kbctl.py` 对旧
  worker 传入的 `RAG_API_PORT==agent` 冲突值回退默认 API 端口 8766（其它真正冲突仍
  报错）；新增 `test_windows_update_ports_s678.py` 2 条回归。
- 2.0.57 的旧 worker GBK 兼容（S-677）、2.0.56 的 UTF-8 子进程修复（S-676），以及
  2.0.54–2.0.55 的 Windows 登录启动/卸载器/首装修复全部保留。

## 代码提交

- `50ebe4fe8` S-678
- `90718af8a` 版本/说明升至 2.0.58
- `a5dd6a47f` 重建 2.0.58 通用 macOS 壳
- 本发布提交：`（提交后写回）`

## 工程验证

- Windows 相关 `test_windows_*.py`：**89 passed**（6.03s，
  `docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions-2.0.58.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s678`）：
  **1593 passed + 180 passed**（61.69s + 1.70s；rc=0，
  `docs/evidence/audit-20261227/full-check-s678-raw.log`）。
- `kb_ver.sh --check` ✓ 2.0.58；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.58_all.fpk` | 87,631,880 | `4593151de0a86a0d084dc457cb4a9ea6d7d1ef283779dbfc315be1d3ef15d707` |
| `知识中枢-2.0.58-macOS.dmg` | 52,093,289 | `04cfab0fff85d0dce696c9a35f9509a930627aa59341188f9bbcc952d4afaff8` |
| `知识中枢-2.0.58-Windows-x64.zip` | 93,442,361 | `a5b087d22b2e876ee9add933bd51fb805fb97f771c469d0ac958b5a461b16ca7` |

- KBShell：410,192 B，SHA-256
  `2de28aa92f440e277fcd5d95695bd72efa4c60dfa395ebc85c8791457a4757b8`。
- 三包由 `a5dd6a47f` 源码树构建；构建日志 `build-fpk.log`、`build-dmg.log`、
  `build-windows-zip.log`。

## 双站发布、本机与 Windows 11 实机（待补）

待上传后补：GitHub/Gitee release ID、公网附件核对、本机官方自升级读回与壳哈希、
Windows 11 2.0.54→2.0.58 官方自动升级（含旧 worker 引导 + 旧端口 env）、卸载记录、
清理结果。A-10 仍未关闭（无 Windows 原生桌面壳；Windows 10/ARM64/32 位、OCR 等未验收）。


## 2.0.58 实际上传与 Windows 11 升级结果（后被 2.0.59 取代）

- Gitee `--site gitee`（05:05:38 起 46s）成功；GitHub `--site github`（05:06:25 起
  67s）成功，各三附件、清理 2.0.57 旧发行版，下载页一致。
- **Windows 11 实机官方升级 2.0.54→2.0.58 成功**：operation state=done，
  version=2.0.58、commit `582de2c401be`，`/api/about`=2.0.58、`/api/health` ok、
  `/` HTTP 200、四服务健康；update-wait-2.0.58.txt / update-status-wait-2.0.58.jsonl
  记录旧 worker→新 kbctl 兼容（S-677/S-678）与 UTF-8 子进程（S-676）全部生效。
- 随后在 2.0.58 上测试卸载发现退出后清理 cmd 卡住（S-679），立即发 2.0.59；2.0.58
  由 2.0.59 清理。A-10 仍未关闭。
