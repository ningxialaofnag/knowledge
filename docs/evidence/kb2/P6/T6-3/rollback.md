# T6-3 回退点与恢复演练

> 本轮切换成功，未执行生产回退；本文件记录回退点、已做的恢复演练与失败时的命令。生产数据恢复必须另行确认，避免覆盖切换后的新增入库。

## 1. 回退点

| 项 | 位置 | 说明 |
|---|---|---|
| 切换前产品数据 | `/vol2/@appdata/trim.knowledgehub/kb-backups/product/20261225_033001_product.OgXYC7` | 03:30 每日备份，06:00 自动重启前；442 文件、135,994,097 字节；payload sha256 `a08304ae54af28c4c0e23bd9a324c99cd31ce626e149f9b897752441b768fc39`，与 manifest/sha 文件一致 |
| 旧站重启前数据快照 | `/vol2/@appdata/trim.knowledgehub/kb-backups/product/20261225_073353_t6-3-before.pTC9p8` | 07:34 在 `kb-next` 已为 2.0.0、旧站尚未重启时取；448 文件、132,247,190 字节；payload sha256 `83b1eafe1e337d324be140358cc8becce003451e4c76b0df500617433cc43944`，与 manifest/sha 文件一致 |
| P0 历史回退点 | `/vol2/@appdata/trim.knowledgehub/kb-backups/kb2-p0-20261224-142424` | 12-24 14:24 的 systemd、旧 drop-in、产品库、data/product 与版本/关于接口；早于本轮，若使用会丢失 12-24 14:24 之后的数据写入 |
| 当前代码/版本 | `cf57bed`（标签 `handoff-lead-20261225-0505`） | 2.0.0 版本提交；此前 T6-1 验收状态为 `e11ef96`（标签 `handoff-lead-20261225-0455`，版本 1.6.6，含 2.0 代码） |
| 生产单元 | `/etc/systemd/system/kb-next.service`、`kb-app-legacy.service`、`kb-next-gw.service`、`kb-api.service` | 本轮未修改；当前过程见 `after-switch.txt`、`restart-source.txt` |

## 2. 恢复演练（已执行，临时目录）

```bash
SNAP=/vol2/@appdata/trim.knowledgehub/kb-backups/product/20261225_073353_t6-3-before.pTC9p8
TARGET=$(mktemp -d /tmp/kb-t6-3-restore.XXXXXX)
PYTHON=python3 ./kb-next/scripts/restore.sh "$SNAP" "$TARGET"
```

结果：`archive sha256 ok`；`restored files ok: 448`；`sqlite integrity ok`；`RESTORE_OK`；退出 0。证据 [restore-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/restore-check.txt>)。临时目录已清理，未改生产数据。

## 3. 生产数据失败时（未触发，命令供需要时使用）

先确认确实是 2.0.0 导致的数据问题；会丢失切换后的新增写入，必须经用户确认。

```bash
# 1) 停止核心与旧站，避免恢复过程中写入
sudo -n systemctl stop kb-next kb-app-legacy kb-next-gw

# 2) 保留当前数据，不直接删除
cd /vol2/@appdata/trim.knowledgehub/rag-stack
mv data/product "data/product.2.0.0-failed-$(date +%Y%m%d-%H%M%S)"

# 3) 用切换前快照恢复到 data/product；恢复到空目录，脚本拒绝覆盖
PYTHON=python3 ./kb-next/scripts/restore.sh \
  /vol2/@appdata/trim.knowledgehub/kb-backups/product/20261225_033001_product.OgXYC7 \
  data/product

# 4) 启动服务并复核
sudo -n systemctl start kb-next kb-app-legacy kb-next-gw
# 验证 /api/version、8770、网关与四服务
```

## 4. 代码/版本回退的边界

- 本轮 T6-3 **没有代码改动**；`kb-next` 06:00 加载的代码就是已提交的 `cf57bed`；旧站 07:34 加载同一工作树。数据备份可恢复到 03:30 或 07:34。
- 若仅需回退版本标识/文档，撤销 `cf57bed` 后重启即可（会把版本名回到 1.6.6；**不会撤回 P1–P5 的 2.0 功能代码**，因为这些代码在 T6-1 及之前已提交）。
- 若需回退到 2.0 功能之前的 1.6.6 代码，须从 P1 之前的代码提交另建回退方案并在隔离环境验证，不能只靠 P0 数据备份；这属于失败后的独立处置，本轮未执行、未改动。
- P0 备份的 systemd 目录含旧 2.0 drop-in；**不要直接恢复旧 drop-in**，除非目标确实是 12-24 14:24 的旧 2.0 运行态。

## 5. 结论

- 切换前（03:30）与切换后（07:34）产品备份均已校验，`restore.sh` 恢复演练通过（448 文件、SQLite 完整性 OK）。
- 当前生产 2.0.0 正常，回退命令可复看；本轮未触发回退、未覆盖生产数据、未改 A1–A8。
