# 知识中枢最终全面审计（2026-12-23）

> 审计性质：**先审计后修复**。本轮在修改产品代码之前，只运行只读/可复现检查并登记台账。
> 对象：`/vol2/@appdata/trim.knowledgehub/rag-stack`（旧站 Flask + kb-next/LangBot + gateway + 浏览器壳）。
> 基线：HEAD `dd265bb`，版本 1.5.4；四服务 active；pycheck/路由门禁/版本一致 ✓。
> 台账：`2026-12-23-bug-ledger.md`（B-01~B-28）；修复计划：`2026-12-23-fix-plan.md`。

## 1. 审计方法与原始证据

| 检查 | 命令/方式 | 结果 |
|---|---|---|
| 旧站静态 | `./venv/bin/python tools/pycheck.py` | OK：223 文件无语法/未定义名 |
| 新壳静态+门禁 | `kb-next/scripts/check.sh` | **FAIL**：ruff 5 项（B-01），因 set -e 后续测试未跑 |
| 新壳产品测试 | `uv run --frozen pytest tests/product tests/native_agent -q` | **2 failed / 886 passed**（B-02） |
| 新壳核心测试 | `uv run --frozen pytest tests/kb_core tests/legacy -q` | 99 passed |
| 旧站 64 个测试逐个跑 | `for tests/test_*.py`（单进程逐个，已记录 failure 输出） | **61 通过 / 3 失败**：test_index_reconciliation（B-03/B-04）、test_t39（B-07）、test_t42_stability（B-06） |
| 新壳 UI 全量 | `tools/ui/audit.py`（**单独运行**，不与其它浏览器任务并发） | **FAIL: 0**（17 档全页；并发跑会因 nebula 数据加载超时误报，需串行） |
| 新壳壳/概览 | `shell_check.py` / `dash_check.py`（后者经网关） | SHELL: OK / DASH: OK |
| 图谱专项 | `tools/ui/nebula_check.py`（经网关） | NEBULA: OK（含四档图框一致） |
| 旧壳 UI 检查 | `settings_check.py` 等经 `KB_WEB_BASE=http://192.168.1.18:8765` | settings_check 1 项失败（390 粘性分节条 6px 偏移，待复核/登记）；theme_check 2 项旧配色断言（B-08） |
| 文档链接 | README/docs 相对链接扫描 | docs/README 2 条 missing（B-09） |
| 运维体检 | `doctor.py` / `doctor.py --brief` | 2 项警告：夜间编译 228 分钟无成功+积压 12；图谱新鲜度 3.8h（B-05）；`logs/night.log` 有 758 次 PRUNE+重试 |
| WPS/分类专项 | 只读子审计（WPS/分类 10 条、LangBot 8 条） | 见台账 B-10~B-27 |
| 生产状态 | `/api/wps/status`、`/api/classify/status`、`/healthz`、磁盘、cron | WPS authorized/上次同步 ok/下次 06:17；分类 current v1；healthz code=0；磁盘余 667G；15 条 cron 心跳正常 |
| 生产数据一致性 | `audit_consistency.report()` / `tests/test_index_reconciliation.py` | 发现 2 条孤儿向量来源 `2026-12/报告.docx`、`2026-12/表.docx`，由测试隔离缺陷写出（B-03） |

## 2. 结论摘要

- 当前版本运行面基本正常：四服务 active、健康口 OK、WPS 已授权、分类 current 已应用、UI 全量 0 FAIL、版本源一致。
- **新发现 28 项**：严重 4（B-03 测试写生产、B-10/B-11 WPS 数据丢失/重复、B-20 产品写接口无守卫）、一般 12、轻微 12。
- **已复现且直接影响用户/数据的问题**：旧站待处理文档筛选为 0（B-04）；夜间编译对 12 篇「已向量入库但编不成图谱」的文档每约 20 秒空转、attempts 永不累积（B-05）；WPS 扫描失败会误删 manifest 条目（B-10）；WPS 瞬时失败会丢 target 生成重复文件（B-11）；分类回滚只能一次（B-13）等。
- 多数为**测试隔离/门禁/文档/巡检断言**漂移：B-01、B-02、B-06、B-07、B-08、B-09、B-28；与运行产品无关，但必须修到门禁全绿，才能形成 1.6.0。
- 不纳入本轮代码修复：B-25（私有 NAS 未启用外部 API；不擅自生成生产 API key）；其余按修复计划逐条修。

## 3. 修复顺序（详见 fix-plan）

1. 数据安全与测试污染：B-03 → B-04 → B-05（先对账、再动 WPS/分类）
2. WPS：B-10 → B-11 → B-12
3. 分类：B-13 → B-14 → B-15 → B-16 → B-17 → B-18 → B-19
4. 产品/安全/接口：B-20 → B-21 → B-22 → B-23 → B-24 → B-26 → B-27
5. 门禁/版本/文档：B-01 → B-02 → B-06 → B-07 → B-08 → B-09 → B-28
6. 全部完成后全量回归、升 1.6.0、上线与交接。

## 4. 未定项（保留观察）

- B-25 生产 `/api/v1`、`/mcp` 无可用 API key：属产品/部署决策；本轮不生成密钥，写入修复计划「不纳入本轮」并留说明。
- 夜间编译剩余 3 个同名多副本图谱节点、向量碎片 21 个/471MB、备份同盘：doctor 既有已知项，按既有台账保留，不混入本轮 B 项。
- 多个 UI 巡检脚本并发运行会互相抢浏览器/接口导致偶发 FAIL；最终回归必须串行，脚本默认地址（新壳 127.0.0.1:8765 vs 旧壳经网关）已在运行命令中区分。
