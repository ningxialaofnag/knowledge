# 知识中枢 2.0.56 发布与本机升级证据（S-676）

日期：2026-12-27 04:30–04:50（Asia/Shanghai）。基线 2.0.55（`f335f8e7f`，tag `v2.0.55`）。

## 本版内容

- **S-676（高，Windows 自动升级 GBK 解码；Windows 11 实机复现）**：
  2.0.54→2.0.55 的官方 `apply`（operation `20261227-043036-e92972`）下载、解压、
  pycheck、替换程序文件均成功，但在 restarting 阶段失败并回滚；`update.log` 报
  `UnicodeDecodeError: 'gbk' codec can't decode byte 0xac`，回滚重启也因同一错误失败。
  根因：`deploy/self_update._run()` 的 `subprocess.run(text=True)` 未指定 encoding，
  中文 Windows 按 locale(GBK) 解码 `windows/kbctl.py restart` 的 UTF-8 中文输出；
  `_base_env()` 未设 `PYTHONUTF8`，`update_engine.py`/self_update 的其余 `text=True`
  调用有同类风险。
  修法：`_base_env()` 设 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`；两文件共 8 处
  `text=True` subprocess 调用加 `encoding='utf-8', errors='replace'`；新增
  `kb-next/tests/product/test_windows_update_encoding_s676.py` 3 条回归。
- 2.0.55 的卸载器输出 UTF-8（S-675）与 2.0.54 的 Windows 登录启动/卸载器/首装
  S-671–S-674 修复全部保留。

## 代码提交

- `b7dfe8d0f` S-676（self_update/update_engine UTF-8）
- `f55c62837` 版本/说明升至 2.0.56
- `392816a37` 重建 2.0.56 通用 macOS 壳
- 本发布提交：`（提交后写回）`

## 工程验证

- Windows 相关 `test_windows_*.py`：**86 passed**（5.56s，
  `docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions-2.0.56.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s676`）：
  **1590 passed + 180 passed**（60.86s + 1.70s；rc=0，
  `docs/evidence/audit-20261227/full-check-s676-raw.log`）。
- `kb_ver.sh --check` ✓ 2.0.56；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.56_all.fpk` | 87,627,972 | `acb9e4410a591055b279818f926608f509254471948d67e2a0feb139b96188c8` |
| `知识中枢-2.0.56-macOS.dmg` | 52,094,716 | `3580588e7ceba234dc00e8bf3bb963661e7e06db52dbf4f26fe3aeeaa1e71b7d` |
| `知识中枢-2.0.56-Windows-x64.zip` | 93,402,212 | `d33d1af2237d5dbf8be971a9c49edc742ecaa0727df1460c70c46acd75699cfd` |

- KBShell：410,192 B，SHA-256
  `b304c650ce50a40279c3468f5e64b3381a2d2bd3f9c98bae60370c853916b9b6`。
- 三包由 `392816a37` 源码树构建；构建日志 `build-fpk.log`、`build-dmg.log`、
  `build-windows-zip.log`。

## 双站发布、本机与 Windows 11 实机（待补）

待上传后补：GitHub/Gitee release ID、公网附件核对、本机官方自升级读回与壳哈希、
Windows 11 2.0.54→2.0.56 官方自动升级、卸载（runtime 删除、知识根保留）记录、清理结果。
A-10 仍未关闭（无 Windows 原生桌面壳；Windows 10/ARM64/32 位、OCR 等未验收）。

## 2.0.56 实际上传结果（后被 2.0.57 取代）

- 首轮 04:36:31 起，累计 983s：GitHub 发行版 **498835360** 的 DMG/FPK 成功、Windows
  zip 在 900s 后 HTTP 000；Gitee **1521842** 三附件全部成功并清理 v2.0.55；
  因 GitHub 少 zip，未清理 GitHub 旧版，下载页暂不一致。
- 分站重试 `--site github`（04:53:23 起 24s）：跳过已有 DMG/FPK，**Windows zip 上传
  成功**，清理 GitHub v2.0.55（498828539），下载页与 `--check-docs` ✓。
- 最终两站只留 v2.0.56 发行版、各三附件；本机未做 2.0.56 自升级（随后 Windows 11
  实机发现旧 worker 从 2.0.54/55 升级仍会按 GBK 解码新 kbctl，需发 2.0.57，S-677）。
