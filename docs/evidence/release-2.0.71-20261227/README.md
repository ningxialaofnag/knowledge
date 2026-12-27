# 知识中枢 2.0.71 发布与 Mac / Windows 官方升级证据

日期：2026-12-27 16:28–16:41（Asia/Shanghai）。基线 **2.0.70**。

## 一、本版修复（S-710）

同一台 Windows 上主用户 `kevin` 与临时标准非管理员用户 `kbqa` 同时运行，服务端口
已自动错开为 8766/8767/8770/8771 与 8768/8769/8772/8773，但 kbqa 的 Plugin
Runtime 子进程仍默认监听 `0.0.0.0:5401`。主用户占用 5401 时，kbqa 的 Runtime
反复退出（「标准输出流意外关闭」），Host 工具全部不可见（`count_tokens … tools=0`），
智能写作先报无可用模型、配置模型后又把模型输出的 DSML 工具调用标记当作正文。

根因：`kb-next/src/langbot/pkg/plugin/connector.py::_managed_runtime_debug_port()`
只按 `plugin.display_plugin_debug_url` 取端口，没有处理同机另一 Core 的占用；并且
Windows 在 `0.0.0.0:5401` 已被监听时仍可能让 `bind(127.0.0.1, 5401)` 成功，不能用
回环探测判断。修法：按 Runtime 实际监听的 `0.0.0.0` 探测首选端口，被占时向后
（到 65535 后回绕）找空闲端口，同时更新内存中的 `display_plugin_debug_url` 并
记录 warning；不改持久化配置、不改 876x 服务端口、不另起服务。

新增 4 条回归 `kb-next/tests/product/test_plugin_runtime_debug_port_s710.py`。修复前
HEAD `aea6230f2` 临时 worktree **4 failed** → 修后 **4 passed**；真实 Windows
标准用户的全流程验收见
[`../audit-20261227/a10-win-standard-user-fullflow-20261227/README.md`](../audit-20261227/a10-win-standard-user-fullflow-20261227/README.md)：
Runtime 从 5401 改用 5402，`tools=0` 恢复为 `tools=33`，问答通过 `kb_search`
正确给出松风八号、22:30、二号楼三层值班室、603。

## 二、代码 / 版本 / KBShell

- `fae5f094d`：S-710 修复、4 条回归、版本 2.0.71、README/CHANGELOG/
  `docs/安装-Windows.md`、审计证据与重建的通用 `mac/KBShell`。
- `mac/KBShell` 410,192 B，SHA-256
  `bb8e4cb2ddb2fb12b4d8cd0bfbb16d680192229240a4598d61da379ff8f1d84a`；
  仓库、`/Applications/知识中枢.app/Contents/MacOS/知识中枢`、
  `~/Library/Application Support/知识中枢/mac/KBShell` 三处一致。
- tag **`v2.0.71`** annotated `ebc84b5b44584f0e2cc89f34ec743282476b685f` →
  peeled `fae5f094d9c3ae223ae069bb07b3f862e027d2ee`。

## 三、工程验证

- 完整门禁 `kb-next/scripts/check.sh`：**1649 + 182 passed**
  （hv `kb-check-2071-s710`，85s / 0.90GB / rc0，`../audit-20261227/a10-win-standard-user-fullflow-20261227/28-full-check-2071-raw.txt`）。
- `kb_ver.sh --check` ✓ 2.0.71；`kb_release.py --check-docs` ✓；
  `git diff --check` 空；`secret_scan.sh` 阻断 0 / 提示 2。
- 三包回读 `package-audit.txt`：FPK outer 38 条、app 3,328 条/2,927 文件；
  Windows ZIP 4,477 条/3,989 文件、**根 `docs/evidence` 0 条**；DMG payload 2,968
  文件；三包私有条目 0、关键文件 SHA（含 `connector.py` 与新回归）全匹配，
  `ALL_KEY_MATCH=True`。

## 四、三平台包（2.0.71）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.71_all.fpk` | 87,625,304 | `051e6047d5baf6abf4be915b4df31ce769ee4831de5d79f2900cc638b15f64bc` |
| `知识中枢-2.0.71-macOS.dmg` | 52,628,261 | `dee3ec74c570a14daca13db543fff300c6ce5c58980fd9d81cebe8fbd3da6039` |
| `知识中枢-2.0.71-Windows-x64.zip` | 54,217,643 | `7551eff801c5fc2860810d68d64327802f5c4c91e27c239fa4573f82f7ec5403` |

## 五、双站发行版与标签清理

- GitHub 发行版 **499336163**，Gitee **1524173**；GitHub API 逐个附件
  size/digest 与本地一致，Gitee 三个附件逐个完整下载 SHA-256 全部一致
  （`remote-release-verify.txt`）。
- 两站发行版只保留 `v2.0.71`；旧 `v2.0.70` 发行版由发布脚本删除。旧 `v2.0.70`
  tag 也已从本地、Gitee、GitHub 删除，三处 tag 只剩 `v2.0.71`
  （`old-tag-cleanup.txt`）。
- `docs/下载.md` 已由发布脚本更新到 **2.0.71**，会自动随本收口提交入库。

## 六、本机官方自升级（macOS）

- 操作 **`20261227-163705-d81684`**：**2026-12-27 16:37:05 → 16:37:49 done**
  （44s）；升级后 `/api/about`=2.0.71 / `fae5f094d9c3ae223ae069bb07b3f862e027d2ee`，
  `/api/health` status=ok，`/api/update/status` up_to_date / can_apply=false。
- `/api/stats`：docs 239 / chunks 28,629 / nodes 1,443 / edges 6,354 / compiled 237 /
  kpages 299 / index_sources 1,714；与原数据一致。
- 安装副本 **33** 个关键文件与主线 SHA 全匹（`installed-hashes-macos.txt`）；
  `.kb-release.json` version=2.0.71 / tag=v2.0.71 / commit=`fae5f094d…`；
  三处 KBShell 均 `bb8e4cb2…`。

## 七、Windows 官方自升级（Windows 11 ARM64 + x64 模拟层）

- 操作 **`20261227-163818-ba3fdd`**：**2026-12-27 16:38:18 → 16:40:46 done**
  （148s）；安装根仍 `C:\kb60\知识中枢-2.0.60`，环境仍为 ARM64 + x64 模拟层、无 AVX；
  升级后 `/api/about`=2.0.71 / `fae5f094d…`、`/api/health` ok、
  `/api/update/status` up_to_date / can_apply=false；知识根仍 `C:\kb-root60`
  （`windows-update-result.json`、`windows-post-upgrade.txt`）。
- `/api/stats`：docs 10 / chunks 10 / nodes 111 / edges 212 / compiled 9 / kpages 9 /
  index_sources 10；四服务 8766/8767/8770/8771 `/health` 全 200。
- 安装副本 **33** 个关键文件与主线 SHA 全匹，含 `connector.py` 与新回归
  （`installed-hashes-windows.json`、`verify_windows_2071.py`）；`.kb-release.json`
  version=2.0.71 / tag=v2.0.71 / commit=`fae5f094d…`。
- Plugin Runtime 在 5401 重新连接并 `plugin_runtime_ready`；主用户 8766
  `/api/about` 与 `/api/stats` 均为 2.0.71。WebView2 进程仍在（`pythonw` pid 468/5288，
  会话 1；SYSTEM 读到的窗口标题为空，不据此宣称标题检查通过）。
- 标准非管理员 `kbqa` 的独立知识根全流程是在 2.0.70 安装副本覆盖**与 2.0.71
  相同**的 `connector.py` 后验证（SHA `999abdd5…`）；本版正式发布后已核对安装副本
  哈希一致，但没有重建标准用户账号重复全流程。

## 八、清理

- 本机 `dist/` 只留 2.0.71 三包、Windows zip `.sha256`、用户手册（`cleanup-macos.txt`）；
  已删除 2.0.70 三包/sha、`deploy/.build`、`mac/installer/.build`、知识根升级备份
  `20261227-163705-d81684`（99.4 MB）。
- Windows 知识根 `update\backups` 中旧/新两个 80 MB 备份已删空；删后四服务 `/health`
  仍全 200，见 `cleanup-windows.txt`。
- 临时标准用户、profile、隔离知识根、计划任务、口令与共享临时文件已删除（见
  `../audit-20261227/a10-win-standard-user-fullflow-20261227/27-cleanup.txt`）。

## 九、边界

本次 Windows 仍是 Windows 11 ARM64 的 x64 模拟层且无 AVX；真正 x86-64 Windows 10、
原生 ARM64/32 位、真实 PaddleOCR、标准用户全新安装与第三方杀毒仍未验收，Windows
专项（A-10）不关闭。S-698 仍只登记；NAS/Hnas 未动。
