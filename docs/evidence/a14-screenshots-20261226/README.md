# A-14：2.0.42 界面截图整套重截 + 版本文档对齐（2026-12-26）

## 结论

- 在**隔离演示实例**（临时知识根 `/private/tmp/kb-demo-20261226`，端口 18765/18766/18770/18771，未触碰生产 8765–8768、未使用生产数据）上，用**真实 2.0.42 代码 + 自建演示文档**重截 **33 张**截图，覆盖 `docs/screenshots/` 里图册引用的全部 33 个文件。
- `desktop page errors: []`；截图 141s、峰值内存 0.78GB、峰值 CPU 127%（单核口径）；日志 [`screenshot-capture.txt`](screenshot-capture.txt)。
- 版本文档对齐到 **2.0.42**：用户手册、说明书、技术架构说明、安装说明（macOS / 飞牛 NAS）、文档中心、审计基准；图册 `docs/界面一览-2.0.0.md` → [`docs/界面一览-2.0.42.md`](../../界面一览-2.0.42.md)，README / README.en / 用户手册 / FAQ / 文档中心等引用同步。
- 演示实例已停：18765/18766/18770/18771 无监听；临时根（含为编译临时复制的模型配置，0600）已 `rm -rf`，git 中没有任何模型密钥。**生产 8765–8768 全程未启停、未改数据。**

## 隔离演示库怎么来的

- 临时根 `/private/tmp/kb-demo-20261226/root`（0700）：
  - `KB_STORAGE_ROOT_FILE=/private/tmp/kb-demo-20261226/pointer.txt`、`KB_KNOWLEDGE_ROOT=…/root`、`KB_HTTP_PORT=18765`、`KB_LEGACY_PORT=18770`、`RAG_API_PORT=18766`、`KB_AGENT_PORT=18771`、`KB_AGENT_PY=$PWD/kb-next/.venv/bin/python`、`KB_WORKBUDDY_LIVE=0`；
  - `./venv/bin/python storage_root.py --init /private/tmp/kb-demo-20261226/root --json` 建根标记与固定目录；
  - `bash mac/kbctl start` 起四组件。
- 5 篇自建示例文档（[`demo-docs/`](demo-docs/)，python-docx 生成同名 `.docx` 放进 `原件库/我的文档/`）：macOS 系统音量与音频设备设置说明、知识库建设方案（示例）、安全生产会议纪要（示例）、主变压器检修规程（示例）、招标文件要点（示例）。
- `bash mac/kbctl ingest` → 入库 5 篇 / 5 块、耗时 0.1min、失败 0。
- 临时把生产 `系统数据/config/models.json` + `.models_secret` 以 0600 复制到演示根（只为让 `compile_docs`/`gen_kpages` 调真实模型；用完随临时根删除，未进 git）：
  - `POST /api/run_task {"task":"compile_docs","limit":5}` → 成功 5 / 失败 0，**85 节点 / 134 边**，0.3min；
  - `POST /api/run_task {"task":"gen_kpages","limit":3}` → 成功 3 篇，质量 100/100，`/api/kpages`=3。
- 演示对话：[`demo-conversations/`](demo-conversations/) 4 天 24 条（2026-12-20～23）放进 `对话记录/`；`python conv_graph.py --no-llm`（带演示根环境）→ 覆盖 24/24 条，5 决策 / 2 想法 / 34 提及；`/api/stats` 最终 **docs=5、chunks=5、kpages=3、nodes=96、edges=185、conv_days=4、conv_msgs=24**。
- 重启演示实例（让星云/统计读到新 graph）→ 截图。

## 截图（33 张，覆盖同一批文件名）

`01-overview 02-search 03-docs 04-wiki 05-graph 06-universe-graph 07-agent 08-settings 13-universe-docs 14-skill-picker 15-docs-directories 16-docs-upload 17-wiki-detail 18-universe-chats 20-evaluation 21-settings-wps 22-settings-channels 23-settings-workflow 24-settings-skills 25-settings-chat 26-settings-policy 27-settings-model 28-settings-dirsync 30-settings-tasks 31-settings-graph 32-settings-about 34-mobile-docs 35-mobile-nebula 36-mobile-settings 37-docs-wps 38-settings-skills-list 39-settings-classify 40-mobile-writing`（全部 `.jpg`，1440×1000；34–40 为 390×844）。

命令：

```bash
./venv/bin/python tools/ui/capture_release_screenshots.py --base http://127.0.0.1:18771
```

### 这次踩到的两件事

1. **截图脚本默认 `--base http://127.0.0.1:18765` 现在走到旧站单页壳**：`/?page=search` 没有 `#searchInput`，第 2 张就 `Timeout 30000ms`（37s rc=1）。改为 `--base http://127.0.0.1:18771`（`kb-next` 产品核心 = 2.0 用户壳，8 页、设置 15 节）后 33/33 成功。这正是审计 A-01/A-06 的双壳现状（主入口仍是旧站壳，主壳去留待用户决定）；图册已改拍 2.0 用户壳并在开头写明。
2. **Chromium 路径写死 revision**：`capture_release_screenshots.py` / `matrix.py` / `audit.py` 写死 `chromium_headless_shell-1208`，本机装的是 1259。三个工具都改为 glob `chromium_headless_shell-*/*/chrome-headless-shell`（`KB_CHROMIUM` 仍最优先），`py_compile` 通过、`audit.py --quick --pages dash` 无环境变量 6 档 FAIL:0（`../ui-audit-20261226/ui-audit-auto-dash.log`）。

## 文档改动

- 新图册 [`docs/界面一览-2.0.42.md`](../../界面一览-2.0.42.md)：标题、日期、新演示库数字；设置 14→**15** 节（概览、生成设置、知识图谱、自动任务、资料目录、WPS同步、分类设置、智能写作、模型、对话助手、机器人渠道、流程与角色、插件与技能、权限与出站、关于与版权）；「采集与同步」→「资料目录」；「渠道」→「机器人渠道」；新增「2.0.1–2.0.42 界面增补」（整理库按钮、资料目录说明页）与重截方法（`--base …:18771`）。
- 版本对齐 2.0.42：`README.md`（当前版本本来就 2.0.42；改截图段为 2.0.42 隔离演示库、实测数字 5 篇/3 知识页/5 块/96 节点/185 关系/4 天 24 条）、`README.en.md`、`docs/README.md`、`docs/用户手册.md`、`docs/说明书-知识中枢.md`、`docs/知识中枢技术架构说明文档.md`、`docs/安装-macOS.md`、`docs/安装-飞牛NAS.md`、`docs/使用说明书-逐功能审计-20261226.md`（审计基准 2.0.42 / 038d934dc、A-14 标已修、A-05 历史数字保留）。
- `docs/faq.md`（= `docs/FAQ.md`，macOS 大小写不敏感同一文件）与 `docs/界面一览-1.6.6.md` 的旧图册链接改到 2.0.42。
- 未改：旧站/新产品壳去留（A-01/A-03/A-06/A-07/A-09）、旧数据清理（A-12）、Windows（A-10）、真实 WPS/外部渠道（A-13）。

## 边界与未做

- 截图拍的是 **2.0 用户壳（产品核心 18771）**；桌面壳默认入口仍是旧站单页壳（A-01/A-06 待决定），两壳共用这批截图文件名，已在图册开头说明。
- 演示实例的模型/产品设置截图里，`智能写作` 页如实显示「模型：未配置 / 不可用」（隔离库没有配置产品模型；与 2.0.0 图册同样的演示状态），没有伪造已配置。
- `WPS文档` 页如实显示「组件未安装」（隔离实例没有 kdocs-cli），与 2.0.0 图册一致。
- 截图未用生产库；未改产品代码/版本号（仍 2.0.42）；未重发版、未推远端。
