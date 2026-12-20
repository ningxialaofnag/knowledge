# 第 20 步纠偏开工卡（G6 收尾）

- 日期：2026-12-20
- 当前步骤 / 门禁：**第 20 步 / G6**（生产核心与网关已切换；本轮按用户继续指令做 G6 纠偏收尾，不重新切换，也不重画方案）
- 用户指令：2026-12-20 16:36“好吧，那就继续吧。”——用户已明确继续，不依赖界面按钮。

## 1. 施工依据

- 方案 v1.2：§9（WBS 第 20 步“正式切换与旧系统退役”）、§10.2（G6 通过条件与用户确认）、§10.4（项目纪律）、§2.3（明确不做：文件管理第三步、知识图谱样式）
- 开发手册 v1.2：§14.2（第 20 步：正式切换与 G6；回退）、§11.4（第 15 步微信入站 FILE 是计划内必需项）、§11.5（文件/附件验收）、§0.5 M11（ArtifactService 是附件唯一持久存储）、M15（不推镜像、不主动打 fpk）
- 施工计划 v1.17：§0（开工硬闸门六项）、§6（每步统一流程）、§4 第 20 步表项、§7（变更控制）
- 当前口径：S-386 是计划内必需项；S-387 是计划外待清理；G6 的 R2“微信入站文件修复越界”按上述条款纠正。

## 2. 本步允许范围

只做第 20 步 G6 纠偏收尾，允许改动以下文件/配置：

1. **清理计划外 S-387（本地 Whisper/语音转写）**
   - 删除 `src/langbot/pkg/product/voice.py`、`tests/product/test_voice.py`。
   - `src/langbot/pkg/api/http/service/workflow.py`：只移除语音转写导入与分支；保留 S-386 的微信文件/附件链路。
   - `src/langbot/pkg/core/stages/build_app.py`：只移除 `ProductVoiceService` 的导入、初始化与 warmup。
   - `pyproject.toml`、`uv.lock`：移除 `faster-whisper`、`pilk` 两个 S-387 依赖；不改其它依赖。
   - `/etc/systemd/system/kb-next.service` 与 `deploy/systemd/kb-next.service`：移除 `KB_ASR_*`，保留 `KB_AGENT_IM_INBOX`，并使线上 unit 与仓库模板逐字一致。
   - 清理只被 S-387 使用的本机模型目录/临时 ASR 环境（确认无其它引用后）；只记录，不把模型目录写进 git。
2. **保留并核对 S-386（计划内第 15 步文件修复）**
   - 保留 `openclaw_weixin.py` 的入站文件落盘、`artifact_reader.py` 的 Office 文本读取、`kb_core/config.py` 的 `AGENT_IM_INBOX`/`AGENT_ATTACH_DIR`。
   - 按手册 §11.4/§11.5/M11 核对渠道入站文件主链是否落到 ArtifactService；若发现计划内实现错误，只修该处并补证据，不撤 S-386。
3. **关闭 G6 发现（在计划内）**
   - F2：部署模板与线上 unit 同步（见上）；证据记录 diff=0。
   - F3：`src/langbot/static_user/ui-v2/settings-agent.js` 的 Provider Key 状态字段与 `/api/product/settings/models/providers` 的 `api_keys_set` 对齐，并补契约断言。
   - F4：`docs/HANDOFF.md`、`docs/施工计划-第二步智能体改版.md` 及本步证据中与现网不符的状态行统一为切换后事实。
   - F5：修正“旧 worker 15 条 cron”的计数口径，按实际核对结果写成确定的计数/口径；不改 crontab。
   - F6：`src/langbot/pkg/storage/artifact_reader.py` 的 Office `native` 分支与 `text` 分支一致包装 `ArtifactError`；补坏文件用例。
   - F7：`docs/evidence/step-20/ROLLBACK.md` 补为可直接照抄的回退命令清单与校验点（不改已完成的回退演练事实）。
   - F1：随 S-387 清理失效，不再实现语音失败提示；在证据中说明。
4. **记录与验收材料**
   - 新增/更新 `docs/evidence/step-20/` 下纠偏证据、`docs/ISSUES.md`、`docs/HANDOFF.md`；R2 用纠偏记录纠正，不篡改原 `review-g6.md` 的历史结论。
   - 完成后重跑验收、交独立 G6 复核；独立复核通过前不写 G6 通过。

## 3. 本步明确不做

- 不重画方案、不换主链路、不改 v1.2 方案/手册正文、不推翻已完成步骤。
- 不实现或重新引入任何语音/ASR 功能；不把语音转写当作本步成果。
- 不撤 S-386，不回退微信入站文件修复。
- 不改文件管理第三步、不做写作细抠 S-377、不做知识图谱样式改版。
- 不改、不停、不迁移旧知识维护 worker；不改旧数据/旧库/旧快照；不在生产数据上做破坏性恢复测试。
- 不切回旧系统重做生产切换；不重新扫码（渠道已登录，文件复验由用户发消息）。
- 不打 fpk、不推 Gitee/GitHub 镜像、不开始新功能。
- 不自行宣布 G6 通过；用户最终确认和另一台电脑飞牛入口实测不在本步代做范围。

## 4. 验收方法 / 命令

1. 清理验证：`grep -RInE 'ProductVoiceService|KB_ASR|faster-whisper|faster_whisper|merge_voice_transcript'` 对源码/配置/依赖无残留；`tests/product/test_voice.py` 不存在。
2. 定向回归：`tests/product/test_wechat_file.py`、`test_artifact_reader_office.py`、`test_workflow_message_fallback.py`、`test_step17_settings.py` 通过；补坏 docx `native` 模式、Provider Key 契约用例。
3. 全量：`./scripts/check.sh` 退出 0；保留日志与计数。
4. 部署一致性：`diff -u deploy/systemd/kb-next.service /etc/systemd/system/kb-next.service` 无差异；`systemctl show`/证据记录 `KB_ASR_*` 已消失、`KB_AGENT_IM_INBOX` 保留；`kb-next.service`、`kb-next-gw.service` active。
5. 生产冒烟：`/healthz`、`/api/about`、`/api/version`、`/api/product/settings/models/providers`、用户壳设置页/写作页、微信通道状态；重启后记录证据。
6. 界面：改了 `settings-agent.js`，按项目规矩跑 `tools/ui/audit.py`（多档视口）并保留 `FAIL: 0`；如可行，用真实设置页确认 Provider 显示“Key 已设置”。
7. 诚实边界：微信 Word 文件复验、另一台电脑飞牛入口、用户最终确认仍列为 G6 待办，未完成前不得写成通过。

## 5. 计划外 / 待确认事项

- **S-387**（本地 Whisper/语音转写）：计划外，本轮清理；若用户以后需要语音，另立新需求并按 §0/§7 先改计划。
- **S-386**（第 15 步微信入站文件修复）：计划内必需，保留；只按手册核对 M11 与修实现缺陷。
- **S-390**（开工纪律）：已登记；本开工卡是其后的执行动作。
- **S-377**（写作质量细抠）、**文件管理第三步**：不在本轮 G6 收尾；按用户原指示分别后置/暂缓。
- 另机飞牛入口、用户微信文件复验、用户最终确认：属于 G6 剩余人工验收，等待用户/另一台电脑，不由实施方代替。

## 6. 前置核对

- `git status --short`：开工时只有未跟踪的 `docs/evidence/step-20/review-g6.md`（上一轮复核历史记录）。
- 当前生产：`kb-next.service`、`kb-next-gw.service` active；`127.0.0.1:8765`；版本 `1.0.0-rc.1`。
- 本开工卡提交前不改代码、不改线上配置、不发起复核。
