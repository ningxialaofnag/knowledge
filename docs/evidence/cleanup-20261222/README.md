# 本机清理记录（2026-12-22）

用户要求：更新 1.3 的同时，把 MacBook 上过时的本项目产物/拉下来的旧东西清干净，释放空间。本记录只列**明确可重建、或本次构建/运行生成的**内容；不列/不动个人资料与不确定归属的文件。

## 已删除（项目内）

- `dist/` 旧安装包：**57 个文件，约 3.03 GiB**（0.0.51～1.0.0 全部旧 fpk/dmg，只留下 1.0.1 用于过渡）；1.3.0 发布后删掉最后两个 1.0.1 旧包（`kb-agent_1.0.1_all.fpk` 90,322,322 + `知识中枢-1.0.1-macOS.dmg` 61,655,155 字节，约 145 MiB）。最终 `dist/` 只留 1.3.0 的 fpk、DMG 和生成 FPK 用的新版 `用户手册.pdf`。
- `deploy/.build/`：两次清理共约 **478 MiB**；`mac/installer/.build/`：**4.1 MiB**。都是可重建打包中间目录。
- `shots/ui-audit/` 73.1 MiB、`shots/ui-matrix/` 1.3 MiB（旧 UI 巡检截图，属于旧测试产物）。
- 项目内（不含 venv）的 `__pycache__`、`.ruff_cache`、`.pytest_cache` 等可再生缓存。
- 项目总占用（`du -sh .`）：清理前 **6.1 GiB → 3.0 GiB**（含依然需要的 `venv/`、`kb-next/.venv/`、Git 历史与软件源码；测试环境未删，后续还要迭代）。
- 旧 `docs/screenshots/12-mac-steps.jpg` 和各说明中的旧截图引用已在 1.3.0 文档重做中更新/删除，35 张新版截图全部重截。

## 已删除（用户临时目录中可确认的旧构建残留）

- `$TMPDIR/included*`：**158 个旧目录，约 7.55 GiB**。内容是旧构建/转换留下的 Skia/ICU 等静态库临时目录（不是用户文档）；保留最近 6 小时内可能仍在使用的目录。清理后 `$TMPDIR` 约 8.3 GiB → 约 0.87 GiB（剩余含 DSH 自身/系统进程活跃临时数据，未越权动）。

## 已删除（可重建的开发包缓存）

| 位置 | 释放 |
|---|---:|
| `~/Library/Caches/pip` | 1.55 GiB |
| `~/Library/Caches/pnpm` | 1.06 GiB |
| `~/Library/Caches/go-build` | 2.36 GiB |
| `~/Library/Caches/Homebrew` | 0.90 GiB |
| `~/Library/Caches/electron` | 1.39 GiB |
| `~/.npm/_cacache` + `_logs` + `_npx` | 3.66 GiB |
| `~/.cache/uv` | 8.63 GiB |
| **合计** | **19.55 GiB** |

以上组合计约 **30.8 GiB**（按文件系统计量）。另清掉 `/private/tmp/kb-*` 里的历次 0.0.110/0.0.111/1.0.0/1.0.1 发布准备残留（如两份 `kb-clean-0111*` 干净安装测试目录、FPK 解包目录、旧日志/临时截图；已确认无进程占用、均属本项目生成）约 **5.06 GiB**（按 du 磁盘占用）。**两轮合计约 35.8 GiB。**不进入系统 Trash，故不占本地”废纸篓”；全部是可重新下载/生成的内容。

## 明确未动

- 个人资料：`~/Music`（约 873 GiB）、`~/Downloads`（约 797 GiB）、`~/SynologyDrive`（约 47 GiB）等不是软件垃圾，未删；也不替用户判断个人媒体去留。
- 开发所需数据：`~/.ollama`、`~/.android`、`~/.gradle`、`~/.cache/huggingface`、`~/.cache/modelscope`、`~/.cache/homr-*`、`ms-playwright` 浏览器（截图/测试需要）；未确认属于垃圾的第三方 App 数据/缓存。
- 应用运行数据：`~/Library/Application Support/知识中枢/` 的 `data/`、`sources/`、配置、模型与运行时；源仓库的 `data/`、`sources/`、`models/`；Git 历史、证据链、许可。
- 生产 NAS：未清理、未改配置/数据/服务。

## 清理后剩什么

- 源码树 3.0 GiB：Git 历史 122 MiB、源码、`venv` 1.2 GiB、`kb-next/.venv` 1.2 GiB、少量运行/测试数据。
- `dist/`：1.3.0 的 FPK（约 91 MiB）+ DMG（约 59 MiB）+ 新版用户手册 PDF（约 1.7 MiB）。
- 要再降体积只能删开发虚拟环境或重写 Git 历史，前者会影响迭代、后者会改公开历史；未做。
