# 知识中枢独立化评估（v1，2026-12-04）

> 目标：从"本机自用的一套脚本"变成"别人机器上装得下、跑得稳、接得上"的独立系统。
> 本文只讲差距、方案和顺序；接入方法见 [INTEGRATION.md](INTEGRATION.md)。

## 一句话结论

**内核已经是可用的产品，外壳还是私人脚本。** 检索质量、数据规模、页面、API 都在线；
缺的是"分发、配置、鉴权、运维、升级"这五件外壳工作，以及把内部依赖（OpenClaw 的
LLM 配置、mineru、cron、`/vol2` 路径）从主流程里剥掉。

## 一、现在有什么（底子比想象中好）

| 能力 | 现状 | 评价 |
|---|---|---|
| 检索 | LanceDB 向量 + BM25 混合，5410 篇 / 72959 块，单查 ~250ms | 可直接对外 |
| 页面 | 首页、图谱、知识页、上传、评估 | 可用，风格定制过 |
| API | 8765（主站，混合检索）/ 8766（轻量 API） | 端点够用，缺统一文档 |
| 配置 | `config.py` 已支持 `RAG_*` 环境变量覆盖 | 方向对，但默认值仍写死本机 |
| 安全 | 可选 Basic Auth、CORS 收敛、上传白名单、路径校验 | 有骨架，**默认关闭** |
| 稳定性 | 健康检查 + cron 自愈 + 文件锁 + 原子写 | 单机可用，非服务化 |

## 二、还差什么（按"别人装不上/跑不起来"排序）

### 1. 没有可交付的安装形态（最硬的门槛）
- 没有 `requirements.txt` / 镜像 / 安装脚本；现在这套是 `venv` 里 228 个包（含 CUDA 全家桶）
  的"现场快照"，别人无法复现。
- 模型（320MB）靠本机 `models/` 目录，来源和版本没记录。
- 数据、资料、代码混在一个 26GB 目录里：`venv` 8.2G、`sources` 16G、`data` 1.8G。

**要做**：代码与数据分离；锁定依赖；提供 Docker 镜像（推荐）与裸机 `install.sh`；
模型下载脚本（ModelScope / HF 镜像）；`.env` 模板；版本号与升级说明。

### 2. 路径与外部依赖写死
- `config.py` 默认值、`dsh_bridge.py`、`dsh_monitor.py`、`shot_all.py`、
  `verify_kb_integration.py` 里有 `/vol2` 绝对路径。
- `health_guard.sh`、`kb.sh`、`start.sh`、`kpage_run.sh`、`night_run.sh` 等脚本
  同样写死目录；cron 里也是绝对路径。
- LLM 问答（`/api/ask`）读 OpenClaw 的 `openclaw.json`；`/api/upload` 的深度解析依赖
  mineru；夜间编译依赖 cron。这些都必须在"别人机器上"变成可选件。

**要做**：主流程只依赖 `RAG_*` 环境变量；外部能力做成"没配就降级"；cron 任务收进
`deploy/tasks/`（或 systemd timer），不再靠宿主机 crontab。

### 3. 只有一个"主人"，没有多用户/多库
- 现在默认无认证、绑 `0.0.0.0`；一旦给别人用，等于把全部文档裸奔在局域网上。
- 没有"谁能看哪份文档"的概念，也没有租户/知识库隔离。

**要做（P1）**：默认开启 Basic Auth 并自动生成密码；给外部应用发独立 token（可吊销、
可限额）；P2 再谈多库/字段级权限。家用/小团队阶段，"一个库 + 一个 token"足够。

### 4. 没有运维闭环
- 没有备份/恢复脚本（LanceDB 增量文件 + `data/` 下的 JSON 状态 + `sources/`）；
- 没有升级/回滚流程；没有版本号和变更日志；
- 日志靠 `log_rotate.py` + cron；健康检查靠外部脚本。

**要做**：`kb backup` / `kb restore`（打包 data + sources 清单 + 版本号）；
升级 = 拉新镜像 + 跑一次数据迁移检查；版本号写进 `/health`。

### 5. 接入协议不成体系
- 现在只有零散的 HTTP 端点和 `kb.sh`；第三方（WorkBuddy、Dify、自研 Agent）没有
  稳定的接入面。
- 本次已补：`/api/get`（单端口取全文）+ MCP 服务器（`mcp_kb_server.py`）+ 接入手册。

**要做（P1）**：HTTP 接口版本化（`/api/v1/...` 别名）、OpenAPI 描述、MCP over HTTP
网关（解决跨用户/跨机不能跑本地脚本的问题）、调用审计。

## 三、目标形态

```
┌──────────────┐  ┌──────────────┐  ┌──────────────┐
│ WorkBuddy    │  │ DSH / Claude │  │ Dify / 自研   │
│ (HTTP/curl)  │  │ (MCP stdio)  │  │ (HTTP)        │
└──────┬───────┘  └──────┬───────┘  └──────┬───────┘
       │                 │                 │
       └────────── 接入层：REST + MCP ──────┘
                          │
              ┌───────────▼───────────┐
              │ 核心服务 kb-stack      │  单容器 / 单进程
              │ Flask + LanceDB + BGE  │  gunicorn 1 worker/8 threads
              └───────┬───────────────┘
        ┌─────────────┼─────────────┐
   data/(可写)   sources/(只读)   models/(只读)
```

部署拓扑建议：
- **单机自用**：裸机 venv + systemd（`deploy/install.sh --systemd`）。
- **给别人装**：Docker Compose，三个卷分开挂，镜像自带代码与依赖，数据不进镜像。
- **多应用共用**：核心服务只暴露一个端口（默认 8765），外部应用一律走 HTTP 或 MCP 网关，
  不允许各自读文件。

## 四、路线图

### P0（本次已做，可验证）
- [x] `mcp_kb_server.py`：stdio MCP，工具 `kb_search` / `kb_get` / `kb_stats`，零第三方依赖
- [x] `/api/get`：8765 单端口取全文（与 8766 兼容）
- [x] `deploy/`：Dockerfile、compose、`.env.example`、`install.sh`、systemd unit、`wsgi.py`
- [x] `deploy/tests/mcp_smoke.py`：真实握手冒烟
- [x] `docs/INTEGRATION.md`：第三方接入手册（含 WorkBuddy 话术）
- [x] `run_app.sh` 去写死路径

### P1（让"别人能装"真正成立，约 3-5 天）
- [ ] Docker 镜像实测（CPU 版 torch，目标镜像 <1.5GB；用 ONNX 替换 torch 后可 <400MB）
- [ ] 模型一键下载（ModelScope 优先，HF 镜像兜底），校验 SHA256
- [ ] 备份/恢复：`deploy/backup.sh` / `restore.sh`（data + 资料清单 + 版本号）
- [ ] 鉴权默认开：安装时生成随机密码；给应用发 token；`/health` 带版本与库统计
- [ ] 空库冷启动验证（没有 LanceDB 表时首页/检索/上传不报错）
- [ ] 接口版本化 + OpenAPI（`/api/v1/search` 等别名，旧路径保留）
- [ ] MCP over HTTP 网关（`mcp_kb_http.py`），解决跨用户/跨机接入
- [ ] 数据迁移检查（启动时校验 LanceDB schema 版本）

### P2（产品化，1-2 周）
- [ ] 多库/多租户、文档级权限
- [ ] 入库队列服务化（现在靠脚本 + cron），带失败重试与进度
- [ ] Web 首次启动向导（选目录、下模型、设密码）
- [ ] 查询侧 ONNX 化，去掉 torch 依赖
- [ ] 调用审计与限流面板
- [ ] CI：构建 + 冒烟 + 检索质量回归（现有 `verify_audit.py` 可复用）

## 五、关键决策与坑

1. **单 worker 是硬约束**：LanceDB 写入有跨进程文件锁，BM25 索引在进程内存里。
   多 worker 会内存翻倍且各 worker 索引不一致。要扩容就上多机 + 只读副本，别加 worker。
2. **别把 `sources/` 打进镜像**：16GB 且含业务资料；镜像只装代码，资料用卷挂载。
3. **torch 是最大体积来源**：查询只需要编码一条 query，ONNX Runtime 已能逐位一致
   （`embed_onnx.py` 有验证记录），P1 应切过去，镜像可缩到 1/4。
4. **认证要默认开**：`0.0.0.0` + 无认证 = 局域网内任何人可读全部文档。给别人装时
   安装脚本必须生成密码。
5. **外部能力必须可缺省**：mineru、LLM、OpenClaw 配置缺省时，检索/上传/页面要正常，
   只有对应功能降级并给出提示。
6. **数据是资产**：升级前先备份 `data/`；`sources/` 只读挂载，避免误删。

## 六、本次交付物

| 文件 | 作用 |
|---|---|
| `mcp_kb_server.py` | MCP 服务器（stdio，标准库实现） |
| `deploy/Dockerfile` | 镜像定义（代码+依赖，数据外挂） |
| `deploy/docker-compose.yml` | 一键起服务（端口/卷可配） |
| `deploy/install.sh` | 裸机安装/升级 |
| `deploy/kb.service` | systemd 单元模板 |
| `deploy/requirements-server.txt` | 服务端依赖锁定 |
| `deploy/.env.example` | 配置模板 |
| `deploy/tests/mcp_smoke.py` | MCP 冒烟测试 |
| `docs/INTEGRATION.md` | 第三方接入手册 |

**已验证**：MCP 握手/工具调用、`/api/get`、检索与统计接口、冒烟脚本全绿。
**未验证**：Docker 构建（本机未跑 build）、全新机器安装（需要另一台机器或容器实测）。
