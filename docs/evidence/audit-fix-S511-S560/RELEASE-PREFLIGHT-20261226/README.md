# 发布前只读预检（当前 2.0.0，未升版、未发布）

- 时间：2026-12-26 03:24–03:25 CST；分支 `sync-055`；HEAD `ccab9b6a`（工作区仅新增本证据目录）；版本 **2.0.0**。
- 依据：用户 2026-12-26 指示「按当前任务和既定计划往下做……遇到需要用户决定的事，先做完自己能做且不越界的部分」——发布本身仍需用户确认，本轮只做**发布前只读预检**。
- 性质：只读。**未升版本号、未改 CHANGELOG、未打包、未推送、未上传发行版、未升级生产**。原始输出：[release-preflight.txt](release-preflight.txt)。

## 1. 预检结果（全部 rc=0）

| 检查 | 结果 | 命令 |
|---|---|---|
| 版本源一致 | **2.0.0**（8 个来源全 ✓） | `./scripts/kb_ver.sh --check` |
| 发版完整性 | `OK：旧站、新智能体、混合网关与启动配置齐全`；版本一致 2.0.0 | `./deploy/check_release_integrity.sh "$PWD" source` |
| 文档版本链接 | ✓ 没有陈旧的版本下载链接（当前 2.0.0） | `python3 scripts/kb_release.py --check-docs` |
| 待传清单（只读） | 版本 2.0.0：`知识中枢-2.0.0-macOS.dmg` 56.0 MB、`kb-agent_2.0.0_all.fpk` 83.3 MB | `python3 scripts/kb_release.py --dry-run` |
| 下载页 ↔ 两站发行版 | ✓ 一致（最新 2.0.0；读两站 API） | `python3 scripts/kb_download_page.py --check` |
| `dist/` | 只有已发布 2.0.0 的两个安装包 + `用户手册.pdf` | `ls -lh dist/` |
| v2.0.0 标签 | 附注标签对象 `950ba138` → 提交 `ea211e2b`（与 HANDOFF 一致） | `git rev-parse v2.0.0^{}` |
| 打包工具链 | `swiftc`/`hdiutil`/`codesign`/`node`/`tar`/`python3` 均在；Xcode 已选 `/Applications/Xcode.app/Contents/Developer`；`fnpack` 缺失但 `deploy/build_fpk.sh` 不使用它（tar 自打） | 只读 `command -v` |
| 模型载荷目录 | `models/onnx` 90 MB 等目录存在 | `ls` / `du` |
| 磁盘 | Data 卷剩 1.2 Ti | `df -h` |

## 2. 当前发布状态（未改动）

- 公开两站 `main` 均为 `8336186f…`（上一轮只读核对），是当前 HEAD 的祖先；HEAD 领先 **78** 个提交。工作区干净。
- 2.0.0 仍是公开/已安装版本；本轮 **未** 运行任何写动作（`kb_ver.sh` 升版、`build_fpk.sh`、`mac/installer/build.sh`、push、`kb_release.py` 上传、发行版清理均未执行）。
- 若用户批准发布：按 `AGENTS.md` §8 先用 `./scripts/kb_ver.sh` 升一个修订号并补 CHANGELOG 正文 → 复跑 `kb-next/scripts/check.sh`（最近一次全量：W-54 后 **1426+173 passed**，本轮未重跑） → `./deploy/build_fpk.sh` 与 `./mac/installer/build.sh` 按新版本重建两包（`dist/` 里现有 2.0.0 包不可复用） → 提交 + `v<新版本>` tag → 推 Gitee → `./scripts/kb_gh_push.sh` → `python3 scripts/kb_release.py`（两包核对后清理旧发行版）→ 更新 `docs/下载.md`/文档并核验四个公开链接 → 推送收尾提交。

## 3. 仍待用户决定（未越界执行）

1. **是否发布**（推送两个公开镜像、升修订版本号并补 CHANGELOG、打包、升级本机 / NAS 生产）。
2. **W-54 / S-561 其它部署清洗**：NAS 当前网络不可达（见 [LOCAL-INVENTORY-20261226](../LOCAL-INVENTORY-20261226/README.md)）；以及审计原值备份保留期限。
3. **S-566 方案 B**：公开历史重写（未做；当前树已无阻断项）。
