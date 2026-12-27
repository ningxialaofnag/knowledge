# 搬家后 macOS 生产恢复（2026-12-27）

无产品代码改动，无新版本。搬家后核对与恢复记录，最终版本仍为 2.0.72。

## 现象

- 新机 `kevin-mac-mini.local`，macOS 26.7.5（arm64），`/Applications/知识中枢.app` 已是 2.0.72。
- 仓库 `/Users/kevin/知识中枢`：`sync-055` 干净，HEAD `a93ba5d77`（`v2.0.72` 标签之后 6 条 A-10 追加提交），Gitee `main` 同 hash。2.0.72 的 DMG/ZIP/FPK 哈希与发布清单一致，A-10 证据目录都在。
- 但 `8765/8766/8767/8768/8770/8771` 全未监听，无知识中枢进程；`~/Library/Application Support/知识中枢` 整个目录不存在（搬家未带过来）。搬家前日志显示代码与运行时就在该目录。
- 丢失的是应用级目录：官方 payload、`runtime/`（Python 3.12.16、两套 venv、向量模型）与 `知识存储位置.txt` 指针都缺。知识数据 `~/知识中枢资料`（811M，239 篇文档）仍在。
- 备份卷 `/Volumes/备份/Home/Library/Application Support/知识中枢/runtime` 是 2026-12-26 的快照，只有运行时、没有 2.0.72 payload，且缺 2.0.72 新依赖。

## 恢复步骤

1. 只读挂载本机 `dist/知识中枢-2.0.72-macOS.dmg`（SHA-256 `a166204085723b1f2529879a93d593e85a616bd4755b43015e170d289e336799`，与本次发布 `artifacts-sha256.txt` 一致），确认 payload `config.py` 的 `VERSION` 为 `2.0.72`（2968 个文件）。
2. 用 `rsync -a` 把 payload 铺进 `~/Library/Application Support/知识中枢/`；代码来自本机 2.0.72 官方发行包，不用备份里的旧代码。
3. 用 `hv` 把备份卷 `runtime/` 原路径 `rsync -a` 回 `~/Library/Application Support/知识中枢/runtime/`（2.6G、37s、峰值内存 0.11G、退出 0）。`venv` / `agent-venv` 的绝对路径 symlink 因此仍然有效，两个 Python 均报 3.12.16。
4. 恢复 `知识存储位置.txt`，首行为 `/Users/kevin/知识中枢资料`（与知识根内 `.knowledgehub-root.json`、`系统数据` 结构一致）。
5. 运行 `mac/install.sh --check`：Python、两套 venv、向量模型 ✓；缺 `Vision`/`Quartz`。按 `deploy/requirements-agent.txt` 的版本 `13.1` 给 `agent-venv` 补装 `pyobjc-core / pyobjc-framework-cocoa / coreml / quartz / vision`，再检全部 ✓（`check_rc=0`）。
6. 打开 `/Applications/知识中枢.app`；桌面壳 `AppShell.swift` 用 `KB_HTTP_PORT=8765 / RAG_API_PORT=8766 / KB_LEGACY_PORT=8767 / KB_AGENT_PORT=8768` 调 `mac/kbctl start`。四个服务全部就绪。
7. 用 macOS System Events 加入登录项：`知识中枢 | /Applications/知识中枢.app | hidden=false`。未做真实重启/重新登录验证。
8. 发现搬家同样漏了 `~/.config/knowledgehub`（备份卷 `/Volumes/备份/Home/dotfiles/.config/knowledgehub` 有、新机不存在，内含 `git-credentials`、`gitee-token`、`github_pat`、`gh_deploy_key` 等）。整目录 `cp -Rp` 回 `~/.config/knowledgehub`，目录 700、密钥文件 600；未打印任何内容。
9. 凭据补回后重推：Gitee 用 git 自带 store helper 指定恢复出的 `git-credentials`，`a93ba5d77..53f1b0464 sync-055 -> main`；GitHub 用 `scripts/kb_gh_push.sh` 的 SSH over 443 通道，`a93ba5d77..53f1b0464 sync-055 -> main`，tag 已是最新。

## 验收（2026-12-27 21:43 CST）

| 项目 | 结果 |
|---|---|
| `/api/about` | `version=2.0.72`，`ok=true` |
| 四服务 `/health` | 8765=200、8766=200、8767=200、8768=200 |
| `mac/kbctl status`（带 App 的 8767/8768 端口环境） | app 8767、api 8766、agent 8768、gateway 8765 全部正常 |
| `/api/stats` | docs=239、chunks=28629、nodes=1443、edges=6354、workdocs=239 |
| `/api/search?q=国电电力北京分公司&k=3` | hybrid，count=3，bm25_ready=true |
| 首页 `/` | HTTP 200（663,450 字节） |
| App 启动后 `app.log` | 21:42 起 ERROR/Traceback = 0 |
| 登录项 | 知识中枢 → `/Applications/知识中枢.app` |
| 两端镜像 | Gitee `main` = `53f1b0464`；GitHub `main` = `53f1b0464`（`kb_gh_push.sh` 自检：远端 main 与本地 HEAD 一致） |

## 冷启动复验（2026-12-27 21:45 CST）

- 先 `osascript` 让 App 正常退出：桌面壳 `applicationWillTerminate` 调 `stopOwnService()`，App 进程与四个服务全部退出，8765–8768 均无监听、无残留进程。
- 再 `open -na /Applications/知识中枢.app` 从零冷启动：**8 秒**四服务全部就绪（8765 网关、8766 API、8767 旧站、8768 智能体）。
- `/api/about`：`version=2.0.72`、`ok=true`；`/api/stats`：docs=239、chunks=28629、nodes=1443、edges=6354。
- `/api/search?q=国电电力北京分公司&k=3`：hybrid，count=3，bm25_ready=true。
- 冷启动后 `app.log`：ERROR/Traceback = 0；`agent.log` 仅有旧 LangBot 子进程退出时的一条「标准输出流已关闭」（进程退出噪声，非功能报错）。
- 登录项仍为 `知识中枢, 豆包`；真实重启/重新登录后的自动拉起未验证（避免中断当前会话，不做真实重启）。
- 说明：普通 `git ls-remote gh`（HTTPS）仍受本机 `http.https://github.com:443.proxy=127.0.0.1:8899` 影响（该代理未运行），GitHub 同步以 `scripts/kb_gh_push.sh` 的 SSH 通道为准。

## 补验：界面与 OCR（2026-12-27 21:47–21:49 CST）

- **桌面 App 界面已真实渲染**：只读无障碍树（窗口 1280×872，WebArea `http://127.0.0.1:8765/?page=agent`）显示「智能写作」「服务正常」「已是最新，v2.0.72」、最近对话与全部导航入口。本机未授予 CUA 截屏所需「屏幕录制」权限，因此未截屏，未改任何权限。
- **只读接口抽查**：`/`、`/api/health`、`/api/version`、`/api/stats`、`/api/docs`、`/api/kpages`、`/api/graph`、`/api/ingest/progress`、`/api/workdir` 均 HTTP 200；`/api/health` 为 `status=ok`。（同时猜测的 `/api/settings`、`/api/agent/health`、`/api/tasks` 为 404，仅为路径不存在，非故障。）
- **系统 Vision OCR 可用**：`runtime/venv` 与 `runtime/agent-venv` 均 `import Vision, Quartz` 成功；用 `ocr_engine.ocr_image()` 对仓库内证据截图 `docs/evidence/audit-fix-S511-S560/FINAL-RECHECK-20261226-B/1440x900_agent.png` 实测识别出 **285 字、0.75s**（含「知识中枢」「服务正常」「知识概览」等），证明补装的 pyobjc 13.1 生效。
- 写入落点：应用运行目录 `~/Library/Application Support/知识中枢/data` 不存在，21:45 后的新写入全部落在知识根 `~/知识中枢资料`（`系统数据/*`、`系统数据/product/langbot.db` 等）。

注：不带 App 环境直接 `mac/kbctl start` 会用默认 `8770/8771` 起旧站/智能体；打开 App 后 AppShell 会按自己的 `8765-8768` 选择重新接管，与搬家前 17:01 的运行形态一致。后续重启请直接打开 App，避免两次起服务。
