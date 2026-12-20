> **2026-12-20 17:40 用户纠偏后：** 入口图标与 App Center 修复仍有效；文中“新智能体页”是 5b2f8c1 版的历史称呼。当前页已恢复为“智能写作”页并加输入框下方模型选择，见 `WRITING-REWORK.md`。

# 第20步后：飞牛桌面“知识中枢”图标消失（App Center 状态丢失）修复

- 时间：2026-12-20 17:23–17:35 CST
- 代码提交：`458d6d5`（状态恢复 + 重启脚本 + doctor）、`3dcc38f`（两分钟巡检兜底）
- 状态：**已恢复并防复发；从飞牛桌面图标打开新智能体页正常。真正另一台电脑与用户最终确认仍待做，不写成 G6 全部完成。**
- 相关台账：`docs/ISSUES.md` S-398；界面替换见 `NEW-AGENT-UI.md`。

## 1. 现象

- 用浏览器从 `https://192.168.1.18:5667`（飞牛桌面 LAN 地址）重新登录后，桌面图标中没有“知识中枢”；应用中心 → 已安装显示“知识中枢 启用”（截图 `entry-fnos-appcenter-before.png`）。
- 此时 `kb-next.service` / `kb-next-gw.service` 都是 active，`/writing` 也能直接访问；但 `appcenter-cli status trim.knowledgehub` 返回 **`start`**（16:55 第 2 轮复核时还是 `running`）。
- 这不是“旧对话窗口”本身；旧窗口问题已由 `5b2f8c1` 修复。它会让**新登录的桌面 / 另一台电脑找不到入口图标**。

## 2. 根因

`restart_app.sh` 直接用 `systemctl restart kb-next` 重启了 17:21 的界面上线（`logs/restart.log`）：

```text
2026-12-20 17:21:20 [START] 原因=替换旧对话窗口-5b2f8c1
2026-12-20 17:21:32 [OK] kb-next 重启完成 原因=替换旧对话窗口-5b2f8c1
```

App Center 每 30 秒调用 `/var/apps/trim.knowledgehub/cmd/main status` 探活；`/var/log/apps/trim.knowledgehub.log` 正好在重启窗口读到一次 `S 3`，随后不再探活：

```text
Sun Dec 20 17:20:51 CST 2026 S 0
Sun Dec 20 17:21:21 CST 2026 S 3
```

App Center 把这次瞬时失败视为应用已停止，状态落到 `start`（已安装、未运行），桌面图标因此不显示，按钮变成“启用”。项目原本的两条重启路径（`restart_app.sh` 与 `health_guard.sh`）都没有在重启后把 App Center 状态拉回 `running`。

## 3. 处置与防复发

| 时间/提交 | 动作 | 结果 |
|---|---|---|
| 17:26:32 | `sudo -n /usr/trim/bin/appcenter-cli start trim.knowledgehub` | 输出 `Launching complete`；随后 `status` → `running`；`kb-next` MainPID 不变（幂等） |
| 17:26:36 起 | App Center 探活恢复 | 日志继续 `S 0`；刷新飞牛桌面后“知识中枢”图标出现 |
| 17:27 | 从图标双击打开 | 飞牛桌面内应用 iframe = `/app/trim.knowledgehub/?page=agent`，其内层 `agentFrame` = `/writing?embed=1`；标题“智能体”，console/pageerror 0；截图 `entry-fnos-open-new-agent.png` |
| 17:33 | 全新浏览器上下文重新登录 `https://192.168.1.18:5667/login` 后点桌面图标 | `desktop_icon_count=1`；双击后上述 iframe 链正常；console/pageerror 0；输出 `entry-fnos-fresh-login.txt` |
| `458d6d5` | 新增 `scripts/fnos_appcenter.sh`；`restart_app.sh` / `health_guard.sh` 在成功重启后恢复 App Center；`doctor.py` 增加“飞牛应用入口”检查 | check **746+54 EXIT=0**；doctor 输出 `OK 飞牛应用入口 App Center=running` |
| `3dcc38f` | `health_guard.sh` 每两分钟额外巡检一次：状态非 `running` 就拉回 `running`，覆盖 systemd `Restart=always` 或人工 `systemctl` 造成的状态丢失 | 已是 `running` 时不重复调用 start |

当前实时检查（`entry-appcenter-check.txt`）：

```text
appcenter-cli status trim.knowledgehub = running
doctor: OK  飞牛应用入口  App Center=running（桌面图标/另机入口依赖 running）
systemctl is-active kb-next kb-next-gw = active / active
```

17:34:01 新版 `health_guard.sh` 的两分钟巡检已实际运行（`logs/.health_guard.heartbeat` 更新）；17:31 之后 App Center 日志没有新的 `trim.knowledgehub class=start`，说明状态已是 `running` 时巡检只读状态、不重复启动。

防复发脚本用 stub 验证了 3 个场景（`entry-appcenter-stub-test.txt`，不触碰生产）：

1. `restart_app.sh`：`systemctl restart kb-next` 后调用 App Center，状态从 `start` 恢复到 `running`。
2. `health_guard.sh`：健康检查连续失败触发自动重启后，同样恢复 `running`；后续巡检看到已 `running` 不再 start。
3. 已是 `running` 时只查 status，不调用 start，避免每两分钟刷 App Center 日志或做无谓重启。

## 4. 截图与证据

- `entry-fnos-appcenter-before.png`：修复前应用中心已安装列表，“知识中枢”按钮为“启用”、桌面没有图标。
- `entry-fnos-open-new-agent.png`：修复后从飞牛桌面图标打开，窗口内是新的“智能体”页（iframe `/writing?embed=1`）。
- `entry-appcenter-check.txt`：17:35 现场 `status=running`、探活日志关键段、17:34 两分钟巡检心跳（17:31 后无新的 start 日志）、doctor、服务状态。
- `entry-appcenter-stub-test.txt`：重启脚本 / 健康守护 / 已 running 三个 stub 场景输出。
- `entry-fnos-fresh-login.txt`：全新登录后桌面图标与打开结果。

## 5. 边界与待办

- 本轮验证的是**本机通过飞牛 LAN 地址 `https://192.168.1.18:5667` 的登录与入口**（不是 127.0.0.1 loopback，也不是第二台物理电脑）；真正另一台电脑实机验收仍留给用户或复核者。
- 用户打开新智能体页的验收、Word 复验、用户最终确认仍未完成；不把 G6 写成全部通过。
- 根因修复后，项目内两条重启路径与两分钟巡检都能恢复 App Center 状态；若运维手工在项目外直接 `systemctl restart`，doctor 会给出 WARN，下一次 `health_guard.sh` 也会在 2 分钟内拉回 `running`。
- 未打 fpk、未推镜像。
