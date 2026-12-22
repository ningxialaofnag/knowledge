# 部署手册（deploy/）

## 零、装完先验收（T4.1）

```bash
./deploy/accept.sh          # 快检 30 秒：服务/索引/检索/模型/配额/磁盘/工具/自动恢复
./deploy/accept.sh --full   # 再加：真跑一次问答 + 生成一份 Word（3-6 分钟，花一点模型钱）
```

全绿（`结论：N 项通过 / 0 失败`）才算装好；有红的按提示修。
装到别人机器上时，让对方把这条命令的输出发回来，比截图有用。

两种装法，选一种：

- **Docker（推荐给别人装）**：镜像只含代码和依赖，数据/资料/模型用卷挂载。
- **裸机（推荐本机/单机）**：`install.sh` 建 venv、装依赖、生成配置、启动。

## 一、Docker

```bash
cd deploy
cp .env.example .env          # 按需改端口/路径/认证
docker compose up -d --build  # 首次构建 5-10 分钟（torch CPU 轮子较大）
curl -s http://127.0.0.1:18765/health
```

默认映射：宿主机 `18765` → 容器 `8765`；数据卷：

| 卷 | 容器内 | 说明 |
|---|---|---|
| `../data` | `/app/data` | LanceDB、图、知识页、缓存（**可写，必须备份**） |
| `../sources` | `/app/sources` | 原始资料（只读挂载） |
| `../models` | `/app/models` | BGE 模型（只读） |
| `../logs` | `/app/logs` | 日志 |

模型目录要求：

```
models/
├── models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master/   # config.json + 权重
└── onnx/bge-small-zh-v1.5.onnx                                  # 可选（入库加速）
```

裸机安装默认会自动下载模型（HuggingFace 国内镜像，约 100MB）；离线机器可先按下面
手动放好，或用 `--skip-model-download` 跳过自动下载：

```bash
pip install modelscope
modelscope download --model AI-ModelScope/bge-small-zh-v1.5 \
  --local_dir models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master
```

## 二、裸机

```bash
./install.sh                     # 根目录入口：建 venv/装依赖/下模型/生成 .env/启动
./deploy/install.sh --yes        # 全默认不提问（脚本/远程执行）
./deploy/install.sh --systemd    # 另外装 systemd 服务（需 root）
./deploy/install.sh --no-start   # 只装依赖
./deploy/install.sh --no-cron    # 不动 crontab（默认会登记自愈/台账/开机自启）
./deploy/install.sh --skip-model-download  # 不自动下模型（离线机）

./deploy/cron.sh status         # 三条定时任务在不在（崩了自愈/台账/开机自启）
./deploy/cron.sh install        # 补登记，幂等，不重复
./deploy/cron.sh remove         # 只删自己那块，别人的 crontab 不动
```

- 幂等，可重复执行；已有 `venv/`、`.env` 不会被覆盖。
- 生成的 `.env` 默认开 Basic Auth（账号 `kb`，密码随机）。
- 启动等价于 `bash run_app.sh`（dev server，监听 `RAG_HOST:RAG_PORT`）。

## 三、生产建议

- 用 `deploy/kb.service`（systemd）或 compose 的 `restart: unless-stopped`，别靠 nohup。
- **单 worker 是硬约束**：LanceDB 文件锁 + 进程内 BM25，多 worker 会内存翻倍且索引不一致。
- 对外暴露时务必设 `RAG_AUTH_USER` / `RAG_AUTH_PASS`。
- 升级前备份 `data/`；`sources/` 只读挂载可防误删。

## 四、验证

```bash
# Docker：宿主机端口默认 18765
curl -s http://127.0.0.1:18765/health
curl -s --get --data-urlencode "q=数据贯通" --data-urlencode "k=1" http://127.0.0.1:18765/api/search
python3 deploy/tests/mcp_smoke.py http://127.0.0.1:18765

# 裸机：默认 8765
curl -s http://127.0.0.1:8765/health
python3 deploy/tests/mcp_smoke.py http://127.0.0.1:8765
```

## 五、fpk 安装包（T3.9，推荐装到别人机器）

```bash
./deploy/build_fpk.sh                     # 完整包：代码 + Node 22 + ONNX 嵌入模型
./deploy/build_fpk.sh --no-models         # 瘦包（约 10MB，模型需联网下载）
./deploy/build_fpk.sh --with-weights      # 连 torch 权重一起带（+184MB，兜底用）
# 产物：dist/kb-agent_<版本>_all.fpk
```

在目标 NAS 的「应用中心 → 手动安装」上传 fpk，或：

```bash
sudo /usr/trim/bin/appcenter-cli install-fpk dist/kb-agent_1.0.0_all.fpk
```

装完做两件事：

1. 编辑 `/var/apps/kb-agent/etc/kb-agent.env`，填 `DEEPSEEK_API_KEY`（也可在网页
   「系统设置 → 模型服务」里填，走环境变量引用，不落明文进代码目录）；
2. 应用中心里启动，浏览器开 `http://<NAS-IP>:8765/agent`。

包结构：`manifest`（版本/端口/显示名）+ `cmd/`（install/main/upgrade/uninstall 生命周期）
+ `config/`（运行用户、共享目录）+ `ui/`（桌面图标）+ `app.tgz`（代码/Node/模型，
安装时解到 `target/`）。**数据在 `var/`，升级只换 `target/`，知识库和会话不动。**

## 六、升级与卸载

```bash
./deploy/upgrade.sh --from /path/to/new/rag-stack   # 备份旧代码→覆盖→装依赖→重启；失败自动回滚
./deploy/uninstall.sh                               # 停服务，保留数据
./deploy/uninstall.sh --purge                       # 连数据一起删（要输 DELETE 确认）
```

升级规则：只替换代码，`data/ sources/ inbox/ .env models/` 不动；旧代码备份在
`backups/code-<时间>.tar.gz`。

## 七、诊断与配额

```bash
./venv/bin/python tools/diag.py            # 生成 exports/diag-*.zip（健康/配额/库计数/日志尾部）
./venv/bin/python tools/diag.py --json     # 只看摘要
curl -s http://127.0.0.1:8765/api/chat/quota
```

配额（`quota.py`，写入前拦，超限返回 429/友好提示）：

| 键 | 默认 | 拦什么 |
|---|---|---|
| `RAG_QUOTA_ATTACH_MB` | 1024（默认沿用 `RAG_MAX_FILE_MB`） | 单个附件/上传文件配额 |
| `RAG_QUOTA_INBOX_MB` | 20480 | 收件箱总量（用户上传原件） |
| `RAG_QUOTA_DATA_MB` | 30720 | 数据目录（向量库/会话） |
| `RAG_QUOTA_MAX_SESSIONS` | 2000 | 会话条数 |

上传的 HTTP 总量上限：单文件 `RAG_MAX_FILE_MB`（默认 1024MB）；单次请求（多文件/整文件夹）`RAG_MAX_UPLOAD_MB`（默认 4096MB），且程序会把它夹到不小于单文件上限。收件箱总量仍由 `RAG_QUOTA_INBOX_MB` 兜底。

诊断包只在本机生成、不外发；转发给别人前先看一眼日志里有没有敏感内容。

## 八、验收脚本

```bash
./venv/bin/python tests/test_t39.py       # 39 项：配额/诊断/fpk 结构/安装生命周期
```
