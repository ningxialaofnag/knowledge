# 最终门复跑：残余批次（W-51～W-54）后隔离实例实网复核（2026-12-26）

- 时间：2026-12-26 03:14–03:20（Asia/Shanghai）
- HEAD：`3890bd58`（`sync-055`，工作区干净），版本 2.0.0
- 目的：W-51～W-54 改动了写作准备、会话状态与技能 URL 清洗入口后，在隔离空库实例上补一次真实浏览器 D 门复核（不改产品代码/测试/配置/数据/服务/版本，不动生产与 NAS）。
- 环境：临时数据根 `/private/tmp/kb-final-gate-20261226`（空库全新初始化）；仓库自带 `mac/kbctl start` 起四组件隔离端口 **gateway 18765 / api 18766 / legacy 18770 / kb-next 产品 18771**；`KB_AGENT_PY=kb-next/.venv/bin/python`；`RAG_DATA_DIR`、`RAG_SOURCES_DIR`、`RAG_LOG_DIR` 全指临时根。生产端口 8765–8768 全程未启停。
- 身份核对（`instance.txt`）：18771 `/api/about` = version 2.0.0 / commit `3890bd58`；18765 `/api/about` = version 2.0.0 / commit `3890bd58832e…`；18765 `/api/skills` = 24 条。

## 结果

| 项 | 命令（摘要） | 结果 | 证据 |
|---|---|---|---|
| 2.0 新壳 UI 多档巡检 | `./venv/bin/python kb-next/tools/ui/audit.py --url http://127.0.0.1:18771/` | `pass=true, profile_count=5, pages_checked=100, failures=0`；末行 `== FAIL: 0 ==`；rc=0 | [ui-audit.log](ui-audit.log)、[ui-audit.json](ui-audit.json) |
| 写作输入条真实浏览器 | `./venv/bin/python kb-next/tools/ui/check_writing_composer.py --url http://127.0.0.1:18765` | **RESULT PASS (10/10)**；rc=0 | [composer.log](composer.log)、[composer-result.json](composer-result.json) |
| 全量回归 | `UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（W-54 后 HEAD `10c62aad`） | **1426 + 173 passed，exit 0** | [W-54/full-check.txt](../W-54/full-check.txt)；`git diff --stat 10c62aad..HEAD -- kb-next scripts deploy mac src static templates` 为空 → 此后只有 docs 提交，被测代码相同 |
| 版本 / 完整性 / 密钥 | `./scripts/kb_ver.sh --check`；`deploy/check_release_integrity.sh "$PWD" source`；`./scripts/secret_scan.sh --rev HEAD` | 版本一致 2.0.0；integrity OK；secret_scan **阻断项 0 / 提示项 2，rc=0** | [preflight.txt](preflight.txt) |
| 提交链（W-51～W-54） | 只读 git 核对 | 9 条相关提交（含 2 条文档/收尾）全部单亲、现象/根因/修法/证据四项齐全、无 data 等路径 | [w51-w54-chain.txt](w51-w54-chain.txt) |
| 收尾 | `mac/kbctl stop` | 18765/18766/18770/18771 监听全无；生产 8765–8768 亦无监听（未启动过） | [after-stop.txt](after-stop.txt) |

## 截图

- [1440x900_dash.png](1440x900_dash.png)
- [1440x900_agent.png](1440x900_agent.png)
- [390x844_agent.png](390x844_agent.png)

## 边界与待决

- 空库隔离实例（无真实数据、模型未配）：只验证页面渲染与写作输入条交互，不做真实模型成稿验收。
- 未改任何产品代码/测试/配置/数据/版本/服务；未推送、未打包、未升级生产、未访问 NAS 数据。
- 其它部署只读盘点尝试（S-561，03:14）：`~/bin/nas`（NAS 主机别名 KFNAS）连 22 端口超时（`Operation timed out`），未读到 NAS 任何数据；本机旧备份 `~/Documents/nas-backup/20261206-turn0-small.tgz` 仅 16 个配置/脚本条目，不含 `langbot.db`。NAS 清洗候选数仍未测，待用户口径。
- 仍待用户决定：**是否发布**（推送公开镜像 / 打包 / 升级生产）；W-54 / S-561 其它部署清洗口径与备份保留期；S-566 方案 B（公开历史重写）。


## 发布前只读差异核对（2026-12-26 03:21，HEAD `27e42612`）

- `gitee/main` = `8336186f…`（公开 main，本地远端跟踪引用）是 HEAD 的祖先 → 快进推送可行、不需要强推；`gitee/main..HEAD` = **77 提交、595 文件（+46092 / -2363）**，`HEAD..gitee/main` = 0。
- 改动分组：`docs/evidence` 466、`kb-next/tests` 60、`kb-next/src` 29、`kb-next/builtin` 4、`docs/audit` 4，其余为脚本/模板/用户手册等；`data/ sources/ logs/ shots/ venv/` 下变更 **0**。
- 本核对只读（`git rev-list/diff/merge-base`），未 push、未改版本/CHANGELOG、未打包、未升级；完整输出见 [release-diff-preflight.txt](release-diff-preflight.txt)。
