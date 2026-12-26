# 知识中枢 2.0.35 发布、升级与旧垃圾清理证据

日期：2026-12-26 21:02（Asia/Shanghai）

## 本轮交付

1. **S-628：macOS DMG 严格签名失败**
   - 现象：2.0.34 DMG 的安装器普通 `codesign --verify` 通过（rc=0），但 `codesign --verify --strict` 报 `No such file or directory`（rc=1）；载荷中唯一悬空链接是 `docs/shots -> ../shots`。
   - 根因：`mac/installer/build.sh` 的 EXCLUDES 排除了 `/shots`，没有排除开发用软链 `docs/shots`；最终验收只跑 `codesign -v`，无法拦截悬空链接。
   - 修法：EXCLUDES 加入 `docs/shots`；打包前扫描最终 payload，发现任何悬空符号链接立即停止并列明；安装器 ad-hoc 签名后与挂载 DMG 后都改为 `codesign --verify --strict`；新增 3 条构建契约回归。
   - 先红后绿：`red-before-s628.txt` = 3 failed；`green-s628.txt` = 3 passed。`bash -n mac/installer/build.sh` 通过。
   - 新包实测：`verify-new-dmg.txt` = strict_rc=0、normal_rc=0、`dangling=[]`、payload 中 `docs/shots` 不存在；安装器 Info.plist 与 payload config.py 均为 2.0.35；payload 启动壳 SHA-256 为 `cbb2474bcc5220de335833dbc7345c1702eb23bcd09357fd2d50c944e6b25e3a`。
2. **2.0.35 构建**
   - 版本提交 `afdfb0cb`（仅版本/文档/测试），桌面壳随版本重建提交 `bd2df7d0`；`v2.0.35` 注释标签指向 `bd2df7d0`（本地/双站 peeled commit 均核对）。
   - FPK `87,332,378 B`，SHA-256 `bd6fdcee18c44e34ede8bc7a6f536278485baaa73ac7929cc290f61789dcf241`；DMG `51,744,306 B`，SHA-256 `a7e6cfa1d782e7380d49746131ad03694727b98ad6e0dc9b993319c526a47372`（见 `artifacts-*.txt`）。
   - DMG 构建日志：先尝试复用 2.0.34 壳被 `build.sh` 逐字节校验拒绝（sha256 不一致），`build_shell.sh` 重建 410,192 B 通用壳后再次构建成功。
3. **本机官方自升级**
   - 2026-12-26 20:59:36 由 2.0.34 官方更新 API 升级，操作 `20261226-205936-3b8fc3`，20:59 开始，21:00:50 完成 `state=done/result_version=2.0.35/error=""`。
   - `/api/about` = 2.0.35 / `bd2df7d033...`，`/api/health` ok=true，`/api/storage/status` configured/usable/writable=true、`legacy_present=false`、issues=[]。
   - 关闭旧桌面壳后重新打开：旧壳 PID 41139 退出，新壳 PID 70129（21:01:05）启动；`/Applications/知识中枢.app`、Support/mac/KBShell、仓库 mac/KBShell 三处壳 SHA-256 均为 `cbb2474b...`；进程没有重复服务（70214/70215/70244/70392）。
   - 更新后检查 `/api/update/status` = up_to_date / latest 2.0.35 / can_apply=false。
4. **按用户新指令清理旧垃圾（本地 + 远端）**
   - **远端 Git 标签**：Gitee 与 GitHub 均从 287 个（含当前 v2.0.35）降到 **只有 v2.0.35**；删除各自 286 个旧标签（含 handoff 与 v2.0.34 及更早）。记录：`tag-cleanup-remote-gitee.txt`、`tag-cleanup-remote-github.txt`；最终 ref 见 `remote-refs.txt`。
   - **远端发行版**：Gitee 与 GitHub 均只剩 v2.0.35（GitHub id 498415187，Gitee id 1520053），各含 FPK 与 DMG；`remote-*-releases.json` 与发布检查通过。
   - **本地 Git 标签/分支**：本地标签从 287 降到只留 v2.0.35；旧分支 13 个删除，仅留 `sync-055`（并清理旧 remote-tracking refs：gitee/tag-0.0.112、colleague、nas、nas-audit、origin/master；保留 gh/gitee/kbghssh main 供当前镜像）。
   - **本地安装包/构建垃圾**：删除 2.0.34 FPK/DMG、`deploy/.build`（239 MB）、`mac/installer/.build`（5.3 MB）、`_case-collisions`、`_nas-deploy`、pytest/ruff 缓存、各 `__pycache__`、/private/tmp 下 41 个 kb-* 临时文件；`dist/` 只剩 2.0.35 FPK/DMG 与用户手册。
   - **旧工作目录**：`/Users/kevin/知识库文档`（167 MB，371 文件）已删除。删除前做 SHA-256 对照：361 个文件与当前知识根相同；其余 10 个全是 `对话/豆包/*.old.<timestamp>` 历史备份版本；manifest 见 `old-workdir-manifest.json`，当前 `知识库位置.txt` 指向 `<知识根>/原件库/我的文档`。
   - **旧升级备份**：知识根 `系统数据/update/backups/`（原 322.8 MB：2.0.34 前/升级前备份、旧壳同步备份、legacy-app-dirs）全部删除，目录现为空；删除前确认无打开句柄。`legacy-app-dirs` 中只读文件先 `chmod -R u+w` 后删除，残留复查 0。证据：`cleanup-update-backups*.txt`。
   - 清理后复核：`post-cleanup-verification.txt` 显示 2.0.35 仍在运行、服务监听正常、存储根可写、legacy_present=false、旧工作目录不存在、dist 只剩 2.0.35 两包；`pycheck` OK 335 文件。

## 门禁

- 新回归 `test_dmg_build_contract.py`：3 passed（先红 3 failed）。
- 完整 `UV_NO_SYNC=1 hv kb-full-check-2035 bash kb-next/scripts/check.sh`：**1482 passed + 180 passed**，rc=0，耗时 74s，峰值内存 0.88 GB，峰值 CPU 96%（`full-check-hv.log`）。
- `kb_ver.sh --check` ✓ 2.0.35；`kb_release.py --check-docs` ✓；`kb_download_page.py --check` ✓；`deploy/check_release_integrity.sh . source` OK；`git diff --check` 通过；清理后 `tools/pycheck.py` OK：335 个文件（清理掉 deploy/.build 重复副本后由 588 降至 335）。

## 发布与契约

- GitHub release `v2.0.35` id=498415187，附件 `kb-agent_2.0.35_all.fpk`、`KnowledgeHub-2.0.35-macOS.dmg`。
- Gitee release `v2.0.35` id=1520053，附件 `kb-agent_2.0.35_all.fpk`、`知识中枢-2.0.35-macOS.dmg`。
- 双站 `main` 与 `v2.0.35^{}` 均 = `bd2df7d0f933c3ffb077227b1bd2e8f65ed39a7c`。发布时 `docs/下载.md` 自动重建为只显示 2.0.35。

## 说明

- 本轮不改 NAS/Hnas/Windows，不动用户知识数据；删除的是旧版本/旧安装包/旧构建缓存/旧备份/与当前根重复的旧工作目录，以及远端旧标签与旧发行版。
- 旧发行版压缩包与旧标签不保留；当前源码历史（main/sync-055 可达提交）与证据链保留。
