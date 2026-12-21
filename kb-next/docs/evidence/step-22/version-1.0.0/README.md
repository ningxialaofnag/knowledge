# 1.0.0 定版与生产上线证据

- 时间：2026-12-21 12:26–12:30。
- 用户指令：合并后的生产版就是完整版本，定为标准 **1.0.0**，不再用 0.0.x；后续在 1.0.0 上迭代。下一项重点是**文档管理**，1.0 定版完成后通知再开始。
- 版本源统一：`config.py`、`kb-next/pyproject.toml`、`PRODUCT_VERSION`、`langbot.__init__`、`kb_core.__init__`、`uv.lock`、`src/knowledgehub.egg-info/PKG-INFO`、CHANGELOG = **1.0.0**。`scripts/kb_ver.sh` 改为统一同步与校验全部版本源（不再只改旧站 config）；`uv sync` 刷新本地/生产启动元数据。
- 回归：`kb_ver --check` 全源 1.0.0；`deploy/check_release_integrity.sh . source` OK；门禁正反例 18/18；`kb-next/check.sh` 781+62 EXIT=0；`pycheck` 201 文件 OK。
- 生产上线（12:29–12:30）：重启 `kb-next`、`kb-app-legacy`、`kb-api`、`kb-next-gw` 后：
  - 新核心 `/api/about` = **1.0.0**（commit `5ebc068`），启动日志 `Current Version: v1.0.0`，`/healthz` knowledge_ready、plugin connected；
  - 旧站 `/api/about` = **1.0.0 / v1.0.0**；LAN `/api/about`（旧站汇总）同为 1.0.0；
  - LAN `/`、`/writing`、`/agent`、`/api/skills`、`/api/chat/models` 均 200；四组件 active；
  - App Center `trim.knowledgehub` = **1.0.0 running**；
  - kb-api `/health` 200（该服务无 /api/about，版本由旧站/新核心分别对外）。
- 提交：版本源与工具 `5ebc068`；本证据与最终交接提交为 1.0.0 定版收口，tag `v1.0.0`。
- 下一步：文档管理；等用户通知后开始并先建任务树。未推镜像/未重打安装包。
