# T0-3 运行态切回个人 1.6.6

- 时间：2026-12-24 14:24～14:27
- 用户指令：看到 8765 仍是旧 2.0（所谓企业版），要求立即退回 1.6.6。

## 操作

1. 备份 systemd 主 unit、旧 `zz-writing2.conf`、当前 `/api/version`、`/api/about`、数据库与停止后的完整 `data/product`。
2. 新增 1.6.6 兼容桥（0080）并提交；启动后因 `workflows.is_enabled` 缺失，补 0081 迁移并提交。
3. `systemctl stop kb-next` → 移走 `zz-writing2.conf`（备份留在 kb-backups）→ `systemctl daemon-reload` → `systemctl start kb-next`。
4. 未修改 `kb-writing2` 目录、分支或其数据；只撤回本机重启引用。

## 切换后证据

- `DropInPaths=` 为空；`WorkingDirectory=/vol2/@appdata/trim.knowledgehub/rag-stack/kb-next`；进程 cwd 为 `rag-stack/kb-next`。
- 进程：`/vol2/@appdata/trim.knowledgehub/kb-next/.venv/bin/python /vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/main.py --host 127.0.0.1 --port 8765 --profile prod`。
- 直接入口 `/api/version`：`version=1.6.6`、`commit=d383e4b`；`/api/about` 上游为 `v4.12.3`。
- `/api/product/status`：`version=1.6.6`、`stage=step-16-user-shell`；无 `engine=writing-2.0`。
- 四服务 active：`kb-api`、`kb-app-legacy`、`kb-next`、`kb-next-gw`。
- `/healthz` code=0、knowledge_ready=true；`/` 200；`/writing` 200；`/api/skills` 200，22 个技能。
- 启动日志：`Startup phase product_web_chat took 0.65s`，无 `no such column` / “产品 Web 服务初始化失败”；`Current Version: v1.6.6`。
- 数据库：`alembic=0081_restore_workflow_is_enabled`，`workflows` 2 行且 `is_enabled=True`；`kbx_skill_meta` 22、`kbx_audit_log` 52 等原数据均在。
- 网关（192.168.1.18:8765）：`/` 200、`/api/product/status` 1.6.6；网关的旧壳版本接口仍按旧壳 `5f5691` 返回（旧壳自身版本也是 1.6.6），但产品核心已是个人 1.6.6。

### 14:30 网关重启（补齐旧 2.0 路由残留）

- 核心切回后首次核对网关发现：外层 1.6.6 旧壳的写作 iframe 请求 `/agent?embed=1`，却被**内存中仍为旧 2.0 代码的 `kb-next-gw`** 302 到 `/home/writing`（`/home/writing` 被新核心 404，出现 JSON 报错）。该网关进程启动于 08:37，未随核心重启；当前磁盘网关代码已无此跳转。
- 处理：`systemctl restart kb-next-gw`，启动于 14:30。
- 复验：`/agent?embed=1`、`/writing` 经网关均为 200；`/home/writing` 变为 404（已无用途）；Playwright（390×844）打开 `http://192.168.1.18:8765/`，标题“知识中枢”，无“欢迎回到 / Passkey / 登录以继续”，页面为个人版写作页，页脚“知识中枢 v1.6.6”。截图 `current-gateway-390.png`。
- 用户 14:09 发来的深色“欢迎回到 知识中枢 / 使用 Passkey 登录”截图是旧 2.0 登录页，不是当前服务；当前页面已无这些文案。若浏览器仍停在旧标签，关闭后重新打开或硬刷新一次。

完整命令输出见 `commands.txt`、`gateway-after.txt`。

## 未做/后续

- 未执行 P0/T0-4，也未开始 P1；开发计划其余任务仍待用户审阅。
- 浏览器如仍显示旧 2.0 页面，刷新/硬刷新一次即可；当前服务端已不是旧 2.0。
- 回退路径：把备份的 `zz-writing2.conf` 放回原目录并 daemon-reload/restart；数据恢复用 T0-1 备份。
