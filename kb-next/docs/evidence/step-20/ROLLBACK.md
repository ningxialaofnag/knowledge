# 第 20 步（G6）正式回退演练

- 执行时间：2026-12-20 15:42:51–15:43:23 CST（共 23 秒）
- 执行人：生产切换执行会话（lead）
- 目的：验证 G6 要求的「停新产品/新网关 → 恢复旧 `kb-app`/`kb-gw` → 再切回新产品」可执行；旧 worker 全程不停。
- 原始命令输出：`docs/evidence/step-20/rollback-drill.log`

## 步骤与结果

1. 回退前：`kb-next active`、`kb-next-gw active`、`kb-app/kb-api/kb-gw inactive/disabled`；旧 worker 心跳 `15:42:01`。
2. 停 `kb-next-gw`、`kb-next`，启动旧 `kb-api`、`kb-app`。
   - **11 秒**后旧 8765 `/health` 与 8766 `/health` 均 200。
   - 启动旧 `kb-gw`，**12 秒**经飞牛 socket `/app/trim.knowledgehub/` 返回 200；`/api/about` 显示旧版 `0.0.109`。
   - 旧 worker 心跳继续更新到 `15:43:01`（旧服务启动期间未停 worker）。
3. 停旧 `kb-gw/kb-app/kb-api`，恢复 `kb-next`、`kb-next-gw`。
   - **9 秒**后新 `/healthz` 200，socket `/writing` 200。
   - 最终 `kb-next`/`kb-next-gw` active、旧三单元 inactive；8765 仅 127.0.0.1；`/api/version` = `1.0.0-rc.1`（commit `a8a728c`）；知识索引 5818 文档 / 107716 分块未变。
   - 全流程 23 秒；回退后恢复了新产品。

## 备注

- 回退/恢复会丢弃内存中的微信扫码会话；本窗口内没有已登录的微信通道（`channels=[]`），旧 Node 桥未启动，用户需按切换后的新版本重新扫码。
- 旧数据/旧代码未删除、未原地修改；如正式回退，按手册第 14.2 节继续处理新系统已写入的知识数据副本。
- 另机经飞牛入口实测、真实微信收发仍待用户完成；本次演练不计为 G6 通过。

---

## 可执行回退 Runbook（F7，2026-12-20 16:45 补）

> **执行边界：**
> - B/C/D 是本轮已演练的服务级回退（23 秒往返，证据 `rollback-drill.log`），可直接照抄；操作前先确认当前用户有 `sudo -n` 权限。
> - E 的生产知识索引替换、F 的长期入口/cron 回退**未在本轮演练中执行**；只在真实回退且确认需要时按手册 §14.2 由操作者执行并记录。
> - 任何情况下都不停止旧知识维护 worker，不删除旧库、旧数据、旧快照；旧 worker 心跳路径为
>   `/vol2/@appdata/trim.knowledgehub/rag-stack/logs/.conv_sync.heartbeat`。

```bash
B=/vol2/@appdata/trim.knowledgehub/kb-backups/product-switch-20261220
BK=$B/units-and-cron-20261220
KB=/vol2/@appdata/trim.knowledgehub
SOCK=$KB/rag-stack/run/kb.sock
```

### A. 回退前检查（只读）

```bash
date '+%F %T'
systemctl is-active kb-next.service kb-next-gw.service kb-app.service kb-api.service kb-gw.service
stat -c '%y' $KB/rag-stack/logs/.conv_sync.heartbeat
ss -ltnp | grep -E ':(8765|8766)\b' || true
```

### B. 停新产品、启旧核心/网关（已演练）

```bash
sudo systemctl stop kb-next-gw.service kb-next.service
sudo systemctl start kb-api.service kb-app.service

# 等旧 8765/8766 就绪，最多 30 秒
for i in $(seq 1 30); do
  h1=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/health || true)
  h2=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8766/health || true)
  [ "$h1" = 200 ] && [ "$h2" = 200 ] && break
  sleep 1
done
echo "old 8765=$h1 old 8766=$h2"

sudo systemctl start kb-gw.service
for i in $(seq 1 30); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --unix-socket "$SOCK" \
    http://localhost/app/trim.knowledgehub/api/about || true)
  [ "$code" = 200 ] && break
  sleep 1
done
echo "old gateway=$code socket=$SOCK"
```

### C. 回退校验点

```bash
systemctl is-active kb-api.service kb-app.service kb-gw.service
systemctl is-active kb-next.service kb-next-gw.service   # 应为 inactive
curl -fsS http://127.0.0.1:8765/api/about | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("version"), d.get("commit"))'
curl -fsS --unix-socket "$SOCK" http://localhost/app/trim.knowledgehub/api/about | head -c 500
stat -c '%y' $KB/rag-stack/logs/.conv_sync.heartbeat       # 回退前/后都应继续更新
```

验收：旧 8765/8766 健康、旧网关 socket 200、旧版本为 `0.0.109`、worker 心跳连续、8766 有一个监听者。任何一项不满足，不要继续做数据恢复，先按失败现场保留日志并回报。

### D. 恢复新产品（本次演练已执行）

```bash
sudo systemctl stop kb-gw.service kb-app.service kb-api.service
sudo systemctl start kb-next.service kb-next-gw.service
for i in $(seq 1 30); do
  curl -fsS http://127.0.0.1:8765/healthz >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS http://127.0.0.1:8765/healthz | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("code"), d.get("version"))'
curl -s -o /dev/null -w 'new gateway=%{http_code}\n' --unix-socket "$SOCK" \
  http://localhost/app/trim.knowledgehub/writing
systemctl is-active kb-next.service kb-next-gw.service
```

恢复新产品后，微信通道若未自动恢复登录态，需要用户重新扫码；`kb-next` 启动后核对 `/api/product/settings/channels`。

> **入口状态提醒（S-398，2026-12-20 补）**：上面的直接 `systemctl` 操作可能让 App Center 把 `trim.knowledgehub` 记成 `start`，新登录的飞牛桌面就没有“知识中枢”图标。确认入口生命周期仍指向新版时，执行 `sudo -n /usr/trim/bin/appcenter-cli start trim.knowledgehub`，再确认 `sudo -n /usr/trim/bin/appcenter-cli status trim.knowledgehub` 为 `running`。若已执行 F 把生命周期切回旧版，不能直接执行这条，否则会把旧服务拉起来——先确认/恢复新版 `trim-app-ctl` 与 `cmd/main`。

### E. 保存/恢复知识索引（仅当新产品已写入知识数据；本轮未执行）

本次切换后新产品的知识写入路径与旧 worker 共用 `rag-stack/data`。若确认新产品已写知识数据，按手册 §14.2：**先保存当前数据副本，再恢复切换前旧索引/图谱，旧 worker 全程不停止**。切换前快照：

```bash
OLD=$B/20261220_151236_old-data   # manifest 15450 文件，payload sha256 795f1a11...
sha256sum -c "$OLD/payload.tar.gz.sha256"  # 先校验归档
```

保存当前知识数据的完整副本（只读快照；命令由 `scripts/backup.sh` 提供）：

```bash
$KB/kb-next/scripts/backup.sh \
  --source $KB/rag-stack/data \
  --out-dir $KB/kb-backups \
  --label pre-rollback
# 记下输出的 SNAPSHOT 路径；不要删除
```

把旧数据解到 **空 staging 目录**校验（不会覆盖生产）：

```bash
STAGE=$(mktemp -d /tmp/kb-rollback-old.XXXXXX)
$KB/kb-next/scripts/restore.sh "$OLD" "$STAGE"
ls "$STAGE" | head
```

校验后，只从 staging 恢复与知识索引/图谱有关的目录/文件（轮询切换前 manifest 顶层）：`graph.json`、`kb.sqlite`、`lancedb/`、`bm25_fast/`、`knowledge_pages/`、`wiki/`、`wiki_staging/`、`worklib/`、`writing_v2/`、`classify/`。**不要整目录覆盖 `rag-stack/data`**，否则会覆盖旧 worker 当前数据和旧 Agent 资料。真实替换前先确认上述路径清单，并保留当前数据副本；本轮未执行该替换，不能把本节当作已演练。

### F. 长期留在旧版时的入口/cron 回退（本轮未演练）

E 解决数据、B/C 解决服务；若决定不再回到新产品，还需要把飞牛图标入口和主站守护从新产品切回旧版。执行前先保存当前新入口/新 cron：

```bash
sudo cp /etc/cron.d/trim-kb "$BK/trim-kb.new-before-rollback"
sudo cp /usr/local/sbin/trim-app-ctl "$BK/trim-app-ctl.new-before-rollback"
sudo cp /var/apps/trim.knowledgehub/cmd/main "$BK/app-cmd-main.new-before-rollback"

# 恢复切换前备份（这些备份是 2026-12-20 切换时留下的）
sudo cp "$BK/trim-kb.cron" /etc/cron.d/trim-kb
sudo install -m 0750 -o root -g root "$BK/trim-app-ctl.old" /usr/local/sbin/trim-app-ctl
sudo install -m 0755 -o root -g root "$BK/app-cmd-main.old" /var/apps/trim.knowledgehub/cmd/main
```

校验：`grep -nE 'health_guard|doctor|restart' /etc/cron.d/trim-kb` 指向旧版；`/usr/local/sbin/trim-app-ctl` 与 `/var/apps/trim.knowledgehub/cmd/main` 指向旧单元；再按 B/C 验证。要回到新产品时，用 `trim-kb.new-before-rollback` 和新入口备份恢复（不删除新设备数据）。

### G. 渠道边界

按用户 2026-12-20 变更，旧微信 token 不迁移、旧 Node 桥不作为常规回退；服务级演练时旧微信桥未启动，旧通道登录态不在本 runbook 自动化范围内。真实长期回退如需恢复旧微信，由用户明确确认后再启动旧桥/重新扫码，不能与新适配器同时轮询同一账号。
