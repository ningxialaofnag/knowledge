# 第 20 步 G6：渠道附件读取与语音转写修复

时间：2026-12-20 16:11–16:12 CST
版本：`1.0.0-rc.1`，生产 `/api/about` commit `2972f8a`

> **2026-12-20 16:45 纠偏**：本文件的“语音”部分（S-387）属计划外能力，已按第 20 步纠偏清理（`27bb599`）；当前生产不再加载 `ProductVoiceService`，也没有 `KB_ASR_*` 环境或 `faster-whisper`/`pilk` 依赖。文件部分（S-386）保留，仍按手册第 15 步计划内必需项执行；本文件中的语音记录只作历史追溯，不代表当前能力。

## 1. 用户复验反馈（G6 进行中）

- 文字：「你好」通过。
- 图片：通过，模型能看清并复述。
- 语音：只到边界，模型说无法翻译——缺少语音转文字。
- Word 文件：只到元数据；模型能读到文件名、格式、大小，但读不到正文。
  - 失败运行：`workflow_executions` 15:52（file），`monitoring_messages` 记录文件 `古典吉他智能谱务系统-整改手册.docx`，34036 字节。
  - Agent 自述：`langbot_read_input_attachment` 返回「该文件类型无法由模型读取」，`doc_read` 按文件名找不到。

## 2. 根因

1. **文件正文**
   - 旧 Node 桥把微信图片/文件下载到 `data/agent/im_inbox`；新 OpenClaw 适配器只把媒体作为内存附件传递，不落可读目录。
   - `kb_core.config` 迁出时未保留 `AGENT_IM_INBOX` / `AGENT_ATTACH_DIR`，`doc_read` 的允许根为空。
   - `read_artifact_content` 只支持图片、PDF、UTF-8 文本；docx/xlsx/pptx 一律判为「模型无法读取」。
2. **语音**
   - 旧 Node 桥也只透传上游 `voice_item.text`，没有本地 ASR；本次语音只有 SILK 音频。
   - 新通道把语音作为附件交给 Agent，路由链没有转写步骤，Agent 无法听到音频。

## 3. 修复

### 文件
- `OpenClawWeixinAdapter` 在 `KB_AGENT_IM_INBOX` 有值时把入站图片/文件按旧桥口径落盘：`<毫秒>-<6位随机>-<原名>`，目录 0700、文件 0600；测试/未配置时不落盘。
- `kb_core.config` 恢复 `AGENT_IM_INBOX` / `AGENT_ATTACH_DIR`（环境变量 `KB_AGENT_IM_INBOX` / `KB_AGENT_ATTACH_DIR`）。
- `read_artifact_content` 增加 docx/pptx/xlsx 文本提取（表格、幻灯片、工作表；`max_chars` 切片仍生效）。
- systemd `kb-next.service` 增加 `KB_AGENT_IM_INBOX=/vol2/@appdata/trim.knowledgehub/rag-stack/data/product/im_inbox`。
- 已把用户之前失败的 Word 从 `monitoring_messages` 恢复落入收件箱，并用 `doc_read` 实测读回 5581 字（文件保留在收件箱，供后续追问）。

### 语音
- 新增 `ProductVoiceService`（`src/langbot/pkg/product/voice.py`）：
  - 本地 `faster-whisper 1.2.1`（`faster-whisper-small`，int8，4 线程），模型目录 `/vol2/@appdata/trim.knowledgehub/models/asr/faster-whisper-small`。
  - SILK 经 `pilk 0.2.4` + ffmpeg 转 16k 单声道，再转 numpy 送入模型（避开当前 PyAV 19 的 `metadata_errors` 不兼容）。
  - 默认 `language=zh` + 简体中文提示词，避免输出繁体。
  - 启动时后台加载模型，失败不影响主站；转写失败/缺模型时保留 `[语音]` 兜底。
- `WorkflowService._execute` 在 `message_chain` 含 Voice 时先转写，再合并为 `trigger.text` 供意图分流与 Agent 使用；语音单聊/混排文本均有合并规则。
- 依赖写入 `pyproject.toml` / `uv.lock`；systemd 增加 `KB_ASR_MODEL`、`KB_ASR_ENABLED=1`、`KB_ASR_LANGUAGE=zh`、`KB_ASR_THREADS=4`。
- 真实 2.78 秒 SILK 语音实测转写「能看着我发的这个图片吗?」，转写约 3.1 秒（模型已加载后）；启动日志 `Local ASR model loaded: faster-whisper-small (0.8s)`。

## 4. 测试

- `tests/product/test_wechat_file.py` 26 passed（含文件落收件箱）。
- `tests/product/test_artifact_reader_office.py` 4 passed。
- `tests/product/test_voice.py` 5 passed。
- `tests/product/test_workflow_message_fallback.py` 5 passed。
- 真实 Word 34036 字节 → `read_artifact_content` 文本 5581 字；`doc_read` 按文件名读回 676 字（max_chars=500 截断）。
- 服务重启后 `/healthz` 200，`/api/about` commit `2972f8a`，微信通道 `running`，无需重新扫码。

## 5. 界面核对（用户「没切过来」反馈）

- 2026-12-20 16:12 从飞牛桌面重新点「知识中枢」图标，在 fnOS 内实际加载：
  - 顶壳：`https://192.168.1.18:5667/app/trim.knowledgehub/?page=settings#agent_model`
  - 内嵌写作页：`https://192.168.1.18:5667/app/trim.knowledgehub/writing?embed=1`
  - 设置页顶部确有「智能体」分组：模型 / 对话助手 / 渠道 / 流程与角色 / 插件与 Skill / 权限与出站。
- 截图：`docs/evidence/step-20/ui-agent-settings-fnos.png`（系统设置→模型）、`ui-writing-embed.png`。
- 结论：当前 NAS 实际服务是新壳；旧「对话框样式」是手册 12.1 约定暂用旧写作页的版式，并非旧 Flask 页面。若用户仍看到旧界面，优先确认是否为切换前打开的旧标签/缓存；要求彻底重做写作页版式，单列后续 UI 项。

## 6. 待办

- 用户复验：重新发语音、图片、文件各一条，确认在微信内看到正文和语音转写结果。
- 语音转写结果在日志中只记长度/耗时，不记原文；原文仅进会话。
- 完整回归 `scripts/check.sh` 与 G6 独立复核仍待执行。
