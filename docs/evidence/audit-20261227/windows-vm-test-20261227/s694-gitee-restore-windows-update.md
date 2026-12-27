# S-694：Gitee 删除重建窗口的 Windows 更新链路与 2.0.60→2.0.63 官方升级

## 1. 环境与边界

- 同一台 Parallels `Windows 11`：Windows 11 ARM64，x64 模拟层；Python 3.12.10 AMD64；
  模拟层无 AVX（S-685 已更正，不再写成真正 x64）。
- 测试程序来自 2.0.60 发布 ZIP 解压/安装（`C:\kb60\知识中枢-2.0.60`），知识根
  `C:\kb-root60` 是空库（0 文档、0 节点、0 关系）。
- 本 VM 的 8765 被输入法 `BaiduPinyin.exe` 占用，2.0.60 的 S-681 端口扫描选到
  gateway **8766**、api **8767**、app **8770**、agent **8771**。本记录中的
  `/api/about`、`/api/update/*` 都是向用户实际入口 **8766** 查询；不是硬编码 8765。
- **A-10 仍不关闭**：本记录只证明这台模拟层 VM 的更新检查、官方升级、服务健康与
  文件替换；不等于真正 x86-64 / Windows 10 / 原生 ARM64 / 32 位、真实 OCR、完整
  日常 GUI（配置模型、真实编译、检索、聊天）验收。

## 2. Gitee 重建窗口的降级观察

旧 Gitee 仓库删除后、同名仓库尚未重建时（2026-12-27 10:20:24），2.0.60 的
`GET /api/update/status` 返回 HTTP 200：

- `state=no_release`
- `reason=Gitee 上还没有 vX.Y.Z 版本标签`
- `can_apply=false`、`update_available=false`
- 这期间 `/api/about` 仍 HTTP 200、`2.0.60`，`/api/health` 200、`status=ok`。

这说明外部仓库被账号所有者删除期间，窗口里的更新检查是正常降级而不是崩溃；但此时
自然无法升级。原始输出：`s694-gitee-gone-update-check-raw.txt`。

## 3. 恢复后：更新检查重新发现 2.0.63

账号所有者登录 Gitee 后，同名公开空仓 `pcmsc/knowledge` 创建，重写后的
`main`/`v2.0.63` 与三附件重新上传（详见
`../privacy-rewrite-20261227/gitee-rebuild-verified.txt`）。

2026-12-27 10:30:46 对 VM 的 `POST /api/update/check` 强制重查（带
`X-Requested-With: kb-update`）：

- 10:30:48 状态从 `no_release` 恢复为 `update_available`；
- `latest_version=2.0.63`、`latest_tag=v2.0.63`、`can_apply=true`；
- `remote_commit=3ab27bdf8a97442756ecb373bdfa8fe7e79b7298`。

完整请求/响应与轮询：`s694-gitee-restored-update-check-hv.log`。

## 4. 正式升级 2.0.60 → 2.0.63

通过窗口实际入口 8766 调 `POST /api/update/apply`（`{"confirm":true}`，
`X-Requested-With: kb-update`），操作 id **`20261227-103729-dd397d`**：

- 10:37:29 `queued`；
- `fetching`：从 Gitee 下载 v2.0.63 源码归档；
- `checking`：解压并跑 pycheck；
- `updating`：替换程序文件（数据、运行时不动）；
- 10:39:02 服务重启期间出现一次预期内的短暂连接失败；
- **10:39:20 `done`，phase=升级完成，message=已升级到 2.0.63，error=""**（hv 耗时 119s）。

升级后读回：

- `GET /api/about` → `version=2.0.63`、`commit=3ab27bdf8a97442756ecb373bdfa8fe7e79b7298`、`ok=true`；
- `GET /api/health` → 200、`status=ok`、`version=2.0.63`；
- `GET /api/update/status` → `current_version=2.0.63`、`state=up_to_date`、`can_apply=false`、
  `current_commit=3ab27bdf8a97442756ecb373bdfa8fe7e79b7298`；
- `/api/stats` 可正常返回，仍为空库；四个服务进程在跑，**python 进程 MainWindowHandle 全部为 0**
  （没有可见 Python 控制台窗）。
- 安装目录 `C:\kb60\知识中枢-2.0.60\bm25_fast.py` 已含 S-691 的 `_load_mmap_mode`
  （第 43 行定义、第 214 行使用），即官方升级实际换入了 Windows BM25 修复文件。

完整升级日志：`s694-windows-2060-to-2063-update.log`。

## 5. 测试过程中的 VM 自动暂停

Parallels 的 `Pause idle: on` 在升级下载前的 10:31:40 与恢复后 10:34:28 自动暂停过
VM，导致第一次尝试没有真正发起更新；这不是知识中枢更新器的状态。随后临时
`prlctl set "Windows 11" --pause-idle off` 保持运行，换用共享目录脚本
`\\Mac\Home\kbwin-2063\update_apply_2063.ps1` 短命令启动，升级成功；
结束后已恢复 `--pause-idle on`，并把 VM 留在 paused。

## 6. 仍然未做

- 不重跑产品 UI 审计：本轮没有改产品 UI；只做发布仓恢复与 Windows 升级验证。
- 未在 Windows 真实 x64 / Windows 10 / 原生 ARM64 / 32 位验收；本次仍为 ARM64 的
  x64 模拟层，无 AVX，真实 PaddleOCR 不能工作。
- 本机 Gitee 镜像已恢复、三包已回读；GitHub 的临时私有旧仓
  `ningxialaofnag/knowledge-private-20261227` 未删除，留给用户明确确认，未操作任何
  其他项目。

## 7. 用户重新启动 VM 后的复核（2026-12-27 10:57）

10:45 用户告知已重新启动 Windows VM。10:45:55 CST `prlctl status "Windows 11"`
为 `running`，四个服务仍在监听（gateway 8766、api 8767、app 8770、agent 8771），
四个 `/health` 皆 HTTP 200；`/api/about` = **2.0.63 / 3ab27bdf8a97**，
`/api/health` = `status=ok`，`/api/update/status` = `up_to_date`、`can_apply=false`。
10:46 通过 `windows\启动知识中枢.cmd` 打开 WebView2 窗口，读回
`pythonw` PID 5396、主窗口标题「知识中枢」（句柄 198924），打开窗口后版本仍为 2.0.63。
10:57 再读一次仍全部通过（原始输出 `s694-vm-restart-recheck.txt`）。

因此前面的停滞来自 Parallels 把 VM 挂起（前文第 5 节），不是知识中枢升级后被
“关掉就起不来”；重新启动 VM 后升级后的 2.0.63 服务与真实桌面窗口都能运行。
这仍只证明一次挂起恢复后的可用性，不等于 A-10 的完整日常流程验收关闭。
