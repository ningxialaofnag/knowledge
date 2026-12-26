# 知识中枢 2.0.19 发布与本机升级证据

日期：2026-12-26（Asia/Shanghai）
版本：**2.0.19（个人版）**；发布提交 `da65415d`；tag `v2.0.19`。
NAS 及 Hnas 未动。

## 本版内容

- **S-612 WorkBuddy 边界按官方机制写清**：WorkBuddy 只有**云电脑任务**跨设备；普通
  **这台电脑任务**留在各电脑，手机只能查看云电脑任务或连接某台已授权电脑。知识中枢当前读取
  这台 Mac 的 `~/.workbuddy/projects/*.jsonl`（本机 4 个会话、33 条消息，已入库）。
  其他电脑的旧本地记录需在那台电脑仍能打开 WorkBuddy 时，通过官方
  「设置 → 数据与安全 → 电脑数据迁移」导入本机，再回来同步；旧电脑不可用时官方也无法
  找回其本地任务。界面已改为「WorkBuddy（这台电脑）」并附迁移指引；没有假装账号登录可拉取
  所有电脑的普通本地任务，也未抓私有接口。

2.0.18（本版前一个已升级版本）包含：S-610 豆包扫码确认参数/2156/到期修复；S-611 微信渠道
不是个人微信聊天记录同步的纠正（明确标为未支持，撤掉「去渠道连接」引导）。

## 验证

| 项目 | 结果 | 证据 |
|---|---|---|
| kb-next 全量门禁 | **1476 passed + 180 passed，rc=0**；hv 79s、峰值内存 0.52GB、99% CPU | `docs/evidence/s612-workbuddy-boundary-20261226/full-check.txt` |
| 根工程相关回归 | `test_doubao_sync.py` **76/0**；`test_conv_sync_simplify.py` **31/0**；`test_workdir.py` 43/0；`test_dirsync.py` 29/0 | `docs/evidence/s610-doubao-login-20261226/root-tests.txt`、`s612/verification.txt` 等 |
| WorkBuddy 本机核对 | `~/.workbuddy/projects` 4 个 JSONL，干跑 4 会话 / 33 条消息 / 新增入库 0 | `docs/evidence/s612-workbuddy-boundary-20261226/verification.txt` |
| 生产升级 | 官方自升级操作 `20261226-133750-92e72d`，state=done；`/api/about` = **2.0.19 / da65415d** | `about-before.json`、`about-after.json`、`update-apply-response.json`、`update-status-after.json` |
| 生产页面文案 | 含「WorkBuddy（这台电脑）」「其他电脑的本地记录不会自动过来」「电脑数据迁移」；无「去渠道连接」 | 本轮 curl 页面核对（最终手册/台账同步） |

## 安装包

| 包 | 字节 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.19_all.fpk` | 87,710,637 | `04f5db4e4b0a21402a9e77976306a55c43a1760cb4c7ade0a862cb4f9bf61c8b` |
| `dist/知识中枢-2.0.19-macOS.dmg` | 58,539,258 | `693acd73316424ef40acf0e7279c783aaca25d3c5b3cb41a3c49f3a16659f5a5` |

## 发布

- 两个镜像 main 与 `v2.0.19` 已推送；`docs/下载.md` 已更新为 2.0.19。
- GitHub 发行版 v2.0.19 id **498082248**，两个附件上传成功；Gitee id **1517701**，两个附件上传成功。
  两站旧发行版 v2.0.18 已清理，只保留 v2.0.19。
- 生产于 2.0.18 官方自升级到 **2.0.19**；升级后页面已包含新 WorkBuddy/微信/豆包文案。

## 边界

- 豆包真实手机扫码确认：S-610 修复后仍需用户在 2.0.19 上复测；改后已对真实 passport
  只取二维码探测成功（waiting_scan，取消后 idle），但这不等于手机确认已验收。
- 微信：个人微信聊天记录没有合规自动同步接口，本次只纠正误导入口；渠道里的微信只是机器人。
- WorkBuddy：未申请官方 Open API 审核，未实现跨电脑连续同步；已明确本机导入边界和官方迁移路径。
