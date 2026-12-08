# WorkBuddy 对接知识中枢 · 一页说明

> 给 WorkBuddy（腾讯 CodeBuddy 内核）或任何外部 Agent 看的对接页。目录与端口以本机实际部署为准。

## 0. 一句话

知识中枢是局域网内的企业知识库（5681 份文档 / 7.4 万块，混合检索），提供 **HTTP API**：检索、取全文、看规模。
**只走 HTTP，不要尝试读本机文件**（代码目录 700 私有，workbuddy 用户无权访问）。

## 1. 地址

| 用途 | 地址 |
|---|---|
| 演示页面（人看） | http://192.168.1.18:8765 |
| API 基址 | http://192.168.1.18:8765/api |
| 健康检查 | http://192.168.1.18:8765/api/health |

- 代码目录（需 root、**WorkBuddy 不要读**）：`/vol2/@appdata/trim.openclaw/rag-stack`
- 旧检索端口 8766 仍在服务，但**只用 8765**，检索/取全文/统计都在这个端口。
- 当前**无鉴权**（局域网内网），后续会加 Basic Auth / token；返回 401 时找管理员要账号。

## 2. 三个接口

### 检索
```
GET /api/search?q=关键词&k=5&slim=1
```
- `q`：检索词，中文直接传，URL 编码
- `k`：条数，默认 8，建议 3~8
- `slim=1`：精简返回（省 token，只给 source/text/score），**Agent 调用建议始终带**
- `max_text`：每块正文截断字数，默认 1200

返回：
```json
{"count":3,"elapsed_ms":1273,"mode":"hybrid",
 "results":[{"source":"2022年信息化项目/xxx/yyy.doc","text":"命中片段…","score":0.83}]}
```

### 取全文
```
GET /api/get?source=<上一步的 source 原样>&max_chars=20000
```
- `source` 必须原样回传（含中文、斜杠、空格），**务必 URL 编码**
- 返回 `{"ok":true,"chars":500,"content":"全文…"}`

### 规模
```
GET /api/stats
```

## 3. 调用规则（写给 Agent）

1. 写方案、报告、PPT、公文前，**先检索再写**，不要凭空编。
2. 引用要注明来源（`source` 字段就是文档相对路径）。
3. 检索不到就直说"知识库中没有相关材料"，不要编造文档名。
4. 取全文前先用检索拿到准确的 `source`，不要自己拼路径。
5. **超时设 90 秒**：索引重建期间单次检索可能排队 1~3 分钟（服务不会挂）。
6. 本机有 `HTTP_PROXY` 时，curl 必须带 `--noproxy '*'`，否则本地端口得到 502。

## 4. 可粘贴给 WorkBuddy 的指令

```
你可以访问本机「知识中枢」企业知识库（局域网内、无需鉴权），写方案/报告/PPT/公文找素材时优先用它，不要编造。

- 演示页面：http://192.168.1.18:8765
- 检索：curl -s --noproxy '*' --get --data-urlencode "q=关键词" --data-urlencode "k=5" --data-urlencode "slim=1" http://192.168.1.18:8765/api/search
- 取全文：curl -s --noproxy '*' --get --data-urlencode "source=<检索结果里的 source 原样>" --data-urlencode "max_chars=20000" http://192.168.1.18:8765/api/get
- 看规模：curl -s --noproxy '*' http://192.168.1.18:8765/api/stats

规则：先检索再写；引用注明来源；没检索到就直说；source 必须 URL 编码；curl 必须带 --noproxy '*'；超时设 90 秒（索引重建时会排队）；返回 401 找管理员要账号。
```

## 5. 想让 WorkBuddy 用原生 MCP 工具（可选，需 root）

WorkBuddy 支持标准 `mcpServers`，但它是 `workbuddy` 用户，读不到 700 私有目录，需先让脚本可读：

```bash
sudo mkdir -p /opt/kb-mcp && sudo cp /vol2/@appdata/trim.openclaw/rag-stack/mcp_kb_server.py /opt/kb-mcp/ \
  && sudo chmod -R a+rX /opt/kb-mcp
```

WorkBuddy 的「设置 → MCP」加：

```json
{"mcpServers":{"kb":{"command":"/usr/bin/python3","args":["/opt/kb-mcp/mcp_kb_server.py"],
  "env":{"KB_API_URL":"http://127.0.0.1:8765"}}}}
```

工具：`kb_search` / `kb_get` / `kb_stats`。**没 root 就用上面第 4 节的 curl 方式，效果一样。**

## 6. 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| 502 | 请求走了 HTTP_PROXY | curl 加 `--noproxy '*'` |
| 连不上 | 不在同一网段 / 服务未起 | 访问 `/api/health`，找管理员 |
| 搜到 0 条 | 关键词太窄 | 换同义词或更短的关键词 |
| 慢 1~3 分钟 | BM25/索引重建中 | 重试或等一会，不是故障 |
| 401 | 已开启认证 | 找管理员要账号 |
