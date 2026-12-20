# 第 20 步 · G6 独立复核（暂停记录）

- 复核者：g6-verifier（独立复核子会话，非实施者）
- 复核时间：2026-12-20 16:14–16:20 CST（约 6 分钟，只读）
- 复核对象：`/vol2/@appdata/trim.knowledgehub/kb-next`，HEAD `ab20520`（复核中途实施方提交 `2523fb0`，仅测试行宽 + 文档 + check 日志，未动运行代码；生产 `/api/about` commit 仍为 `ab20520`）
- **状态：已按用户 2026-12-20 最新指示暂停。本记录不给出 `pass` 结论，也不构成 G6 通过依据。**
- 原始临时校验脚本与输出保留在 `/tmp/g6_*`。

## 1. 结论（verdict）

**暂停 / 未判定（不是 pass）。** 复核进行中被用户叫停，要求“不要再继续验证或给出通过结论”。同时用户已明确指出：**自定义本地 Whisper 与改造微信适配器属于越界方案**，相关项记录为问题，不能作为通过依据。

- 已查明的会阻止 G6 通过的问题见第 3 节 R1/R2（越界方案，blocker）及 F1–F4（medium）。
- 未完成/未验证项见第 5 节；其中用户最终确认、另一台电脑飞牛入口实机验收、用户真实微信语音/文件复验均未完成。

## 2. 已实测通过的事实（仅记录，不等于 G6 通过）

| 项 | 实测结果 |
|---|---|
| systemd | `kb-next` enabled/active（16:11:26 起）、`kb-next-gw` enabled/active（15:43:19 起）；`kb-app`/`kb-api`/`kb-gw` disabled/inactive |
| 端口 | 仅 `127.0.0.1:8765` 监听（PID 370547）；8766/8767 无监听 |
| 入口 socket | `curl --unix-socket .../rag-stack/run/kb.sock http://localhost/app/trim.knowledgehub/api/about` = 200（version 1.0.0-rc.1）；`/writing` = 200，75,490 字节，引用 `/app/trim.knowledgehub/api/chat/*` |
| 产品 API | `/healthz` 200 `code:0`；`/api/about` commit `ab20520`；`/api/version` prod `1.0.0-rc.1`；`/api/knowledge/overview` docs=5818、chunks=107733（切换时 107716，说明旧 worker 持续入库）；`/admin/`、`/api/v1`、`/mcp`、`/api/im/status`、`/api/update/check` 均 404 |
| appcenter | `sudo -n /usr/trim/bin/appcenter-cli status trim.knowledgehub` = `running` |
| 旧 worker | `logs/.conv_sync.heartbeat` 16:14:01、16:18:01 两次读取均持续更新；`logs/` 下 night/wb_files/collect/dirsync 等日志 16:20 仍在写 |
| 旧 worker cron | 切换前备份 `trim-kb.cron` 21 条动作行，现 22 条：仅旧 health_guard、doctor、restart_app 3 条改指 kb-next，新增 1 条产品数据备份；其余 **18 条 rag-stack 行逐字未改**。kevin 用户 crontab 无旧 KB 行 |
| 渠道 | `/api/product/settings/channels`：`channels=1`，`openclaw-weixin` 状态 `running`、polling=true；入站白名单 1 人；`legacy_bridge={checked:true, reachable:false, reason:ConnectError}`；无旧 Node 桥/旧 api_server 进程 |
| 产品数据 | `product_conversations=248`（247 条 legacy + 1 条新会话）；迁移报告 247 会话/1577 消息/6 附件、0 跳过、1 条旧附件缺失已如实报告；旧 `data/agent/agent.db` sha256 仍为 `7ea7957f…`（迁移前后一致）；materials 7 项 / archive 3 / artifacts 7（`old_unchanged=true`） |
| 备份 | `kb-backups/product-switch-20261220/`：old-data 归档 sha256 `795f1a11…`、old-sources `425497a3…` 均与记录一致（现场重算匹配）；manifest 文件数/字节数 15450/1,078,004,368、7396/10,268,544,145、107/16,871,690 与文档一致；旧 unit/cron/`trim-app-ctl`/app `cmd/main` 备份存在 |
| 回退能力 | 旧三单元文件仍在（ExecStart 指向 rag-stack）；`trim-app-ctl` 与 `/var/apps/trim.knowledgehub/cmd/main` 已指向 kb-next/kb-next-gw；`ROLLBACK.md` 与 `rollback-drill.log` 数据自洽（旧 `/api/about` commit `c57e8ced` 与 `old-git-head.txt` 一致，旧↔新 23 秒往返，心跳 15:42:01→15:43:01 连续） |
| 暂缓项 | `/api/upload`、`/api/fs/tree`、`/api/fs/upload`、`/api/fs/mkdir`、`/api/fs/rename`、`/api/ingest/trigger`、`/api/inbox`、`/api/dirsync`、`/api/graph/node` 实测 GET/POST 均 404；图谱只换数据接入，universe 静态页自第 16 步后仅前缀修复，无样式改版提交 |
| 未打 fpk / 未推镜像 | 未发现 2026-12-19 之后新建的 `.fpk`（现存最近为 12-13 旧包）；`kb-next` 无任何 git remote；`rag-stack` 的 `gitee/main` 仍停在 12-16，HEAD 12-19，无外推迹象 |
| 渠道修复定向测试 | 实跑 `pytest tests/product/test_wechat_file.py test_artifact_reader_office.py test_voice.py test_workflow_message_fallback.py` = **40 passed** |
| 附件实测 | 从生产 `im_inbox` 读取用户失败过的 34,036 字节 docx，`read_artifact_content` 提取正文 **5581 字**（与证据一致）；xlsx/pptx 最小样本可提取；损坏 docx 在 text 模式返回 `ArtifactError` |
| 路径安全 | `_save_inbox_file('../../etc/passwd')` 等 7 组恶意名实测全部落在临时 inbox 内（basename+白名单清洗+时间戳随机前缀），文件权限 0600、目录 0700；下载前已有 `_product_precheck_allows` 白名单预检，未授权发送者不触发落盘 |
| 语音实测 | 用生产库 `monitoring_messages` 中真实 2.8 秒 SILK 语音（base64 6447）实跑 `ProductVoiceService`：转写 `能看着我发的这个图片吗?`，推理 4.6 秒（冷加载 1.5 秒，总 7.6 秒）；模型已在生产 16:11:35 加载（journal: `Local ASR model loaded: faster-whisper-small`） |
| UI 只读巡检 | `rag-stack/venv/bin/python tools/ui/audit.py --url http://127.0.0.1:8765/ --quick --out /tmp/g6-ui-audit` = 3 档视口 × 20 页 = **60 项，`FAIL: 0`**，覆盖写作页与设置六个智能体节；输出在 `/tmp/g6-ui-audit`（未写仓库） |
| 界面证据 | 实看 `ui-agent-settings-fnos.png`（fnOS 顶壳、设置六个智能体节可见）与 `ui-writing-embed.png`（新写作页） |

## 3. Findings

| ID | 严重度 | 问题 | 证据 | 必须修复项 |
|---|---|---|---|---|
| **R1** | **blocker（按用户指示）** | 语音链路引入**自定义本地 Whisper**（`ProductVoiceService` + `faster-whisper-small` + `pilk`/ffmpeg，新增 `src/langbot/pkg/product/voice.py` 187 行，改 `workflow.py`、`build_app.py`、`pyproject.toml`/`uv.lock`），已上生产。用户 2026-12-20 明确其为**越界方案**。 | 提交 `2972f8a`；生产 systemd 增加 `KB_ASR_*`；实测 ASR 可用。越界不等于功能不可用，但**不得作为 G6 通过依据**。 | 按用户后续指令决定撤回或改走批准方案；在此之前 G6 不可通过。 |
| **R2** | **blocker（按用户指示）** | 改造**微信适配器**（`openclaw_weixin.py` 增加 `_save_inbox_file` 落盘 `im_inbox`，`artifact_reader.py` 增加 docx/pptx/xlsx 读取，`kb_core/config.py` 恢复 `AGENT_IM_INBOX`/`AGENT_ATTACH_DIR`），提交 `fb219a8`，已上生产。用户 2026-12-20 明确其为**越界方案**。 | `git show fb219a8`；生产 unit 增加 `KB_AGENT_IM_INBOX`；实跑 40 个定向测试通过、docx 5581 字、路径安全。**不得作为 G6 通过依据**。 | 按用户后续指令决定撤回或改走批准方案；在此之前 G6 不可通过。 |
| F1 | medium | 语音转写**失败/不可用时没有用户可读提示**：`transcribe_data_url` 返回空串，`merge_voice_transcript('[语音]','')` 仍为 `[语音]`，仅日志记 `Voice transcription failed`；下载失败的语音更只给英文 `[Voice]`（`openclaw_weixin.py` converter）。用户仍会得到“听不懂”的体验。 | 实测坏音频：返回 `''`、文本 `[语音]`；缺模型返回 `''`；代码路径 `workflow.py:922-932`、`voice.py`、`openclaw_weixin.py:269`。 | 明确可读失败提示（例如“语音转写失败，请重发或改用文字”）并补测试。 |
| F2 | medium | **部署模板漂移**：生产 `/etc/systemd/system/kb-next.service` 多出 5 行 `KB_ASR_LANGUAGE` / `KB_AGENT_IM_INBOX` / `KB_ASR_THREADS` / `KB_ASR_MODEL` / `KB_ASR_ENABLED`，仓库 `deploy/systemd/kb-next.service` 未同步（16:10 直接改系统文件后未提交）。 | `diff -u deploy/systemd/kb-next.service /etc/systemd/system/kb-next.service` 显示上述 5 行只存在于 `/etc`；证据只有 `kb-next.service.*.txt` 留档。 | 把线上 unit 变更回写到 `deploy/systemd/` 并提交；否则重装/搬家后收件箱与语音修复静默失效。若按 R1/R2 撤回，则同步删除这些配置。 |
| F3 | medium | 设置→模型 Provider 始终显示“未设置 Key”：前端读 `p.api_key_set`，后端返回 `api_keys_set`（`api_key_count:1, api_keys_set:true`）。截图 `ui-agent-settings-fnos.png` 正显示“未设置 Key”，与实际不符。 | API 响应 `/api/product/settings/models/providers`；`settings-agent.js:60`。 | 对齐字段名（或后端补字段），补一条契约断言。 |
| F4 | medium | 文档前后矛盾/过期：`docs/HANDOFF.md` 仍写“旧系统：rag-stack 0.0.109 仍运行…8765/8767 仍在”，且“下一步”仍要求用户“用新版本微信扫码登录”（同页已写微信已登录、文字/图片通过）；`docs/施工计划-第二步智能体改版.md` 表头仍为“现网 rag-stack 0.0.109，继续运行”“待微信扫码/真实收发、回退演练与用户确认”，而扫码与回退演练已完成。 | HANDOFF 第 1 节“旧系统”与“下一步”；施工计划第 1 节表头与第 104 行。 | G6 收尾前统一为“切换后”事实状态，删除已完成的待办。 |
| F5 | low | “旧 worker 15 条 cron 保持不动”计数口径与实际不符且不可复现：旧 `trim-kb.cron` 21 条动作行，仅 3 条主站守护被替换，实际保留的旧 rag-stack 行 **18 条**（新文件 22 条动作行 = 18 旧 + 4 新）。`post-switch-state.txt` 的 `worker cron lines: 15` 无计算口径。 | 备份 `trim-kb.cron` 与当前 `/etc/cron.d/trim-kb` diff；`docs/cron-inventory.md` 21 行清单。 | 修正文档数字或写明“15”的筛选口径；“全部旧 worker cron 保留”这一事实成立。 |
| F6 | low | `read_artifact_content` 的 `mode='native'` Office 分支未包 `try/except`：损坏 docx 在 text 模式抛 `ArtifactError`，native 模式抛裸 `BadZipFile`，错误口径不一致。 | 实测 `corrupt native raises BadZipFile`；`artifact_reader.py` office 分支。 | 与 text 分支一致包装为 `ArtifactError`。 |
| F7 | low | `ROLLBACK.md` 是演练记录而非可直接照抄的命令清单（只写“按手册 14.2 节继续处理知识数据”），缺保存/恢复索引、切回旧 unit 的逐条命令与校验点。 | `docs/evidence/step-20/ROLLBACK.md` 全文；手册 14.2。 | 把演练用到的实际命令补成可执行 runbook。 |

> 备注：复核中途 16:14 发现 `tests/product/test_workflow_message_fallback.py` 工作区未提交改动（行宽修复），16:16 实施方已提交 `2523fb0`（含 `check-g6.log`：748 passed + 54 passed），逐字核对仅测试/文档变更，未影响运行代码。不是缺陷，但复核基线从 `ab20520` 移到了 `2523fb0`。

## 4. 实际运行过的命令与关键输出（节选）

```bash
# 状态
systemctl is-active kb-next.service kb-next-gw.service kb-app.service kb-api.service kb-gw.service
# active active inactive inactive inactive
systemctl is-enabled ...            # enabled enabled disabled disabled disabled
ss -ltnp | grep -E ':(8765|8766|8767)\b'
# LISTEN 127.0.0.1:8765 python pid=370547
sudo -n /usr/trim/bin/appcenter-cli status trim.knowledgehub   # running

# 产品接口
curl -fsS http://127.0.0.1:8765/api/about
# {"commit":"ab20520",...,"version":"1.0.0-rc.1"}
curl -fsS http://127.0.0.1:8765/healthz | head -c ...   # code:0
curl -fsS http://127.0.0.1:8765/api/knowledge/overview  # docs=5818 chunks=107733
curl -s -o /dev/null -w '%{http_code}' --unix-socket .../run/kb.sock \
  http://localhost/app/trim.knowledgehub/writing              # 200

# 旧 worker / cron
cat /vol2/@appdata/trim.knowledgehub/rag-stack/logs/.conv_sync.heartbeat
# 2026-12-20 16:18:01
diff -u .../units-and-cron-20261220/trim-kb.cron /etc/cron.d/trim-kb
# 仅 health_guard/doctor/restart_app 3 行改指 kb-next，新增 1 行产品备份；其余 18 行未变
sha256sum .../data/agent/agent.db   # 7ea7957f...（未变）

# 备份
sha256sum .../20261220_151236_old-data/payload.tar.gz     # 795f1a11...
sha256sum .../20261220_151402_old-sources/payload.tar.gz  # 425497a3...（后台完成）
# manifest：15450 / 1,078,004,368；7396 / 10,268,544,145；107 / 16,871,690

# 定向测试 + 实测
.venv/bin/python -m pytest -q tests/product/test_wechat_file.py \
  tests/product/test_artifact_reader_office.py tests/product/test_voice.py \
  tests/product/test_workflow_message_fallback.py      # 40 passed
.venv/bin/python /tmp/g6_docx_check.py   # total_chars 5581；xlsx/pptx ok；corrupt raises ArtifactError
.venv/bin/python /tmp/g6_asr_check.py    # REAL_ASR '能看着我发的这个图片吗?' secs 4.6；BAD_ASR '' -> '[语音]'
KB_AGENT_IM_INBOX=/tmp/g6-inbox .venv/bin/python - <<'PY'  # 7 组路径穿越名均落在 inbox，0600
PY

# UI
rag-stack/venv/bin/python tools/ui/audit.py --url http://127.0.0.1:8765/ --quick --out /tmp/g6-ui-audit
# pages_checked=60 profiles=3 failures=0  == FAIL: 0 ==

# 部署模板漂移
diff -u deploy/systemd/kb-next.service /etc/systemd/system/kb-next.service
# 仅线上多 5 行 KB_ASR_*/KB_AGENT_IM_INBOX（EXIT=1）
```

## 5. 未验证项与原因

- **另一台电脑经飞牛入口实机验收**：本会话只能验证本机 unix socket 200；无法代表另机浏览器/桌面实测。
- **用户真实微信复验（语音/文件）**：未再要求用户扫码或发消息；本次用生产库中真实 SILK 语音与真实 docx 做了独立实测，但不等于微信端到端收发复验；文字/图片此前已由用户确认通过。
- **用户最终确认**：未完成（按约定不属于代码缺陷，但为 G6 未完成项）。
- **生产知识数据的实际恢复演练**：只验证了切换前备份哈希、清单与旧 Agent DB 未变；未在真实生产数据上执行“新系统已写知识数据后按备份恢复”的破坏性演练（按要求不在生产数据上做破坏性测试）。回退演练（23 秒往返）已完成并自洽。
- **完整 `./scripts/check.sh`**：由实施方在 16:16 运行并留 `docs/evidence/step-20/check-g6.log`（748 passed + 54 passed）；我只独立跑了渠道相关 40 个定向测试，没有重跑全量。
- **系统生命周期 start/stop/restart**：只核对 `trim-app-ctl`、`cmd/main` 指向与 appcenter status，未实际执行 stop/start（避免打断线上）。
- **越界项后续处置**：按用户叫停指示，暂停继续验证，等待后续指令。

## 6. 当前建议

1. 等待用户对 R1/R2（自定义 Whisper、微信适配器改造）给出处置意见；在此之前 **G6 维持未通过**。
2. 修复 F2（部署模板漂移）与 F4（HANDOFF/计划过期状态），恢复文档与现网一致。
3. F1/F3/F5/F6/F7 按需在恢复复核后处理。
4. 剩余未完成项：另机飞牛入口、用户真实微信语音/文件复验、用户最终确认。
