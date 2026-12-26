# 知识中枢 2.0.14 发布与本机升级证据

日期：2026-12-26（Asia/Shanghai）
版本：**2.0.14（个人版）**；tag `v2.0.14`；发布提交 `8975274a3e5b9b2bd59b1ab1962d104a0465f892`；前一笔实现提交 `799bf029`。
范围：本机主线 `sync-055`；NAS 未改。未做真实 WPS 授权、真实模型成稿或外部渠道收发验收。

## 本版修复

- **S-601**：目录同步复制到一半断开时（拔盘、磁盘满、I/O 错误）旧代码直接写收件箱最终文件名，半截 PDF/Word 会留下，并在同一轮有成功文件时被当作完整文档入库。现在先复制到收件箱内隐藏临时文件 `.kbpart-*.tmp`，完整写完才 `os.replace` 成正式文件名；失败清理临时文件。
- **S-602**：旧壳资料目录卡片残留“自动复制进知识库 / 按频率自动扫 / 等自动重试”，与 2.0.13 的只手动同步矛盾。全部改成“点「立即同步」才复制”“重新接上后再点「立即同步」继续”。
- **S-603 / 审计 A-08**：工作目录只保留主界面「系统设置 → 资料目录」一个修改入口；新产品壳「目录与存储」改名为「资料目录」，不再放第二套更换工作目录控件，只提供跳回主入口的按钮。
- **S-604 / 审计 A-16**：对话记录同步设置改为「立即同步全部」一个主按钮；DeepSeek Harness、WorkBuddy 自动找到即可，不用填路径；豆包直接「选择豆包导出的文件…」多选 `.md`，后端保存到专用导入目录并立即同步；微信只提示去「渠道」连接；原路径输入、自动找、保存、只同步这个全部收进可展开的「高级」。同时修复默认候选只选到空 `sources` 导致下载目录中豆包导出永远找不到，以及「立即同步全部」没有把已保存的豆包/WorkBuddy 路径传给后台的问题。

## 测试与巡检

| 项目 | 结果 | 证据文件 |
|---|---|---|
| 产品全量门禁 `kb-next/scripts/check.sh` | **1476 passed + 180 passed，rc=0**；hv 70s、峰值内存 0.52GB、峰值 CPU 99% | `full-check-detail.txt` |
| 根工程目录回归 | `tests/test_workdir.py` **43/0**（含 S-601 复制到一半失败模拟：修复前 2 项失败，修复后通过） | `root-tests.txt` |
| 根工程对话同步回归 | `tests/test_conv_sync_simplify.py` **19/0**；`test_conv_auto`、`test_conv_sync_lock`、`test_conv_sources`、`test_conv_dedupe`、`test_paths_env_1212` 全过；`test_dirsync.py` 29/0 | `root-tests.txt` |
| 隔离实例界面巡检 | 旧壳设置页与产品壳资料目录页，1440x900 + 390x844 均 **FAIL:0** | `ui-audit-old-settings.txt`、`ui-audit-new-settings.txt` |
| 升级后生产设置页断言 | 1440/900/768/390/320 各档均 **SETTINGS: OK**，覆盖 17 节逐一切换、原有控件 ID、默认值、无横向溢出、控制台 0 报错 | `prod-settings-check.txt` |

## 构建与发布

- FPK：`dist/kb-agent_2.0.14_all.fpk`，**87,670,976 B**，SHA-256 `49f33763ceb2c64d5e6007cfe3986a274f4e163644f35f32df411cc77e0144a8`
- DMG：`dist/知识中枢-2.0.14-macOS.dmg`，**55,111,213 B**，SHA-256 `ad5565fc8f31c3d3a008297633b79a3fb63e1f042ba3d2c108e00a4278d870a1`
- 两站发行版均上传成功并各只保留当前版本：GitHub release `498025995`、Gitee release `1517285`，各清理旧 `v2.0.13` 发行版。`docs/下载.md` 已由 `kb_release.py` 更新并与发行版核对一致。
- Gitee `main` = `8975274a…`（发布时）；GitHub `main` = 同步到发布提交；收口后两端 main = `74cf5b6e…`（`gh-push.txt`）；两站 `v2.0.14` 标签已同步（tag 指向发布提交 `8975274a…`）。

## 本机官方自升级

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.14-20261226/`（`.kb-release.json` + `config.py` + `data/`，418M，0700）。
- 升级前 `/api/about`：2.0.13 / `3ab8a0acd96e2b9bba075089992a71c53e3e9ab3`；`update/check` 得到 `latest_version=2.0.14`、`can_apply=true`（`update-check.json`）。
- `POST /api/update/apply {confirm:true}`：操作 **`20261226-121126-1255e3`**，fetching → checking → updating → verifying → **done 2.0.14**（`update-apply-response.json`、`update-status-after.json`）。
- 升级后 `/api/about`：**2.0.14 / `8975274a3e5b9b2bd59b1ab1962d104a0465f892`**；`/api/health`、`/api/version`、`/api/workdir`、`/api/classify/status`、`/?page=settings`、`/agent-settings?embed=1&only=classify`、`/api/conv/sync/status` 全部 200；生产页面已包含「立即同步全部」「选择豆包导出的文件」「csRunAll」「csUploadDoubao」「已自动找到」，旧长文案不存在（`prod-api-check.txt`）。
- 再次查更新：`state=up_to_date`，`remote_commit == local_commit == 8975274a…`（`update-recheck.txt`）。
- 升级后对话同步状态（只读）：豆包默认目录由原来的空 `sources` 自动改选到 `/Users/kevin/Downloads`（44 个导出文件），WorkBuddy、DeepSeek Harness 均为 ready，微信为 channel（`conv-sync-status-after.json`）。未代替用户点击同步；等待用户自己点「立即同步全部」。

## 边界与未做

- NAS 及 Hnas 未动；未修改外部账号、渠道凭据或真实 WPS 授权。
- 未把“页面能打开”写成“真实成稿/外部渠道验收通过”；真实模型、WPS、外部渠道验收仍属 A-13。
- 全量真实数据 UI 巡检未作为本轮全产品验收；本轮只对改动涉及的设置页做了隔离实例巡检和生产 settings_check。
- 旧网络采集、旧对话记录、旧文件上传入口的去留，以及主壳统一（A-01/A-03/A-06/A-07/A-09）仍待用户拍板，未删任何入口或数据。
