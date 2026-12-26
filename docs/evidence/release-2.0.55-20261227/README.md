# 知识中枢 2.0.55 发布与本机升级证据（S-675）

日期：2026-12-27 04:20–04:40（Asia/Shanghai）。基线 2.0.54（`b72aeb3cc`，tag `v2.0.54`）。

## 本版内容

- **S-675（低，Windows 卸载器输出；Windows 11 实机发现）**：`uninstall.py --yes
  --keep-runtime` 功能成功，但停止四服务的输出显示「ֹͣ gateway」等乱码。
  根因是 `uninstall.stop_services` 以 `python -c` 导入 `windows.kbctl` 直接调用
  `kbctl.stop()`，没经过 `kbctl.main()` 的 `use_utf8_stdio()`；子进程 stdout 用 GBK，
  父进程按 UTF-8 解码。修法：`uninstall._stop_services_code()` 开头导入并调用
  `use_utf8_stdio()`；`test_windows_uninstall_s670.py` 增 1 条契约测试（10 条）。
- 2.0.54 首次提供的 Windows 登录启动（S-669）、卸载器（S-670）、UTF-8 输出（S-671）、
  ONNX Runtime 预检（S-673）、编码自检（S-672）与 autostart sys.path（S-674）全部保留。

## 代码提交

- `8d3f798f0` S-675（uninstall 停止服务输出 UTF-8）
- `2c1b10826` 版本/说明升至 2.0.55
- `f448bc80d` 重建 2.0.55 通用 macOS 壳
- 本发布提交：`（提交后写回）`

## 工程验证

- Windows 相关 `test_windows_*.py`：**83 passed**（4.96s，
  `docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions-2.0.55.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s675`）：
  **1587 passed + 180 passed**（60.23s + 2.35s；rc=0，
  `docs/evidence/audit-20261227/full-check-s675-raw.log`）。
- `kb_ver.sh --check` ✓ 2.0.55；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.55_all.fpk` | 87,627,930 | `f398495db62eecacfa7d7484c54cbe5c85e1ff18fcba3474488c17ec4d5181ed` |
| `知识中枢-2.0.55-macOS.dmg` | 53,526,019 | `4e51b289792e2e4f8efdd6096231e35d1f72fa52b8b4f5a78afdf69b3855daf1` |
| `知识中枢-2.0.55-Windows-x64.zip` | 93,379,999 | `9310cb7321dab2a159ac43bc2efd8f35249ca8260a01655d18357e218b3c01c7` |

- KBShell：410,192 B，SHA-256
  `468327f96b74e2049d7462bd326a063d65f217fa83e3b5158222f244c8eb8806`。
- 三包由 `f448bc80d` 源码树构建；构建日志 `build-fpk.log`、`build-dmg.log`、
  `build-windows-zip.log`。

## 双站发布、本机与 Windows 11 实机（待补）

待上传后补：GitHub/Gitee release ID、公网附件核对、本机官方自升级读回与壳哈希、
Windows 11 2.0.54→2.0.55 官方自动升级、卸载（runtime 删除、知识根保留）记录、清理结果。
A-10 仍未关闭（无 Windows 原生桌面壳；Windows 10/ARM64/32 位、OCR 等未验收）。

## 2.0.55 实际上传结果（后被 2.0.56 取代）

- 首轮 04:28:31 在 GitHub/Gitee 建版均返回 HTTP 0/空（3s）；第二次 `hv kb-release-2055`
  04:28:38 起用 103s 成功：GitHub 发行版 **498828539**、Gitee **1521822**，各三附件
  上传并通过；清理 2.0.54 两个旧发行版；下载页/`--check-docs` ✓。日志：
  `release-upload.log`（子进程）、`release-upload-hv.txt`（hv 账单）。
- 未在本机做 2.0.55 官方自升级：随后 Windows 11 实机发现 2.0.54→2.0.55 官方 apply
  在 restarting 因 GBK 解码失败（S-676），立即发 2.0.56；2.0.55 由 2.0.56 清理。
