# 知识中枢 2.0.68 发布与 Mac / Windows 官方升级证据

日期：2026-12-27 13:55–14:19（Asia/Shanghai）。基线 **2.0.67**。
发布 tag `v2.0.68`（annotated **`cb818c49e21f81500a81784ec7cd6f57870ec980`**，
peeled **`779c7d15afc31958075e93533aa860f84648a48f`**）。
本版是供用户实测的迭代版，不是正式版。

## 一、本版内容

- **S-705（高）知识根模式下模型投影写错目录**：Windows 真实 2.0.67 中，智能写作设置切默认
  模型 `deepseek-flash → deepseek-v4-pro → 恢复` 时，只更新程序目录 `data/config/system.json`
  的 `ai.model`；旧知识维护 worker 实际读取的知识根 `系统数据/config` 未更新，根下
  `system.json` 不存在。根因是 S-616 后数据根改成 `KB_DATA_DIR`，`legacy_projection`
  默认仍按 `KB_ROOT`（程序/旧仓库根）拼 `data/config`。修法：未传 `legacy_root` 时配置目录
  改从 `KB_DATA_DIR`（兼容 KB_DATA_ROOT / RAG_DATA_DIR，未设时才回退旧布局）；显式
  `legacy_root` 的迁移/脚本/测试语义不变。新增 `test_step12b_projection_data_root.py`。
- **S-706（高）Windows 卸载器 `--remove-program` 自拦**：隔离副本清空 `data\` 后立即跑
  2.0.67 的 `uninstall.py --yes --remove-program`，卸载器又生成 `data\home`、
  `data\paddle-cache` 并拒绝整删。根因：卸载器/开机启动为取路径 `from windows import setup`，
  `setup.py` 顶层导入 `paddle_boot`，其模块级 `ensure()` 在无 `RAG_DATA_DIR` 的 shell 环境
  把缓存建到 `<程序根>/data`；随后旧 `data/` 保护规则误判。修法：新增轻量
  `windows/install_paths.py`（只依赖 stdlib + kbctl），卸载器/开机启动改它取路径；
  `setup.py` 导入 `paddle_boot` 时临时设 `KB_SKIP_PADDLE_BOOT_CACHE=1` 跳过模块级
  `ensure()`（保留 `paddle_boot` / `runtime_problem` 属性，正常服务/OCR 入口照常 ensure）；
  `windows/build_zip.py` 必需清单纳入新模块。新增 `test_windows_uninstall_no_setup_s706.py`。

### 同轮 A-10 实测（不作为本版功能）

- 2.0.67 发布 ZIP 干净解压：SHA-256 与发布一致，`docs/evidence` 条目不存在，安装器把
  `C:\Users\kevin\kb67-fresh-test\src\知识中枢-2.0.67` 解出；无 AVX 的 ARM64 模拟层上
  `py -3.12 windows\setup.py --root ... --yes --no-start --no-autostart` 退出 1，明确提示
  ARM64 无 AVX、扫描件 OCR 不可用；`ROOT_CREATED=False`、`RUNTIME_CREATED=False`。
  这是不支持环境的正确拒绝，不写成 Windows 安装通过。见
  [`../audit-20261227/windows-vm-test-20261227/a10-windows-fresh-install-refusal-20261227.md`](../audit-20261227/windows-vm-test-20261227/a10-windows-fresh-install-refusal-20261227.md)。
- 登录自启动/重启后的数据与对话验收见同目录 `a10-windows-logon-autostart.md`（上一轮，2.0.67）。

完整 S-705/S-706 证据见
[`../audit-20261227/windows-vm-test-20261227/s705-model-projection-root.md`](../audit-20261227/windows-vm-test-20261227/s705-model-projection-root.md)
与 [`../audit-20261227/windows-vm-test-20261227/s706-windows-uninstaller-selflock.md`](../audit-20261227/windows-vm-test-20261227/s706-windows-uninstaller-selflock.md)。

## 二、代码 / 版本提交

- `3c37b04e9` 2.0.68：S-705/S-706 代码、版本、CHANGELOG、README/README.en、
  `docs/安装-Windows.md`、台账、PLAN、证据与两套回归（43 文件）。
- `779c7d15a` 2.0.68：重建通用 macOS KBShell（tag peeled 指向本提交）。

## 三、工程验证

- 旧 HEAD 临时 worktree：`test_step12b_projection_data_root.py` **1 failed**（实际写到
  `repo/data/config`）；`test_windows_uninstall_no_setup_s706.py` **1 failed**
  （旧布局 data 自拦）。修后各 1 passed；相邻 23 passed。
- 全量 `kb-next/scripts/check.sh`：S-705 后 **1643 + 180 passed**（hv
  `kb-check-2068-pre`，65s / 0.94GB）；加入 S-706 后 **1644 + 180 passed**（hv
  `kb-check-2068-s705-s706`，61s / 0.87GB，rc0）。
- 最终门禁（版本、KBShell、三包构建后）：hv `kb-check-2068-final` **1644 + 180 passed**
  （60.24s + 2.58s；hv 64s / 0.81GB / rc0；`full-check-final.log`）。
- `kb_ver.sh --check` ✓ 2.0.68；`kb_release.py --check-docs` ✓；
  `kb_download_page.py --check` ✓；`deploy/check_release_integrity.sh . source` OK；
  `secret_scan.sh` 阻断 0 / 提示 2；`git diff --check` rc=0
  （`release-ver-check.txt`、`release-check-docs.txt`、`download-page-check.txt`、
  `release-integrity.txt`、`secret-scan.txt`、`git-diff-check.txt`）。
- **真实 Windows 11 ARM64 + x64 模拟层（无 AVX，安装根 `C:\kb60\知识中枢-2.0.60`，
  测试根 `C:\kb-root60`）**：
  - 修复前切换默认模型只改程序目录 `data/config`（根 `models.json` mtime 11:22:10 未变，
    `root system.json` 不存在）；候选覆盖、重启后根 `models.json` / `system.json` 随切换
    更新，旧 worker `/api/config` 的 `ai.model` 读回 flash→v4-pro→flash。
  - 隔离 3.28GB 副本：覆盖 S-706 候选、清空 `data` 后 `from windows import setup` 不生成
    `data`/`models`；`build_plan` 的 `program_problem=''`；`--remove-program` rc0，
    12.8s 内删除副本；原安装、原 runtime、知识根和指针保留。
  - 官方 2.0.68 安装目录 26 个关键文件（含 `legacy_projection.py`、`paddle_boot.py`、
    `windows/install_paths.py`、两套新回归）与仓库 SHA-256 全匹配；
    `.kb-release.json` version=2.0.68 / tag=v2.0.68 / commit=`779c7d15…`。
  - 官方升级后重新做模型切换：根 `系统数据/config` 更新、旧 worker 读回
    flash→v4-pro→flash；`autostart.py --status` 输出“开机启动：未开启” rc0；
    `setup.py --check` 正常报 Python/依赖/向量模型 ✓，扫描件 OCR ✗（无 AVX）rc1，
    已存在 `data` 目录的 mtime 未因本次 check 改变。
  - 真实 Windows 测试：新增两套回归 **2 passed**；以 `test_windows*.py` 共 30 个文件跑
    **123 passed, 1 skipped**（27.26s，pytest 9.2.0，agent-venv 3.12.10）。
  - 官方升级后四服务健康：`kbctl status` rc0；8766/8767/8770/8771 均 HTTP 200；
    10 个 python.exe 的 `MainWindowHandle=0`。
- **真实 macOS 生产**：官方升级到 2.0.68 / `779c7d15afc3…`；`/api/health` ok；
  `/api/update/status` up_to_date / can_apply=false；docs 239 / chunks 28,629 /
  nodes 1,443 / edges 6,354 / compiled 237 / kpages 299 / index_sources 1,714。
  安装副本 26 个关键文件与仓库 SHA-256 全匹配；三处 KBShell 均与仓库
  `b9169f518540dc41cfa2d9ca5b0bc3573d2e79533bea29834da82930e10d80de` 一致（410,192 B）。

## 四、三平台包（2.0.68）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.68_all.fpk` | 87,602,324 | `3088aeee59e03738672eb964f981f771e0e8ee23a458ad80a0ddba1efac20e0d` |
| `知识中枢-2.0.68-macOS.dmg` | 51,656,517 | `9c32bea5fb610f9a13cb6d0230343d8ed631b4ee8586586978f0d538996561f0` |
| `知识中枢-2.0.68-Windows-x64.zip` | 54,192,176 | `d1acce368ee42abd9c884d6ea0af7b0ec562e2c1614a5c849992ac60d155c071` |

- 构建 hv：shell 9s / 0.27GB；FPK 15s / 0.01GB；DMG 37s / 0.35GB；Windows 3s / 0.02GB，
  全部 rc=0（`build-shell.log`、`build-fpk.log`、`build-dmg.log`、`build-windows.log`）。
- 包回读（`package-audit.txt`，脚本 `audit_packages.py`）：FPK 外层 38 条、app
  3,328 条（2,927 文件）、私有 0；Windows ZIP 4,473 条（3,986 文件）、私有 0；
  DMG payload 2,968 文件、私有 0；`ALL_KEY_MATCH=True`、`failures=[]`。
  三包关键文件（含 `windows/install_paths.py`、`legacy_projection.py`、`paddle_boot.py`
  和两套新回归）与仓库 SHA-256 逐项一致。

## 五、双站发行版与旧版清理

- GitHub 发行版 **499239033**：v2.0.68 三附件 size/digest 与本地一致；
  Gitee 发行版 **1523419**：三附件逐个完整下载回读 SHA-256 全部一致（HTTP 200）。
  两站发行版均只剩 v2.0.68；发布时清理了 v2.0.67 的旧发行版（GitHub 499188857 /
  Gitee 1523020）。见 `release-upload.log`、`remote-release-verify.txt`。
- 旧 tag 清理：本机 / Gitee / GitHub `v2.0.67` 已删除；远端 tag 只剩 `v2.0.68`
  （`old-tag-cleanup.log`；GitHub 首次 ssh 因缺 deploy key 失败，带
  `~/.config/knowledgehub/gh_deploy_key` 后 rc0）。
- 推送：`git push gitee sync-055:main`（→779c7d15a）与 `v2.0.68`、`kb_gh_push.sh`
  （→779c7d15a + tag）均成功（`push-gitee.log`、`push-github.log`）。
- `docs/下载.md` 由发布脚本更新为 2.0.68，`kb_download_page.py --check` ✓。

## 六、本机官方自升级（macOS）

- 操作 **`20261227-141547-1cd7d0`**：**2026-12-27 14:15:47 → 14:16:29 done**（42s；
  `update-apply.json`、`update-apply.log`、`post-update-status.json`）。
- 升级后 `/api/about` = **2.0.68 / `779c7d15afc3…`**；`/api/health` `status=ok`；
  `/api/update/status` `up_to_date`、`can_apply=false`。
- `/api/stats`：docs 239 / chunks 28,629 / nodes 1,443 / edges 6,354 / compiled 237 /
  kpages 299 / index_sources 1,714；安装副本 26 个关键文件 SHA 全匹
  （`installed-hashes-macos.txt`）；三处 KBShell 均 `b9169f51…`。
- 升级前为 2.0.67 / `4c63ef252f35…`（`pre-about.json`）。

## 七、Windows 官方自升级

- 强制检查后 `windows-update-status-before-apply.json`：
  latest_version=2.0.68、current_version=2.0.67、state=update_available、can_apply=true。
- `POST /api/update/apply` 操作 **`20261227-141708-e01d7c`**：
  **2026-12-27 14:17:08 queued → 14:18:16 done**（约 68s；
  `windows-update-apply.json`、`windows-update-final-status.json`、
  `windows-update-stdout.txt`）。环境仍为 Windows 11 ARM64 + x64 模拟层、无 AVX；
  安装根 `C:\kb60\知识中枢-2.0.60` 原地更新；端口 8766/8767/8770/8771。
- 升级后 `/api/about` = **2.0.68 / `779c7d15afc3…`**；`/api/health` `status=ok`；
  `/api/stats`：docs 9 / chunks 9 / nodes 103 / edges 204 / compiled 8 / kpages 8 /
  index_sources 9；`/api/update/status` `up_to_date` / `can_apply=false`。
- 四服务 HTTP 200；`kbctl status` rc0；python.exe `MainWindowHandle` 全 0
  （`windows-post-services.txt`）。
- 安装副本 26 个关键文件与仓库逐字节一致；`.kb-release.json` version=2.0.68 /
  tag=v2.0.68 / commit=`779c7d15afc3…`；知识根指针仍 `C:\kb-root60`
  （`installed-hashes-windows.txt`）。
- 升级保留了测试知识根原有 9 篇文档、8 张知识页、103 节点/204 边。
- 升级后进一步验证：根 `系统数据/config` 随产品默认模型切换更新，旧 worker
  `/api/config` 读回 flash→v4-pro→flash（`windows-post-projection-toggle.txt`、
  `windows-post-old-worker-model.txt`）；`autostart --status` rc0；
  `setup --check` 按无 AVX 显示 `扫描件 OCR ✗` rc1，未新建程序 data
  （`windows-post-setup-autostart.txt`）；真实 Windows 测试 30 文件
  **123 passed, 1 skipped**（`windows-focused-tests.txt`）。

## 八、清理

- `dist/` 只留 2.0.68 三包、Windows zip `.sha256`、用户手册；2.0.67 三包与 `.sha256` 已删。
- `deploy/.build`（240M）、`mac/installer/.build`（5.3M）、知识根升级备份
  `系统数据/update/backups/20261227-141547-1cd7d0` 已删。
- Windows 测试根的两份升级备份（`20261227-130614-2764c5` 145.2MB、
  `20261227-141708-e01d7c` 77.1MB）、空测试目录 `kb67-uninst-test`、
  测试用 `.s705bak`、共享暂存目录 `~/kbwin-2067-gui` 已删；测试 VM 的旧程序
  `data/`（2.0.67 遗留）保留不静默删除，供后续升级清理策略参考。
- 测试结束已 `kbctl.py stop`（四端口 DOWN）并 `shutdown /s /t 0`，VM 为 **stopped**；
  Parallels `pause-idle` 恢复为 on。原测试安装、知识根、`C:\kb-root60` 测试数据保留。

## 九、边界与残留

- 仍然是 **Windows 11 ARM64 + x64 模拟层、无 AVX**；真正 x86-64 / Windows 10、
  原生 ARM64/32 位、真实 PaddleOCR 与普通用户完整流程仍未验收，**A-10 不关闭**。
- 升级自 2.0.67 的 Windows 程序目录可能已有旧版生成/遗留的 `data/`（含旧的模型投影
  文件或缓存）。本版不静默删除旧 `data/`；这类目录仍会被 `--remove-program` 的旧布局
  保护规则拒绝，需先由用户确认/备份后处理。2.0.68 新安装及本次隔离副本在清空后
  不再产生该目录。
- S-698（旧 Linux cron `doctor.py`）仍只登记；NAS/Hnas 未动；
  A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户。
