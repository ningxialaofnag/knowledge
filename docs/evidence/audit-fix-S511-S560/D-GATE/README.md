# D 门 / W-40 实网浏览器补跑证据（2026-12-26）

范围：只补 D 门的真实浏览器两项（`kb-next/tools/ui/audit.py`、`kb-next/tools/ui/check_writing_composer.py`）+ 全量回归复核；不改产品代码/模板/版本/配置，不改服务边界，不重启/升级已安装生产，不访问 NAS，不推送、不打包、不发布。

- 开工 HEAD：`e9446014`（`sync-055`，W-50 收尾提交），工作区干净。
- 结果：**全量 `check.sh` 1403 + 173 passed / EXIT=0；新壳 audit 5 档 × 20 页 = 100 项 `FAIL: 0`；写作输入条 10/10 PASS**。D 门通过。

## 环境（隔离测试实例，不碰生产数据/服务）

- 临时数据根 `/private/tmp/kb-dgate-20261226`（空库，全新初始化，非生产数据、非 `kb-next-dev` 旧副本）。
- 用仓库自带的 `mac/kbctl start` 配独立端口启动四组件：**gateway 18765 / api 18766 / legacy 18770 / kb-next 产品 18771**；`KB_AGENT_PY=kb-next/.venv/bin/python`；`RAG_DATA_DIR`、`RAG_SOURCES_DIR`、`RAG_LOG_DIR` 全指临时根。没有启动/停止本机已安装 2.0.0 的生产四组件（8765/8766/8767/8768），也没有把测试实例升成生产。
- 启动后核对：`18771 /api/about` = version `2.0.0` / commit `e9446014`；`18765 /api/about` 同；`18765 /api/skills` = 24 条（空库自动种子）。见 `instance.txt`。
- **新壳在 kb-next 产品端口 18771 服务**（含 `#searchInput`、`data-set`、`writing?embed=1`、`#v-agent` 等 2.0 壳 DOM）；网关 18765 的 `/` 按既定路由仍归 legacy 壳（根 `templates/main.html`，旧壳 DOM）。所以 `kb-next/tools/ui/audit.py` 指向 `http://127.0.0.1:18771/`；写作输入条脚本走网关 18765（`/writing` 由网关路由到 kb-next 产品）。（记录：首次把 audit 指向 18765 网关根，测到的是旧壳 DOM，多页选择器不匹配，随即确认端口口径后改指 18771，结果见下；非产品缺陷。）
- 浏览器：`~/Library/Caches/ms-playwright/chromium-1208/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing`（经 `KB_CHROMIUM` 指定；`chromium-1217` 缓存缺 Framework dylib 起不来，属缓存不完整，与产品无关）。Python：仓库 `./venv/bin/python`（playwright 3.12）。
- 代理：按 `mac/env.mac.sh` 口径 unset 代理后运行；`curl` 用 `--noproxy '*'`。

## 逐项结果

| 项 | 命令（摘要） | 结果 | 证据 |
|---|---|---|---|
| 全量回归 | `UV_NO_SYNC=1 bash kb-next/scripts/check.sh` | **1403 passed + 173 passed**，ruff / compileall / no_flask / no_cloud 全过，**EXIT=0** | [full-check.txt](full-check.txt) |
| 2.0 新壳 UI 多档巡检 | `./venv/bin/python kb-next/tools/ui/audit.py --url http://127.0.0.1:18771/ --out <tmp>/kb-dgate-ui-audit` | `pass=true, profile_count=5, pages_checked=100, failures=0`，末行 **`== FAIL: 0 ==`**，EXIT=0；5 档 320×844/390×844/768×1024/1024×768/1440×900 × 20 页 | [ui-audit.log](ui-audit.log)、[ui-audit.json](ui-audit.json)、3 张代表截图（`1440x900_dash.png`、`1440x900_agent.png`、`390x844_agent.png`） |
| 写作输入条真实浏览器 | `./venv/bin/python kb-next/tools/ui/check_writing_composer.py --url http://127.0.0.1:18765 --out <tmp>/kb-dgate-composer` | **RESULT PASS (10/10)**，EXIT=0；1440/1024/768/390/320 × 独立/嵌入，技能手动多选→data-pick→#skApply→请求 `skills` 校验 | [composer.log](composer.log)、[composer-result.json](composer-result.json) |
| 边界/清理 | `mac/kbctl stop`（同隔离环境变量） | 18765/18766/18770/18771 监听全消失；测试临时根（7.0M）已删（技能包内只读文件先 `chmod -R u+w`）；未触碰生产端口 | [after-stop.txt](after-stop.txt)、[cleanup.txt](cleanup.txt) |

## 说明与边界

- 空库实例：检索、评估、知识页等用空态断言（`.empty` 或等价）通过；数据质量/真实检索结果回归不在本门，属此前 T6-1 数据副本验收与本轮 1403 条自动化用例覆盖。
- 本轮是既修代码（HEAD 已含 W-01～W-50）的真实浏览器验证；**未改任何产品代码或测试断言来让门通过**。产品代码在本轮内 0 改动。
- 已安装的本机 2.0.0 应用四组件在本轮内保持原状（未启动、未停止）。测试实例全部用 18xxx 端口与临时数据根；收尾已停并关闭端口。
- 未推公开镜像、未打 FPK/DMG、未改版本号、未动 NAS 生产。
- W-40 原 `live-browser-status.txt`（本机 8765/18765 502 的阻塞记录）保留原样作为过程证据；本文件是其"可用部署环境补跑"的完成证据。

## 待用户决定（最终门）

- 50 条已完成、D 门已过、全量回归通过，**最终门的"是否发布"待用户确认**（按任务清单：不推送公开镜像、不重新打包发版，须用户确认后再谈发布）。

## 最终门只读预检（2026-12-26 02:26，不动代码/服务/版本）

在 50908667（工作区干净）上补做只读预检，结果见 [final-gate-preflight.txt](final-gate-preflight.txt)：

- `./scripts/kb_ver.sh --show` = **2.0.0**；`--check` = **✓ 版本一致：2.0.0**。
- `deploy/check_release_integrity.sh "$PWD" source` = **版本一致 2.0.0 / OK 旧站、新智能体、混合网关与启动配置齐全**，EXIT=0。
- 台账核对：ISSUES S-511～S-560 **50/50 行存在且均为「已修」**；`docs/evidence/audit-fix-S511-S560/W-*` **50 个目录、50 个 README 齐全**；任务清单计划表 + 完成记录表 **100 行** 无遗漏。
- 端口 8765/8766/8767/8768/18765/18766/18770/18771 **均无监听**；D 门临时根 `/private/tmp/kb-dgate-20261226` 已不存在。
- 结论：最终门工程条件仍全部满足。**未推送公开镜像、未打包、未改版本、未重启/升级生产**；是否发布仍待用户明确。


## 最终门补充只读复核：W-01..W-50 一事一提交（2026-12-26，HEAD f1a31611）

- 只读核对 git 历史：W-01..W-50 **50/50** 各有且仅有一条 `W-xx/S-5xx` 提交映射，无缺失；
- 每条提交信息均含 **现象/根因/修法/证据** 四要素（50/50），每条都带自己的 `docs/evidence/audit-fix-S511-S560/W-xx/` 证据文件；
- 50 条提交均未触及 `data/ sources/ logs/ shots/ venv/`；
- 50 条均为**单亲提交（非 merge）**，全部是 HEAD 的祖先，且 W-01→W-50 依序构成祖先链——可按条单独回退；
- 合计改动文件 746 个（含 docs 与测试）。证据 [w-commit-chain-verify.txt](w-commit-chain-verify.txt)。
- 未改产品代码/测试/配置/数据/服务/版本，未发布。


## 最终门只读复扫：全量绿，但密钥闸门 1 个既有阻断（2026-12-26，HEAD 2452bd34）

- 全量 `kb-next/scripts/check.sh`：**1403 + 173 passed，RC=0**；`kb_ver --check` ✓ 2.0.0；`check_release_integrity.sh source` OK。
- `secret_scan.sh --rev HEAD`：**阻断项=1（RC=1）** —— `docs/evidence/docs-embed-all-tabs-1.6.6/measure-gateway.txt` 第 1/7/13/19 行含内网 IP（1.6.6 提交 fc44f8f3 引入，已在 v2.0.0 / gitee/main 公开历史中）；与 50 条 W 修复无关，50 条 W 提交均未触及该文件。
- 按铁律计划外只登记：`docs/ISSUES.md` **S-566（待评估）**，待用户决定是否脱敏该证据文件及是否处理公开历史；未改该文件、未推送、未启停服务。证据 [final-gate-2nd-pass.txt](final-gate-2nd-pass.txt)。


## S-566 只读评估（2026-12-26）

- 见 [S-566-assessment.md](S-566-assessment.md)：当前树 1 个证据文件 4 行阻断；历史 28 个首父提交/89 文件/153 标签；给出 A 当前树脱敏（最小，推荐候选）/ B 重写历史（不建议）/ C 不处理三方案；均待用户决定，未实施。
