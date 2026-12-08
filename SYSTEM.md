# 知识中枢 · 系统说明（唯一权威）

> 改任何参数之前先看这里。目录：`/vol2/@appdata/trim.openclaw/rag-stack`
> 体检：`./kb.sh doctor` —— 任何异常先跑它，再谈别的。

## 1. 它是什么

一套本地知识库：把散落在 NAS 上的 pdf/docx/xlsx/ppt/md 抽文本、切片、向量化，
提供 **网页浏览 + 混合检索（向量 + BM25）+ 原文取回**。
纯自用，无登录、无多租户（要做"给别人用"需要另加权限层，见第 7 节）。

## 2. 组件与端口

| 组件 | 进程 | 端口 | 说明 |
|---|---|---|---|
| 网页界面 | `app.py` | 8765 | 浏览、检索、上传 |
| 检索 API | `api_server.py` | 8766 | `/api/search` `/api/get` `/api/stats` |
| 向量库 | LanceDB | — | `data/lancedb/` |
| 入库器 | `bulk_ingest.py` | — | 抽文本 → 分块 → 向量化写库 |
| OCR | `ocr_engine.py` | — | PaddleOCR，扫描件专用 |
| 采集 | `kb_collect.py` | — | 定时把新文件收进 `sources/` |

## 3. 唯一配置源

**`env.sh`** —— 所有开关只在这里改（线程、DPI、超时、分片数、温度阈值）。
守护和启动脚本全部 `source ./env.sh`，程序里不允许再写死这些值。

改完执行 `./kb.sh restart` 生效。

## 4. 定时任务（crontab 中与本栈相关的）

| 频率 | 任务 | 作用 |
|---|---|---|
| 每 2 分钟 | `health_guard.sh` | 自愈：app/api 挂了拉起来、日志轮转、磁盘告警 |
| 每 15 分钟 | `kb_ingest_daemon.sh` | 补拉入库分片（缺哪个补哪个） |
| 每 10 分钟 | `kb_collect.py` | 采集新文件进 `sources/` |
| 每 3 分钟 | `dsh_conv_sync.py` | 把 DSH 会话记录同步进库 |
| 每天 03:30 | `kb_backup.sh` | 备份 |
| 每天 05:30 | `hybrid_search.warm_sync` | 重建 BM25 索引 |
| 每天 06:00 | `restart_app.sh daily` | 每日重启应用（防内存泄漏） |
| 每天 08:30 | `wiki_engine.py optimize` | 索引整理 |
| 开机 | `start.sh` | 首次拉起 |

时段约束（`kb_ingest_daemon.sh` 内判断）：工作日 08:30–12:00、14:30–18:00 不跑重活；
周末和夜间全速。

## 5. 日常操作

```bash
./kb.sh doctor              # 体检（第一反应）
./kb.sh status              # 一句状态
./kb.sh search "关键词" 5    # 检索
./kb.sh get "来源路径"       # 取原文
./kb.sh queue               # 待 OCR / 失败明细
./kb.sh logs 60             # 入库日志
./kb.sh pause / resume      # 暂停 / 恢复入库
./kb.sh restart             # 重启分片
```

## 6. 故障处理

| 症状 | 处理 |
|---|---|
| 网页打不开 | `./kb.sh doctor` → 看 api_server/app 是否在跑 → `./kb.sh restart` 只管入库，应用用 `bash restart_app.sh` |
| 检索无结果，但队列在动 | `python -c 'import hybrid_search as h;h.warm_sync(force=True)'` 重建索引 |
| 大量文件进失败清单 | `./kb.sh queue` 看原因；引擎类错误（partially initialized / OOM）应重试而非拉黑 |
| 温度过高自动停 | 正常保护，降到 72°C 自动恢复，无需干预 |
| 入库不推进 | 查 `logs/ingest_daemon.log`；`data/.maintenance` 是否存在会挡住启动 |

## 7. 已知历史坑（都修了，别再踩）

1. **paddle 缓存目录不一致** → 引擎半初始化，344 份被误判永久失败。现统一到 `data/paddle-cache`。
2. **DPI 两处不一致**（程序 200 / 守护 120）→ 白烧 20% 时间。现只在 `env.sh`。
3. **OCR 超时 300 秒** → 5 页以上文件被 silent 截断。现 1800 秒。
4. **引擎故障写进失败清单** → 一次进程级故障永久拉黑几百份。现引擎类错误自动重置重试。
5. **MinerU 常驻服务空转烧 1 核** → 已停（本来走 CLI 且默认关闭）。

## 8. 目录约定

- 根目录只放**活代码**；一次性的验证/压测/截图脚本已归档到 `attic/scripts/`，备份在 `attic/bak/`。
- 新增脚本前先想：它是活的还是临时的？临时的写进 `attic/`。
- 数据结构：`data/*.json` 是状态，`sources/` 是源文件，`logs/` 是日志。

## 9. 要变成"能给别人用"还缺什么

1. 账号与权限（谁能看哪些库）
2. 上传与清洗的可视化界面（现在靠 `kb_collect.py` 扫目录）
3. 一键部署（打包 + 镜像）
4. 监控告警（现在只有 `doctor.py` 和日志）
5. 检索质量评测集（否则无法量化"好不好用"）
