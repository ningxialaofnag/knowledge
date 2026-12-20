# 第 20 步 G6 纠偏收尾报告（待独立复核）

- 时间：2026-12-20 16:49 CST
- 状态：**G6 第 2 轮独立复核 pass**（2026-12-20 16:58，`review-g6-round2.md`，0 blocker/0 high/0 medium/0 low）；本报告是内部纠偏汇总，不替代用户最终确认。用户 17:00 指定先替换旧对话窗口。
- 开工依据：`docs/evidence/step-20/OPENING-CARD.md`（施工计划 v1.17 §0 六项；现计划版本 v1.18）。

## 1. G6 发现与处理

| ID | 处理 | 证据 |
|---|---|---|
| R1 S-387 本地 Whisper | **成立，已清理**：删除 voice.py/test_voice.py、workflow 语音分支、build_app 初始化、faster-whisper/pilk/传递依赖（av、ctranslate2）；线上与模板移除 `KB_ASR_*`；生产重启后 active。本地模型目录 `models/asr/faster-whisper-small`（464M）未被任何进程/配置引用；删除被文件安全策略拦截，保留待用户决定 | `27bb599`；`g6-cleanup-health.txt`；源码/依赖/配置 grep 无残留 |
| R2 S-386 越界 | **分类误判，已纠偏**：S-386 是手册 §11.4/§11.5 第 15 步计划内必需要项，保留；M11 主链核对通过（ArtifactService run artifact；im_inbox 仅旧 doc_read 兼容副本） | `REVIEW-CORRECTION.md`；`M11-S386.md`；原 `review-g6.md` 保留不改 |
| F1 语音失败提示 | 随 S-387 清理失效，不实现 | 无语音转写需求 |
| F2 模板漂移 | 已同步，`diff=0`；模板保留 `KB_AGENT_IM_INBOX`，线上无 `KB_ASR_*` | `27bb599`；`systemd-sync-g6.txt` |
| F3 Provider Key 字段 | 前端改读 `api_keys_set`；契约测试；真实浏览器显示“Key 已设置” | `a69eb60`；`ui-provider-key-check.json` |
| F4 文档过期 | HANDOFF、施工计划 v1.18、SWITCH 补记统一为切换后事实 | 本文件、`HANDOFF.md`、施工计划 v1.18、`SWITCH.md` §8 |
| F5 cron 计数 | 统一口径：切换前 21 条动作行，现值 22 条，保留 rag-stack 行 18 条；不改 crontab | `HANDOFF.md`、`SWITCH.md` §8、`ISSUES.md` S-393 |
| F6 损坏 Office 异常 | native 模式与 text 模式统一 `ArtifactError('artifact_office_unreadable', 422)`；两模式断言 | `4105190`；全量 check |
| F7 回退 runbook | 补 A–G 可执行段：服务回退、校验、恢复新产品、staging 索引、长期入口/cron、渠道边界；明确已演练/未演练 | `ROLLBACK.md` |

## 2. 验证结果

- 定向回归：`tests/product/test_wechat_file.py`、`test_artifact_reader_office.py`、`test_workflow_message_fallback.py`、`test_step17_settings.py`：**46 passed**。
- 全量：`./scripts/check.sh` = **746 passed + 54 passed**，EXIT=0（`check-g6-cleanup.log`；较上一轮 748 减少 5 个 test_voice、增加 3 个断言，净少 2）。
- UI：`tools/ui/audit.py` 5 档 × 20 页 = **100 项，`FAIL: 0`**（`ui-g6-cleanup.log`）；真实浏览器设置页 Provider 显示“Key 已设置”（`ui-provider-key-check.json`）。
- 生产：`kb-next.service`、`kb-next-gw.service` active；`/healthz` code 0；`/api/about` 1.0.0-rc.1 commit `4105190`；`/api/product/settings/channels` 微信 `running`；systemd 环境仅保留 `KB_AGENT_IM_INBOX`，无 `KB_ASR_*`；`diff -u` 模板/线上 = 0（`g6-cleanup-health.txt`）。
- S-386：生产库 `artifacts` 中已有该 Word 的 run artifact（`art_7ff4…`）；`im_inbox` 副本 sha256 与 digest 一致；`artifact_reader` 读 5581 字（G6 复核实测）；保留 `openclaw_weixin.py` 文件落盘、`kb_core.config` 收件箱路径、Office 读取。

## 3. 仍待完成（不写成 G6 通过）

1. 用户用真实微信重发一个 Word 文件复验（文字/图片已通过；无需重新扫码，除非重启导致登录态失效）。
2. 另一台电脑经飞牛桌面入口实测（本机只能验证 unix socket 200）。
3. 独立 G6 复核（g6-verifier 按修正后的分类重查；实施方不自判通过）；全量 check 目前由实施方跑，复核者需独立复跑或确认。
4. 用户最终确认；正式 `1.0.0` 和是否打 fpk 都等用户明确决定。
5. S-377 写作质量细抠、文件管理第三步不在本次 G6 收尾；语音如用户需要另立需求。
