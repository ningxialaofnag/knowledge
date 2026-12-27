# 知识中枢 2.0.62 发布与本机升级证据

日期：2026-12-27 08:58–09:20（Asia/Shanghai）。基线 2.0.61（`ba008a674`）。
发布 tag `v2.0.62`（annotated `d58ee49fb56d1d1fc6c444cec73769cd6d1df386`，
peeled **`c63866104e1be5738b810c97140db857976a17a7`**）。

## 本版内容

1. **S-688 空库关系图谱假总数**：kb-next 与旧站两份 `universe.js` 在 `total_nodes`
   / `total_edges` 为 0 时用 `|| 31612` / `|| 163122` 回落到生产快照。修：桌面+手机
   共 6 处改 0 兜底；新增 `test_nebula_empty_totals_s688.py` 1 条。
2. **S-689 Windows /env 把无 AVX 的 PaddleOCR 报成缺包**：`env_web._native_check()`
   未复用 `paddle_boot.runtime_problem()`。修：新增 `_paddle_runtime_problem()`；无 AVX
   时 deps 26/26、`ocr={ok:false,problem}`、`ready=false`；`templates/env.html` 增加
   「扫描件 OCR」卡片。新增 `test_windows_env_ocr_s689.py` 3 条。
3. **S-690 发布包夹带本机 dsh 私有运行目录（发布前拦截）**：核对 2.0.62 载荷时发现
   FPK（2.0.61 与候选 2.0.62 均核对）带出规则、Wiki 缓存与 3 个入站语音 .amr；
   DMG 排除清单不完整，Windows `git archive` 也带出已跟踪文件。修：FPK/DMG 排除
   `.[d]sh*`，根 `.gitattributes` 对私有目录 `export-ignore`，Windows 构建增加私有
   路径段断言；新增 `test_release_packages_no_local_dsh_s690.py` 2 条。重建后三包回读
   私有条目均为 0（`../audit-20261227/windows-vm-test-20261227/s690-package-exclusion-audit.txt`）。
   2.0.61 发行版与旧 tag 已清理。
4. **Windows 2.0.60→2.0.61 官方升级与 2.0.61→2.0.62 最终升级**：干净 Windows 11
   ARM64 + x64 模拟 VM 当前用户：2.0.60 发布包首装 583s 成功；2.0.60→2.0.61 官方
   升级 204s done；真实 WebView2 壳访问六个页面、真实上传 1/1；S-688/S-689 候选覆盖
   后 0 console/pageerror；2.0.62 发布后同一 VM 官方升级到 2.0.62，118s done，
   `/api/about`=2.0.62 / `c63866104`，安装文件哈希与主线一致。详见
   `../audit-20261227/windows-vm-test-20261227/s688-s689-windows-upgrade-gui.md`。

## 代码 / 文档提交

- `b4fdb4f79` S-688：空库图谱总数
- `2858ee53e` S-689：Windows 环境页 OCR
- `b2dadbffd` 2.0.62：版本、文档、Windows 证据
- `b386be493` 2.0.62：重建通用 macOS 壳
- `08884bb11` S-690：发布包私有目录排除
- `e0de2bcc6` 证据：S-690 三包重建与门禁
- `c63866104` 2.0.62 README 说明（tag peeled 指向本提交）
- `838284c8a` 下载页同步 2.0.62（tag 后的文档提交）

## 工程验证

- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2062b`）：**1626 passed + 180 passed**
  （65.59s + 2.01s；hv 71s / 1.03GB；rc=0，`../audit-20261227/full-check-2062b-raw.log`）。
- 生产 quick UI 审计（`hv kb-ui-audit-2.0.62-quick`）：8 页×6 档 **48 项全部 ok，
  `== FAIL: 0 ==`**，139s / 0.85GB / 58% 单核；`../ui-audit-20261227/README.md`。
- `kb_ver.sh --check` ✓ 2.0.62；`kb_release.py --check-docs` ✓；`deploy/check_release_integrity.sh . source` OK；
  `git diff --check` 无输出；下载页 `kb_download_page.py --check` ✓。

## 三包（S-690 重建后最终物）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.62_all.fpk` | 87,574,212 | `b10948800c0e550723c93b58f8ddefab741be075d019003af5be158e53bc01dc` |
| `知识中枢-2.0.62-macOS.dmg` | 53,703,837 | `40c5a6616b82518f9c8506fff1ba17dc3b19fde42bc430645f5fc3e9e86e9dc8` |
| `知识中枢-2.0.62-Windows-x64.zip` | 101,468,731 | `7fe30295909129c4cd2e5dcd0300fb2687ef0b91d2b74ebbd3f91e0ebd6f4e12` |

- 构建：hv `kb-build-2062b-fpk`（15s / 0.01GB）、`kb-build-2062b-dmg`（31s / 0.35GB）、
  `kb-build-2062b-win`（3s / 0.02GB），全部 rc=0；构建日志 `build-*.log`。
- 私有目录回读：FPK 3327 文件 0 条；Windows zip 8233 条目 0 条；DMG 挂载 payload 0 条
  （`s690-package-exclusion-audit.txt`）；2.0.61 旧包对照 FPK 10 条 / 3 个 .amr、
  Windows zip 6 条。
- Mac 壳：`mac/installer/build_shell.sh`（hv `kb-build-2062-shell`，9s）生成
  `mac/KBShell` SHA-256 `a0a9e1cd707e26cb87a3c02053496c7e77f6475c5fd4f01bd16dab98d19693c0`；
  DMG 构建门禁与本机三处壳哈希一致。

## 双站发行版

- **Gitee**：发行版 **1522134**，v2.0.62 三附件：DMG 53,703,837、FPK 87,574,212、
  Windows zip 101,468,731；旧 v2.0.61（1522011）已清理。
- **GitHub**：发行版 **499040912**，三附件（`KnowledgeHub-2.0.62-macOS.dmg`、
  `kb-agent_2.0.62_all.fpk`、`KnowledgeHub-2.0.62-Windows-x64.zip`，大小同上，state=uploaded）；
  旧 v2.0.61 两个发行版已清理。`remote-release-verify.txt`。
- 发布首次合并运行 GitHub/Gitee 建版均 HTTP 0；GitHub 直跑成功；Gitee 建版接口返回空，
  手工 POST 建出 1522134，再以 `curl --http1.1 --retry` 上传三附件成功，随后
  `kb_release.py --site gitee` 核对附件并清理旧版成功（`release-upload-*.log`）。
- 两站仅 `v2.0.62`（Gitee tag `d58ee49fb…`，GitHub 同步）；本地/Gitee/GitHub 旧 `v2.0.61` tag
  已删除；Gitee/GitHub 历史发行版已不保留旧版本。
- 下载页 `docs/下载.md` 自动表已更新为 2.0.62 三平台（提交 `838284c8a`）。

## 本机官方自升级

- 操作 **`20261227-091244-fce827`**：`started_at_text 2026-12-27 09:12:44` →
  `finished_at_text 2026-12-27 09:13:54` → **done**（`update-final-status.json`）。
- 升级后 `/api/about` = **2.0.62 / `c63866104`**；`/api/health` ok（`post-health.json`）；
  `/api/stats`：nodes 1443 / edges 6354 / docs 239 / kpages 299 / compiled 237 /
  kpage_covered 238（`post-stats.json`）；`/api/update/status`：up_to_date、
  can_apply=false、最新 v2.0.62（`update-final-status.json`）。
- 安装副本与主线逐字节一致：`config.py`、`env_web.py`、`templates/env.html`、
  kb-next 与旧站 `universe.js`；三处 KBShell 均
  `a0a9e1cd707e26cb87a3c02053496c7e77f6475c5fd4f01bd16dab98d19693c0`
  （`installed-hashes-check.txt`）。

## Windows 最终官方升级

- 同一 VM 上 2.0.61 通过正式更新接口升级到 2.0.62：**118s**，operation
  `20261227-091419-428f9f`，done；`/api/about` = 2.0.62 / `c63866104`；
  安装目录 `config.py`、`env_web.py`、`templates/env.html`、kb-next/旧站
  `universe.js` 的 SHA-256 与主线一致；`kbctl status` 0，四服务健康，无可见控制台黑窗；
  `/api/nebula/meta` total_nodes=0, total_edges=0。
- 证据：`../audit-20261227/windows-vm-test-20261227/s690-final-update-2061-2062.log`、
  `s690-final-post-update-check.txt`、`windows-final-update-status.json`（Windows 端 update status 最终快照：ver=2.0.62 state=done）。

## 清理

- `dist/` 只留 2.0.62 FPK / DMG / Windows zip + sha256 + 用户手册；旧 2.0.61 三包已删。
- `deploy/.build`、`mac/installer/.build` 已删；知识根升级备份
  `系统数据/update/backups/20261227-091244-fce827` 已清；临时 2.0.60 worktree/zip 已删。
- `git status` 收口后应干净；旧 tag 已删到仅 v2.0.62。

## 边界

真正 x86-64 Windows、Windows 10、原生 ARM64/32 位、真实 x64 PaddleOCR 与普通用户
完整日常 GUI（配模型、编译、知识页、检索、聊天）仍未验收；**A-10 不关闭**；NAS/Hnas 未动，
A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户。仓库历史中仍存在已跟踪的本机 dsh 私有文件；
按权限约束智能体不能改这些策略文件，需要用户决定是否从仓库历史中清理/轮换。
