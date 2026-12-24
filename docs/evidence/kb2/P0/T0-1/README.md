# T0-1 基线事实与回退点

- 时间：2026-12-24 14:24～14:27（用户指令：立即退回个人版 1.6.6）
- 操作性质：只读盘点 + 备份；不改生产数据。

## 切换前事实

- 8765 `/api/version`：`version=1.6.6`，但 `commit=e9f62df`、`engine=writing-2.0`、上游 `v4.12.4`。
- 运行进程工作目录：`/vol2/@appdata/trim.knowledgehub/kb-writing2`；命令为 `kb-writing2/.venv-langbot/bin/python -m langbot`。
- 启动覆盖：`/etc/systemd/system/kb-next.service.d/zz-writing2.conf` 存在。
- 当前产品库：`data/product/langbot.db`，`alembic_version=0080_merge_product_branch`。
- 存量扩展数据：`kbx_skill_meta` 22、`kbx_skill_install` 22、`kbx_skill_version` 22、`kbx_skill_alias` 22、`kbx_audit_log` 52、`kbx_writing_state` 5、`kbx_skill_settings` 0。

## 备份

- 备份目录：`/vol2/@appdata/trim.knowledgehub/kb-backups/kb2-p0-20261224-142424`
- 包含：在线 SQLite 备份 `langbot.db`、停止服务后的完整 `data/product.tar.gz`（81M）、systemd 主 unit 与旧 drop-in 副本、切换前 `/api/version`/`/api/about`。
- 备份文件含本机 systemd 配置/凭据，**未提交进 git**；证据目录只放不含密钥的结果。
- 数据包校验：见 `commands.txt` 引用的备份目录内 `data-product.tar.gz.sha256`。

## 回退方式

1. 恢复旧 drop-in 到 `/etc/systemd/system/kb-next.service.d/zz-writing2.conf`。
2. `systemctl daemon-reload && systemctl restart kb-next`。
3. 如 1.6.6 已改动当前库，按上述备份恢复 `data/product`。

> 本任务没有执行数据恢复；只完成备份与切换前事实记录。切换动作见 T0-3。
