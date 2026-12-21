# 22E 生产切到合并源码（2026-12-21 11:40）

- 用户确认：用户在本会话选择“允许切生产并补跑”，时间为 2026-12-21 11:37。
- 备份：`/vol2/@appdata/trim.knowledgehub/rag-stack/backups/kb-next-code-switch-20261221-1138/`，包含旧 `kb-next.service` / `kb-next-gw.service`、生产 `config.yaml`、`langbot.db`（SQLite backup API，integrity_check=ok）、`data/product` tar 和恢复说明。备份在仓库外、不入 Git。
- 生产改动：
  - `kb-next.service`：WorkingDirectory 改为 `rag-stack/kb-next`；新增 `PYTHONPATH=/vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src`；ExecStart 改跑合并树 `main.py`。解释器仍是原生产 venv。
  - `kb-next-gw.service`：WorkingDirectory 与 ExecStart 改到合并树 `gateway/kb_gateway.py`。
  - 两个仓库模板 `kb-next/deploy/systemd/*.service` 已同步为线上新单元。
  - 未手工改生产数据库、知识数据、模型配置；产品正常启动时迁移了写作工作流（v2→v3，写 `writing-workflow-v2-backup.json`，图 36 节点并含 `review_parallel`/`review_parallel2`）。
- 重启：`sudo systemctl daemon-reload` 后重启 `kb-next`、`kb-next-gw`；`kb-api`、`kb-app-legacy` 未重启。
- 验证（命令原文见同目录文件）：
  - 四组件 `kb-next`、`kb-next-gw`、`kb-api`、`kb-app-legacy` 均 active；
  - 核心 `GET http://127.0.0.1:8765/api/about` = **0.0.111 / 85d9e34 / kb-next**；
  - `/healthz` `status=ok`、`knowledge_ready=true`、`plugin_runtime_connected=true`（重启后约 6.5s 连接）；
  - 网关 LAN `192.0.2.18:8765`（文档保留地址）的 `/`、`/writing`、`/agent`、`/api/skills`、`/api/chat/models` 全部 **200**；
  - App Center `trim.knowledgehub` = **running**（`appcenter-cli list`，见 `appcenter.txt`）。
- 回滚：恢复备份中的两份 systemd 单元 → `daemon-reload` → 停 `kb-next`/`kb-next-gw` → 如已发生迁移则恢复 `langbot.db` → 启动服务 → 核 `/api/about` 回到 1.0.0-rc.1 / e1f71da。仓库外旧源码树未删除，作为回退保留。
- 后续：22C 生产 5/5 已完成（含 S-428 修复后复跑工作方案），见 `../production-22c/README.md`。`/api/about` 经 LAN 网关会命中旧站汇总（0.0.111/e4bdbab），新核心版本以直连 `/api/about` 和 `health-after.txt` 为准；LAN `/healthz` 非网关路由，404 属正常。
