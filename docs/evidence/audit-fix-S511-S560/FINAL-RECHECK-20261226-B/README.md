# 最终门复跑 B：W-55（S-567）后隔离实例实网复核（2026-12-26）

- 时间：2026-12-26 03:32–03:39（Asia/Shanghai）
- HEAD：`5c4f8243`（`sync-055`，工作区干净），版本 2.0.0
- 目的：W-53 第 3 条（会话写入层 guard）、W-54（技能来源 URL 清洗入口）、W-55（公开树地址占位 + secret_scan 内网 IP 规则 content 模式）落地后，在隔离空库实例上重跑真实浏览器 D 门与全量回归，确保发布前门禁仍对得上当前 HEAD。
- 环境：临时数据根 `/private/tmp/kb-final-gate-20261226b`（空库全新初始化）；仓库自带 `mac/kbctl start` 起四组件隔离端口 **gateway 18765 / api 18766 / legacy 18770 / kb-next 产品 18771**；`KB_AGENT_PY=$PWD/kb-next/.venv/bin/python`（绝对路径）；`RAG_DATA_DIR`、`RAG_SOURCES_DIR`、`RAG_LOG_DIR` 全指临时根。生产（本机已安装 2.0.0 四组件 8765–8768）全程未启停、未读写。本轮只跑只读验证，未改任何产品代码/测试/配置/数据/版本，未推送、未打包。
- 身份核对（`instance.txt`）：18771 `/api/about` = version 2.0.0 / commit `5c4f8243`；18765 `/api/about` = version 2.0.0 / commit `5c4f8243dbda…`；18765 `/api/skills` = 24 条。

## 结果

| 项 | 命令（摘要） | 结果 | 证据 |
|---|---|---|---|
| 全量回归 | `UV_NO_SYNC=1 bash kb-next/scripts/check.sh` | **1430 + 173 passed，EXIT=0** | [full-check.txt](full-check.txt) |
| 2.0 新壳 UI 多档巡检 | `KB_CHROMIUM=<chromium-1208 可执行>`；`./venv/bin/python kb-next/tools/ui/audit.py --url http://127.0.0.1:18771/` | `pass=true, profile_count=5, pages_checked=100, failures=0`；末行 `== FAIL: 0 ==`；rc=0 | [ui-audit.log](ui-audit.log)、[ui-audit.json](ui-audit.json) |
| 写作输入条真实浏览器 | `./venv/bin/python kb-next/tools/ui/check_writing_composer.py --url http://127.0.0.1:18765` | **RESULT PASS (10/10)**；rc=0 | [composer.log](composer.log) |
| 版本 / 完整性 / 密钥 | `./scripts/kb_ver.sh --check`；`deploy/check_release_integrity.sh "$PWD" source`；`./scripts/secret_scan.sh --rev HEAD`（另附工作区） | 版本一致 2.0.0；integrity OK；secret_scan 工作区与 `--rev HEAD` 均 **阻断项 0 / 提示项 2** | [preflight.txt](preflight.txt) |
| 收尾 | `mac/kbctl stop` | 18765/18766/18770/18771 监听全无；8765–8768 生产端口亦无监听（未启动过） | [after-stop.txt](after-stop.txt) |
| 清理 | `chmod -R u+w` + `rm -rf` 临时根 | `/private/tmp/kb-final-gate-20261226b`（7.2M）已删；无 `kb-final-gate-*` 残留 | [cleanup.txt](cleanup.txt) |

- 注：本机 `~/Library/Caches/ms-playwright/chromium-1217` 启动即报框架缺失（`TargetClosedError`），改用可正常启动的 `chromium-1208`（`Google Chrome for Testing`，经 `KB_CHROMIUM` 指定）后两个 UI 脚本一次通过；这是本机缓存状态，不是产品问题。首次用 1217 的两次失败日志已被本次成功结果覆盖，不另保留。

## 截图

- [1440x900_dash.png](1440x900_dash.png)
- [1440x900_agent.png](1440x900_agent.png)
- [390x844_agent.png](390x844_agent.png)

## 发布前只读差异（复跑后，HEAD `19f90294`）

- `gitee/main` = `8336186f`，是 HEAD 的祖先；`HEAD..gitee/main` = 0（不落后），`gitee/main..HEAD` = **86 提交、620 文件（+47085 / -2379）** → 快进推送可行，无需强推。
- `data/ sources/ logs/ shots/ venv/` 下变更 **0**。分组：docs/evidence 486、kb-next/tests 63、docs 其它 34、kb-next/src 29、kb-next 其余 6、tools 1、scripts 1。
- 只读核对，未 push、未改版本/CHANGELOG、未打包。完整输出见 [release-diff-preflight.txt](release-diff-preflight.txt)。

## 边界与待决

- 空库隔离实例（无真实数据、模型未配）：只验证页面渲染与写作输入条交互，不做真实模型成稿验收。
- 未改任何产品代码/测试/配置/数据/版本/服务；未推送、未打包、未升级生产、未访问 NAS 数据。
- 仍待用户决定（本轮未越界）：**是否发布**（推送公开镜像 / 打包 / 升级生产）；W-54 / S-561 其它部署（NAS 当前不可达）清洗口径与审计原值备份保留期；S-566 方案 B（公开历史旧内网地址重写）。
