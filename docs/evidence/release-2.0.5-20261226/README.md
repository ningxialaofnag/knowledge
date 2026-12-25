# 2.0.5 发布与本机升级记录（2026-12-26 07:25–07:35）

> 2.0.5 交付用户 07:16 点名的两件事：模型配置页大号「选择式」+ 全部 40 个内置 LLM 适配器（W-70 / S-584）；写作输入框右侧「模型设置」做明显可点的 34px 齿轮按钮（W-71 / S-585）。本文件不含密钥。

## 1. 版本与两包

- `kb_ver.sh` 2.0.4 → **2.0.5**（11 版本源 + 内置扩展/UPSTREAM）；CHANGELOG 2.0.5 写 W-70/S-584、W-71/S-585 + 已知 S-580/S-583；README/README.en/docs/README/安装文档 → 2.0.5，check 计数 → **1461+173**。
- 门禁：`kb_ver --check` ✓；`kb_release --check-docs` ✓；integrity OK；`kb-next/scripts/check.sh` **1461+173 passed，EXIT=0**；`secret_scan` 阻断 0/提示 2；`git diff --check` OK；`uv sync --frozen --offline` 元数据 2.0.5。
- 发布提交 **6f4e371f30634049b1ea3c4718663a9158073a3a**；注释 tag **v2.0.5**（tag 对象 `80b054f37a07e52d42027f4cb07b70fc2d0b7a5a`）。

| 包 | 字节数 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.5_all.fpk` | 87,569,862 | `9344d469a2be4c41802251b435671391b208accdebf6c6d5a9462968788b3c9b` |
| `dist/知识中枢-2.0.5-macOS.dmg` | 57,110,351 | `5522110aed3e0f10f4c4d5b60db5affded71da1af5d425c8b0d588f9f22f6ecf` |

- `deploy/build_fpk.sh` rc=0（载荷 3274）；`mac/installer/build.sh` rc=0（[build-fpk.txt](build-fpk.txt)、[build-dmg.txt](build-dmg.txt)）。

## 2. 推送/发行版

- Gitee：`628d5ceb..6f4e371f`（快进）+ tag v2.0.5；GitHub：`kb_gh_push.sh` main 6f4e371f + tags（[gh-push.txt](gh-push.txt)）。
- `scripts/kb_release.py`：GitHub 发行版 v2.0.5 id=497828304（两附件 ✓，清旧 v2.0.4 497807539）；Gitee 发行版 v2.0.5 id=1516363（两附件 ✓，清旧 v2.0.4 1516330）；`docs/下载.md` 重生成 2.0.5；三 ✓（[release-upload.txt](release-upload.txt)）。

## 3. 本机升级 2.0.4 → 2.0.5（官方自升级一次通过；W-67/W-68/W-69 全链路生效）

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.5-20261226/`（`data/` 534M + config.py + marker，0700；534M 里含 S-583 累积的 update backups）。
- `POST /api/update/check`（运行中的 2.0.4）：`current 2.0.4, latest 2.0.5, remote_commit=6f4e371f3063…（peeled 提交，W-68 生效）, local=cbcd177f…, newer, can_apply`。
- `POST /api/update/apply {confirm:true}` → 操作 **`20261226-073046-752f0f`**（[apply-response.json](apply-response.json)）：
  `fetching`（下载 Gitee v2.0.5）→ `checking`（预检）→ `updating`（切换程序文件；W-67 跳过悬空链接）→ `restarting` → **`done`，已升级到 2.0.5**（[self-update-status.json](self-update-status.json)）。替换后 pycheck 由新版本 2.0.5 的 `tools/pycheck.py` 执行（已跳 runtime，W-69），通过。
- 成功后 `/api/about` = **2.0.5 / 6f4e371f30634049b1ea3c4718663a9158073a3a**；`/api/version` 同；`/api/health` 200。
- 再 `POST /api/update/check`（2.0.5，带 W-68）：**`state=up_to_date, latest 2.0.5, update_available=false, remote_commit=local_commit=6f4e371f3063…`**（[post-update-check-status.json](post-update-check-status.json)）——一次升级即到位，无需二次校正。
- 数据/模型保留：`deepseek-flash`（默认）+ `deepseek-v4-pro`；provider deepseek 的 Key/地址原样；`provider-catalog` 40 个、含 Anthropic/Ollama；健康检查 200。

## 4. 生产 2.0.5 界面复核（Playwright，1440×900，只读打开/点击导航）

[prod-verify.txt](prod-verify.txt)：

- 旧壳 `/?page=settings#agent_model` → 模型 iframe：服务商下拉 **41 option = 常用 12 + 更多 28 + 自定义 1**；当前 `DeepSeek`、地址 `https://api.deepseek.com`、摘要「已配置 deepseek · 2 个模型 · 默认 deepseek-flash」；三个主输入框 **高 50px**；无 `#agentProjection`（旧 worker 投影卡不再显示）。截图 [prod-settings.png](prod-settings.png)。
- `/?page=agent` 写作页：`#modelManage` = **98×34px、13px、文字「模型设置」、elementFromPoint 命中自身**；`#modelSelect` = 192×34、启用、选项「默认（继承系统设置）」+ 两个 DeepSeek 模型。截图 [prod-writing.png](prod-writing.png)。
- 点击「模型设置」→ 顶层 URL `http://127.0.0.1:8765/?page=settings#agent_model`，`.set-panel.on=["agent_model"]`，iframe `src=/agent-settings?embed=1&only=agent#agent_model` 已加载（[prod-settings-after-click.png](prod-settings-after-click.png)）；**控制台 0 错误**。

## 5. 边界/遗留

- 本轮只发布 2.0.5 并升级本机（唯一生产）；未动 NAS；未改待决项 S-566 B / S-573 / S-561 / S-580 / S-583。
- 本机升级前备份 `...-backup-pre-2.0.5-20261226/` 保留；`data/update/backups/` 仍只增不减（S-583，未修，本轮未删）。
- 当前生产：**2.0.5 / 6f4e371f**，`/api/update/check` = **up_to_date**，模型配置（deepseek-flash 默认、deepseek-v4-pro）与数据保留。
