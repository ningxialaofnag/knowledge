# 知识中枢 2.0.0 本机安装与公开发行验收

- 时间：2026-12-25（Asia/Shanghai）
- 来源：NAS 生产分支 `personal-1.6.6` = `2a65324bbbb8d2b4a2aa704350d15b609fd9d4eb`（2.0.0）
- 主线合并：`fab32df2`（合入 NAS 122 个提交；版本元数据冲突取 2.0.0）
- 公开发行标签：`v2.0.0` = `ea211e2bdc08fd5ae7c8a70ace23fa614e5f5a71`
- 注意：NAS `master` 当时仍为 `1ef995ec`（1.6.6），2.0.0 在 `personal-1.6.6`；NAS 生产未改动。

## 1. 验证与文档

- `kb-next/scripts/check.sh`：**1185 passed + 103 passed，EXIT=0**（`kb-next-check.txt`）。
- 根仓 `update_engine` 9 / `archive_update` 6 / `self_update` 3 = 18 tests OK；`requirements_closure` **95/0**；`test_number_consistency.py` 与 `test_audit_1212.py` 均 PASS；`tools/pycheck.py` **296 文件 OK**；`kb_ver.sh --check` 与 `check_release_integrity.sh "$PWD" source` 通过（统一 2.0.0，`root-checks.txt`）。
- 隔离 2.0.0 演示实例（`kb-next-dev`，5 篇测试文档与演示数据，未使用生产数据）：按 2.0 新用户壳 DOM 更新 `tools/ui/capture_release_screenshots.py`，重截 **33 张**截图，`desktop page errors: []`（`screenshot-capture.txt`）。演示实例已停，演示目录已清理。
- 文档：README / README.en / 文档中心 / FAQ / 安装说明 / 用户手册 / 说明书 / 技术架构 / 下载页全部更新为 2.0.0；图册 `docs/界面一览-2.0.0.md`。PDF/DOCX 重新生成（用户手册 18 页、说明书 9 页、技术架构 4 页）；本地链接与截图引用 0 缺失。

## 2. 最终安装包（从 tag `v2.0.0` = `ea211e2b` 构建）

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| `dist/kb-agent_2.0.0_all.fpk` | 87,392,412 | `5f2abe5b3b0bef13d0cd5b9ccf8f095476957e57f69139c1e52d80e8cbb12778` |
| `dist/知识中枢-2.0.0-macOS.dmg` | 58,691,842 | `6bd97fa32e7f4da21ce9a6265aa719f0a951319261b16cad7451b33cd783e25f` |

- FPK：`./deploy/build_fpk.sh` rc=0；manifest version=2.0.0、service_port=8765；载荷 3,264 文件，含嵌入模型（91M）与内置手册（2.6M）。
- DMG：`./mac/installer/build.sh` rc=0；`hdiutil verify` checksum VALID；x86_64+arm64 通用安装器签名自检通过；payload 68M / 1,858 个 `.py`。
- 打包排除 `docs/evidence`、`docs/design`、`kb-next-dev` 与测试缓存，避免内部证据与演示数据进入发行包（首轮未排除时 FPK 130M，会超过 Gitee 单文件上限）。
- 大小与哈希见 `sha256.txt`，完整构建日志 `fpk-build.txt` / `dmg-build.txt`。

## 3. 本机最终 DMG 实装

- 挂载最终 DMG，用原生安装器展开到本机；`.kb-release.json` = `version 2.0.0 / tag v2.0.0 / commit ea211e2b…`，`~/Applications/知识中枢.app` Info=2.0.0。
- 关闭安装器、卸载 DMG 后重开已安装 App；8765/8766/8767/8768 均在监听，8765/8767 `/api/version`、8768 `/api/product/status` 均报 2.0.0，`/api/about`、`/llms.txt` 与 `/api/v1/system/info` 一致。见 `verify.txt`。
- 真实 Chromium（1440×1000）：概览、文档管理、知识图谱、设置、写作 5 个关键入口 HTTP 200，console error 0、pageerror 0、HTTP 4xx/5xx 0；写作页技能选择器可见并列出 24 个选项。见 `browser-smoke.json`、`dashboard-installed.jpg`。
- 本机复用既有 Python/虚拟环境/模型，不是空白 Mac 全新安装；本机未做真实 WPS 云同步、真实模型成稿、真实外部渠道入站验收。

## 4. 公开发行

- `git push gitee sync-055:main` + `git push gitee v2.0.0`；`./scripts/kb_gh_push.sh`（ssh over 443）推送 main 与 tag；发布时两站 main = `ea211e2b…`。
- `python3 scripts/kb_release.py` rc=0（`release.txt`）：GitHub `v2.0.0` id=`496885374`（两附件 uploaded，digest 与本地一致）；Gitee `v2.0.0` id=`1510911`（两附件大小与本地一致）。两站旧 `v1.6.6` 发行版已清理（GitHub id=`494064134`、Gitee id=`1499182`），Git 标签与历史保留。
- 4 个公开下载链接全部 HTTP 200，Content-Length 与本地字节数一致（`remote-url-check.txt`）；`remote-release-check.json` 记录两站当前只保留 `v2.0.0`。
- `docs/下载.md` 自动区已由脚本重新生成为 2.0.0（83 MB / 56 MB）；`kb_download_page.py --check` 与 `kb_release.py --check-docs` 通过。
