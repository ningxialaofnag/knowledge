# 1.6.6 发版后临时残留清理（2026-12-23）

按 2026-12-22 用户批准的“清理本项目过时临时文件”口径，1.6.6 公开发行收口后，把 1.5.0 / 1.6.2 / 1.6.6 历次发版在本机临时目录留下的可重建残留清掉。不涉及产品代码、运行数据、证据链或 NAS。

## 已删除

| 位置 | 项数 | du 占用 | 内容 |
|---|---:|---:|---|
| `/private/tmp/kb-*` | 133 | 98,640 KB（约 96.3 MiB） | 演示实例启动/停止日志、打包与发布日志、推送/校验临时输出、`kb-shots-150/160/160b/166` 临时截图目录、`kb-release-session.jsonl`、`kb-session-166.jsonl` 等发布用会话导出、空的 DMG 挂载点目录 |
| `$TMPDIR/kb-*` | 41 | 918,944 KB（约 897.4 MiB） | 9 个 `kb-nas-*.bundle`（各次从 NAS 取回代码用的临时 git bundle；提交已合入主线历史）、32 个 `kb-next-test-*` 测试临时目录 |
| **合计** | **174** | **1,017,584 KB（约 993.7 MiB）** | |

- 删除前用 `lsof` 核对：以上路径没有进程占用；`$TMPDIR/kb-*` 中除 bundle 外全部是 `kb-next-test-*` 目录。
- 临时截图目录与 `docs/screenshots/` 逐一核对：`kb-shots-166`、`kb-shots-150` 全部有仓库正式副本；`kb-shots-160b` 也全部存在；`kb-shots-160` 有 4 张 1.6.0 中间候选（`37-settings-classify.jpg`、`37-classify-test-full.jpg`、`37-classify-test-embed.jpg`、`38-docs-wps.jpg`）在仓库与说明中均无引用。
- 删除后复核：`/private/tmp/kb-*`、`$TMPDIR/kb-*` 均剩 **0** 项；`df -k /` 可用空间 1,319,030,720 KB → 1,320,032,136 KB，增加 1,001,416 KB（约 978 MiB，系统同期写入会使数值略有出入）。
- 删除方式为 `rm -rf`，按删除前列出的绝对路径逐项处理，不经过废纸篓、不跟随符号链接。

## 未动

- `dist/`：1.6.6 的 FPK（98,300,560 字节）、macOS DMG（67,975,930 字节）与用户手册 PDF。
- 本机已安装应用与运行数据（`~/Applications/知识中枢.app`、`~/Library/Application Support/知识中枢/`）、源仓库 `data/`、`sources/`、`models/`、`venv/`、`kb-next/.venv/`。
- `docs/evidence/`、Git 历史与标签、许可文件；个人目录（`~/Music`、`~/Downloads` 等）。
- NAS 生产：只读查询过状态，未改代码、配置或服务。

## 清理后复核

- 清理后本机 8765 / 8767 `/api/version`、8768 `/api/product/status` 均为 **1.6.6**，与清理前相同；四组件在线。
- 本证据文件随 1.6.6 收尾提交进入主线并同步两镜像。
