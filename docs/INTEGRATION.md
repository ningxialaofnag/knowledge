# 知识中枢接入手册（v1）

> 给三类接入方：**同机 Agent（DSH / Claude / Cursor）**、**WorkBuddy**、**跨机应用（Dify / 自研）**。
> 一句话：能走 HTTP 就走 HTTP；同机同用户的 Agent 可以用 MCP 少写胶水代码。

## 0. 先记住三件事

1. 知识中枢是一个 **HTTP 服务**，默认 `http://127.0.0.1:8765`（局域网 `http://192.168.1.18:8765`）。
2. 三个端点就够用：`/api/search`（检索）、`/api/get`（取全文）、`/api/stats`（规模）。
3. **WorkBuddy 以 `workbuddy` 用户运行，读不到 `trim.openclaw` 的 700 目录**，所以它用
   HTTP（终端里 `curl`）最稳；MCP 只适合同机同用户的 Agent。

## 1. HTTP API

### 1.1 端点

| 方法 | 路径 | 参数 | 说明 |
|---|---|---|---|
| GET | `/health` | — | 存活检查，`{"status":"ok",...}` |
| GET | `/api/search` | `q`（必填）、`k`（1-50，默认 8）、`slim=1`、`max_text`（100-4000） | 混合检索（向量+BM25），返回片段与相关度 |
| GET | `/api/get` | `source`（必填，检索结果里的 source）、`max_chars`（默认 20000） | 取文档全文 |
| GET | `/api/stats` | — | 文档数、分块数、知识页、节点/边 |
| POST | `/api/ask` | JSON `{"question": "..."}` | LLM 问答（依赖本机 LLM 配置，可不用） |
| POST | `/api/upload` | multipart `file` | 上传入库（可选） |

### 1.2 认证
- 默认**未开启**（局域网自用）。
- `.env` 里设了 `RAG_AUTH_USER` / `RAG_AUTH_PASS` 后，除 `/health` 外都要 Basic Auth：
  `curl -u user:pass ...` 或 `Authorization: Basic base64(user:pass)`。

### 1.3 示例

```bash
# 检索（--noproxy '*' 是因为本会话的 HTTP_PROXY 会劫持本地请求）
curl -s --noproxy '*' --get \
  --data-urlencode "q=数据贯通" --data-urlencode "k=3" --data-urlencode "slim=1" \
  http://127.0.0.1:8765/api/search | python3 -m json.tool | head -40

# 取全文（source 用上一步返回的 source）
curl -s --noproxy '*' --get \
  --data-urlencode "source=2022年信息化项目/.../xxx.doc" --data-urlencode "max_chars=5000" \
  http://127.0.0.1:8765/api/get

# 规模
curl -s --noproxy '*' http://127.0.0.1:8765/api/stats
```

### 1.4 返回结构（search）

```json
{
  "query": "数据贯通",
  "mode": "hybrid",
  "count": 3,
  "elapsed_ms": 246.8,
  "results": [
    {
      "source": "2022年信息化项目/.../xxx.doc",
      "text": "片段内容……",
      "score": 0.83,
      "vec_score": 0.79,
      "kw_score": 0.91,
      "matched": "向量+关键词"
    }
  ]
}
```

- `score` 越大越相关；`vec_score` 是向量相似度，`kw_score` 是关键词分。
- `source` 是**库内逻辑路径**（相对 `sources/`），传给 `/api/get` 即可取全文。

### 1.5 Python 客户端（30 行以内）

```python
import requests

BASE = "http://127.0.0.1:8765"          # 跨机换成 http://192.168.1.18:8765
AUTH = None                              # 开了认证就写 ("kb", "password")

def search(q, k=5):
    r = requests.get(f"{BASE}/api/search", params={"q": q, "k": k, "slim": 1},
                     auth=AUTH, timeout=60).json()
    return r["results"]

def get_text(source, max_chars=20000):
    return requests.get(f"{BASE}/api/get", params={"source": source, "max_chars": max_chars},
                        auth=AUTH, timeout=60).json()["content"]

for hit in search("数据贯通"):
    print(hit["score"], hit["source"])
```

## 2. MCP（stdio）

`mcp_kb_server.py` 只用 Python 标准库，把上面三个端点包装成三个工具。

### 2.1 配置

Claude Desktop / Cursor / 其他兼容客户端（`mcpServers` 结构）：

```json
{
  "mcpServers": {
    "kb": {
      "command": "python3",
      "args": ["/vol2/@appdata/trim.openclaw/rag-stack/mcp_kb_server.py"],
      "env": { "KB_API_URL": "http://127.0.0.1:8765" }
    }
  }
}
```

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `KB_API_URL` | `http://127.0.0.1:8765` | 知识中枢地址 |
| `KB_USER` / `KB_PASS` | 空 | 开了 Basic Auth 时填 |
| `KB_TIMEOUT` | `30` | HTTP 超时（秒） |
| `KB_NAME` | `kb` | MCP 服务器显示名 |

### 2.2 工具

| 工具 | 参数 | 返回 |
|---|---|---|
| `kb_search` | `query`、`k`、`max_text` | 命中列表：来源、相关度、片段 |
| `kb_get` | `source`、`max_chars` | 文档全文 |
| `kb_stats` | — | 文档数、分块数、知识页 |

### 2.3 自测

```bash
cd /vol2/@appdata/trim.openclaw/rag-stack
./venv/bin/python deploy/tests/mcp_smoke.py http://127.0.0.1:8765
# 期望：initialize / tools/list / kb_stats / kb_search / kb_get / error handling 全 OK
```

### 2.4 权限注意
MCP 是"客户端拉起一个本地进程"，进程以**客户端自己的用户**运行。
- 同机同用户（DSH、你自己 shell 里的 Claude/Cursor）：直接可用。
- WorkBuddy（`workbuddy` 用户）：读不到本目录（`/vol2/@appdata/trim.openclaw` 是 700），
  会 `Permission denied`。两个解法：把 `mcp_kb_server.py` 复制到 `/opt/kb-mcp/`（需 root，
  且目录 755），或让它走 HTTP（见下节，推荐）。

## 3. WorkBuddy 怎么接（推荐 HTTP）

WorkBuddy 有终端/工具调用能力，直接给它一段"使用说明"，它就会 `curl` 知识中枢。

### 3.1 直接发给 WorkBuddy 的话（可复制）

```
你现在可以访问本机的「知识中枢」企业知识库，写方案/报告/PPT/公文找素材时优先用它，
不要凭空编造资料。

接口（HTTP，无需登录）：
1) 检索：
   curl -s --noproxy '*' --get \
     --data-urlencode "q=关键词" --data-urlencode "k=5" --data-urlencode "slim=1" \
     http://127.0.0.1:8765/api/search
   返回 results[]，每条有 source（来源路径）、text（片段）、score（相关度）。
2) 取全文：
   curl -s --noproxy '*' --get \
     --data-urlencode "source=<上一步的 source>" --data-urlencode "max_chars=20000" \
     http://127.0.0.1:8765/api/get
3) 看库规模：curl -s --noproxy '*' http://127.0.0.1:8765/api/stats

使用规则：
- 引用资料时注明来源路径；找不到就直说没检索到，不要编。
- 先检索再写；k 默认 5，必要时加到 10。
- 本机代理可能劫持本地请求，curl 一定带 --noproxy '*'。
- 若返回 401，说明知识中枢开了认证，向我索取账号密码。
```

### 3.2 想用 MCP 的话
WorkBuddy 支持标准 `mcpServers` 配置（用户级 `mcp.json` / 项目级 `.mcp.json`，或在
「设置 → MCP」里添加）。但见 2.4 的权限问题：需要先把脚本放到 workbuddy 可读的路径
（`/opt/kb-mcp/mcp_kb_server.py`，755），再配：

```json
{
  "mcpServers": {
    "kb": {
      "command": "/usr/bin/python3",
      "args": ["/opt/kb-mcp/mcp_kb_server.py"],
      "env": { "KB_API_URL": "http://127.0.0.1:8765" }
    }
  }
}
```

## 4. 其他接入方

### Dify（本机 18080）
- 工具 → 自定义工具 → 用 OpenAPI 描述导入 `/api/search`、`/api/get`；
- 或工作流里用 HTTP 请求节点：`GET http://192.168.1.18:8765/api/search?q={{query}}&k=5&slim=1`。
- Dify 在容器里，用宿主局域网 IP，不要用 `127.0.0.1`。

### n8n / 自研服务
用 1.5 的 Python 片段即可；并发高时注意单进程 8 线程，重查询约 1s。

### DSH（本会话）
已有内置检索工具；如需 MCP 版本，把 2.1 的配置加到 profile 的 MCP 配置即可。

## 5. 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| 502 / 空响应 | 本机 `HTTP_PROXY` 劫持 | curl 加 `--noproxy '*'`，或 `unset HTTP_PROXY HTTPS_PROXY` |
| 401 | 开了 Basic Auth | 带 `-u user:pass` 或 `KB_USER/KB_PASS` |
| 连接拒绝 | 服务没起 | `bash run_app.sh`；看 `logs/app.log` |
| 首次查询很慢 | BM25 预热（7 万块，1-3 分钟） | 等 `/health` 返回 ok 再用 |
| `found: false` | source 路径不完全一致 | 重新 `kb_search` 复制精确 source |
| MCP 报 Permission denied | 客户端用户读不到脚本 | 见 2.4 |

## 6. 稳定性承诺（v1）

- `/api/search`、`/api/get`、`/api/stats` 的字段在 v1 内不变；新增字段只增不改。
- 未来上 `/api/v1/...` 别名，旧路径保留至少两个大版本。
- 接入方请只依赖 `source` / `text` / `score` / `content` 这几个字段，其余为内部字段。
