# 知识中枢 2.0.57 发布与本机升级证据（S-677）

日期：2026-12-27 04:50–05:10（Asia/Shanghai）。基线 2.0.56（`77ae9aec7`，tag `v2.0.56`）。

## 本版内容

- **S-677（高，Windows 旧升级 worker 引导兼容；Windows 11 实机发现）**：S-676 修的是
  2.0.56 自身的 worker；2.0.54/2.0.55 点击官方升级时仍运行旧 worker（旧
  `subprocess.run(text=True)` 无 encoding，按 GBK 解码）。新包替换后的
  `windows/kbctl.py` 即使已带 S-671 的 `use_utf8_stdio()`，旧 worker 仍解不了 UTF-8
  中文，会继续卡在 restarting。修法：`windows/console.py` 新增
  `use_compatible_stdio()`（保留当前编码、仅 errors='replace'），`kbctl.py` 的 main
  改用它；setup/autostart/uninstall 仍用 `use_utf8_stdio`。旧 worker（无 PYTHONUTF8，
  中文 Windows 的 GBK）得到可解字节；新 worker（`_base_env` 设 PYTHONUTF8=1）得到
  UTF-8。新增 1 条 GBK 兼容回归（S-671 测试文件 4 条）。
- 2.0.56 的 self_update/update_engine UTF-8 子进程修复（S-676），以及 2.0.54 的
  Windows 登录启动/卸载器/首装 S-669–S-674 与 2.0.55 的卸载器输出 S-675 全部保留。

## 代码提交

- `3e6e137f3` S-677（kbctl 双兼容输出）
- `77344406f` 版本/说明升至 2.0.57
- `bb20a3e66` 重建 2.0.57 通用 macOS 壳
- 本发布提交：`（提交后写回）`

## 工程验证

- Windows 相关 `test_windows_*.py`：**87 passed**（5.84s，
  `docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions-2.0.57.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s677`）：
  **1591 passed + 180 passed**（62.20s + 1.64s；rc=0，
  `docs/evidence/audit-20261227/full-check-s677-raw.log`）。
- `kb_ver.sh --check` ✓ 2.0.57；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.57_all.fpk` | 87,630,104 | `289d1d7757c29ca5bb668086d939435401191db58da43e1ee3f4cc89afeace47` |
| `知识中枢-2.0.57-macOS.dmg` | 51,993,352 | `0f41895f07e80b2dc167cee9d38159cb24cd7301e0899760bee5d6a3554bd892` |
| `知识中枢-2.0.57-Windows-x64.zip` | 93,417,746 | `f4e053b7260a60f0f46c610c4bcab032bd46893a11dffdb02615ed33acebfdf1` |

- KBShell：410,192 B，SHA-256
  `35ec48489d8515a0942f521e6f774b73b2659f0da26e8004e01a0743c233c061`。
- 三包由 `bb20a3e66` 源码树构建；构建日志 `build-fpk.log`、`build-dmg.log`、
  `build-windows-zip.log`。

## 双站发布、本机与 Windows 11 实机（待补）

待上传后补：GitHub/Gitee release ID、公网附件核对、本机官方自升级读回与壳哈希、
Windows 11 2.0.54→2.0.57 官方自动升级（含旧 worker 引导）、卸载（runtime 删除、
知识根保留）记录、清理结果。A-10 仍未关闭（无 Windows 原生桌面壳；Windows 10/ARM64/
32 位、OCR 等未验收）。

## 2.0.57 实际上传结果（后被 2.0.58 取代）

- Gitee `--site gitee`（04:57:50 起 49s，hv `kb-release-2057-gitee`）：
  发行版 **1521846**，三附件成功，清理 v2.0.56（1521842）；因 GitHub 尚未有 2.0.57，
  下载页暂不一致。
- GitHub `--site github`（04:58:41 起 61s，hv `kb-release-2057-github`）：发行版
  **498853396**，三附件成功，清理 v2.0.56（498835360）；下载页与 `--check-docs` ✓。
- Windows 11 实机 2.0.54→2.0.57 官方 apply：下载/预检/替换文件成功，restarting
  仍失败（S-678：旧 worker 把 mac 的 RAG_API_PORT=8771 传给 kbctl，与 agent 冲突），
  并回滚；因此马上发 2.0.58。日志 `windows-vm-test-20261227/update-wait-2.0.57.txt`、
  `update-status-wait-2.0.57.jsonl`。
