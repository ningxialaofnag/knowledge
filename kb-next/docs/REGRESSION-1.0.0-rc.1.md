# 知识中枢 1.0.0-rc.1 全量回归报告（第 19 步 G5 候选）

- 日期：2026-12-20
- 候选版本：**1.0.0-rc.1**（开发期 0.1.0-dev.1 的验收候选；正式 1.0.0 待 G5 用户确认）
- 范围：第二步智能体改版（第 1–18 步）；文件管理第三步、知识图谱样式调整暂缓。
- 边界：**不打 fpk，不切换生产入口，不停旧服务/旧 worker**。

## 结论

自动化回归矩阵通过；备份/恢复演练通过；版本候选与发布内容已备。**G5 尚未通过**：真实用户 3–5 稿验收、渠道窗口实测与独立复核仍待完成。

## 回归矩阵

| 类别 | 验证 | 结果 |
|---|---|---|
| 知识检索/问答 | `smoke_step4` 真实检索+证据；`smoke_step16` 用户壳 | 通过；检索总耗时 3.62s，混合检索 5 条，无本机自调用 |
| 26 工具/原生 Agent | `smoke_native_agent` 26 项 CHECK；`smoke_native_core` | 通过；工具调用/模型/Invoker/Runner 同进程；plugin RPC 0、MCP 0 |
| 26 工具/11 Skill/8 模板 | `smoke_skills` 23 项；`smoke_step18` 53 项 | 通过 |
| 写作 | `smoke_writing` pass/fail；`smoke_writing_route` | 通过；强制失败不假通过 |
| 路由/无自调用/无 MCP/无云市场 | `smoke_step10`、`step11`、`step12`、`step16` | 通过 |
| 数据/迁移/会话 | `smoke_step12_data_root`、`step12`、`step14` | 通过；step14 42 项 |
| 模型体系 | `smoke_step13` | 通过；37 项 |
| 渠道 | `smoke_channel` 模拟 iLink | 通过；真实微信待第 20 步窗口 |
| UI 多端 | 第 18 步复核第 2 轮 audit/matrix 各 100 项；浏览器交互 | FAIL:0；此后界面未改 |
| 扩展中心 | `smoke_step18`、`smoke_settings` | 53/53、28/28 |
| 安全/品牌/许可 | `check.sh` 内 check_no_cloud/check_no_flask 等；关于页许可 | 通过；无云/市场/品牌残留 |
| 旧服务/旧 worker | `kb-app`/`kb-gw` active；`kb-api` 在重启循环（MainPID=0，NRestarts=1043），8766 由孤儿 `api_server.py` PID 2016 服务（旧系统既有问题 S-378）；`/etc/cron.d/trim-kb` 完整；`kb-next-gw` 未启用 | 旧系统仍在运行，新系统未接管；切换时需停 kb-api 并清孤儿 |
| 性能 | 检索 3.62s（基线 3.32s）；写作 pass 42.57s（基线 45.59s）；fail 91.77s（基线 95.91s）；原生 Agent 5.12s | 无明显退化 |
| 备份/恢复 | 71 文件、11.34MB；归档 sha、清单、SQLite integrity；副本恢复 diff 0 行 | 通过 |
| 自动化测试 | `./scripts/check.sh` | 733 passed + 54 passed，EXIT=0 |

证据：`docs/evidence/step-19/`，细节见 `README.md`。

## 候选发布内容

- 产品代码：第 1–18 步全部功能（原生 Agent、写作流水线、知识检索、渠道、模型、会话/资料、设置/用户壳、扩展中心）。
- 版本：`pyproject.toml`、`src/langbot/pkg/product/version.py`、`src/langbot/__init__.py` 统一 `1.0.0-rc.1`。
- 运维脚本：`scripts/backup.sh`、`scripts/restore.sh`。
- 文档与证据：`docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/evidence/step-18/`、`docs/evidence/step-19/`。
- 不含：fpk 安装包、文件管理第三步、知识图谱样式调整。

## 回退点

- 生产仍是旧系统：旧 `kb-app.service`、`kb-gw.service` active；`kb-api.service` 重启循环（S-378），8766 由孤儿 `api_server.py` PID 2016 服务；旧 worker cron 未改；旧 `/api/about` 200。
- 新系统只跑了 dev/临时根，未写生产知识数据；旧 `kb-backups` 快照仍在。候选可整体丢弃，不影响旧系统。
- 第 20 步切换前的正式备份/回退演练另做（需用户明确确认）。

## Open Issues

| 编号 | 说明 | 影响 |
|---|---|---|
| S-376 | `smoke_step11` 首次 EXIT=139（打印 pass 后退出），重跑 2 次正常 | 低，观察 |
| — | 写作 pass 首次真实模型终审 JSON 解析失败（已 fail-closed，已加固解析并重跑 pass） | 模型输出偶发；不假通过 |
| — | 真实微信扫码/收发未在候选窗口验证 | 第 20 步窗口必做 |
| — | 用户 3–5 稿真实验收、终审失败稿、G5 独立复核未做 | G5 阻塞 |
| — | 正式发版号需用户确认（当前候选 1.0.0-rc.1） | 需用户决定 |

## G5 验收清单（待用户）

1. 用户真实 3–5 稿写作验收（通过稿与至少一份终审不通过稿）。
2. 渠道路由、白名单、单轮询者、文本/图片/文件（第 20 步窗口实测真实微信）。
3. 确认无云/无市场/无品牌残留、无第二后台、旧 worker 连续运行。
4. 用户确认正式版本号与是否切换生产（第 20 步另需明确确认）。
5. 独立复核（step19-verifier）通过后才写入 G5 通过。
