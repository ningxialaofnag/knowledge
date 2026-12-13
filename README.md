# 知识中枢 · LLM Wiki Platform

> **Self-hosted personal knowledge hub** — RAG retrieval, LLM-curated wiki, knowledge graph, writing agent.

知识中枢（LLM Wiki Platform）是部署于私有 NAS 的个人知识管理与写作系统。系统面向个人知识管理：
将分散在 NAS 目录、电脑文件夹、网页采集与历史对话中的资料统一纳管，先构建检索层（RAG），
再经大模型持续整理、更新为可读、可引用、相互关联的 Wiki 知识页，最后由写作智能体基于库内
既有材料完成起草、改写与成文，避免模型脱离材料凭空生成。

系统解决个人知识管理的三个核心问题：**检索**（以自然语言定位到原文段落）、
**关联**（同主题的文档、知识页与对话相互可达）、**复用**（不必从零撰写，基于既有材料改写与成文）。

技术上，系统并非将文档直接送入大模型，而是分层处理：

| 环节 | 做了什么 |
|---|---|
| 入库 | 按格式解析（PDF / Word / Excel / PPT / Markdown，扫描件走 OCR），切成语义块建索引；按内容哈希去重，重复件与旧版可追溯 |
| 检索 | 向量召回 + BM25 关键词召回混合排序，兼顾语义相近与字面命中 |
| 沉淀 | 知识页之间按相似度自动关联，形成可浏览的知识图谱；Wiki 页可读、可引用 |
| 写作 | 先定任务与骨架，再从库里取证、逐段成文并保留出处；产出 Word / PPT / Excel |
| 接入 | NAS 目录增量同步、电脑文件夹上传、网页采集、历史对话归档，多条路进同一个库 |
| 私有 | 数据留在本机 NAS；除调用所选模型服务的 API 外，不外传 |

技术底座：Flask · LanceDB 向量库 · BM25 混合排序 · BGE-small-zh 本地嵌入（ONNX/CPU）·
多服务商 LLM API · 知识图谱 · 写作流水线 · 多源增量接入。

> **作者：方志宁　© 2026 方志宁 · 知识中枢　保留所有权利　微信 fangzn600795**

## 一眼能干什么

| 入口 | 做什么 |
|---|---|
| 智能写作（`/agent`） | 说一件事就干：读文档、查知识库、写制度/方案/汇报、改稿、出 PPT，文件直接出现在对话里 |
| 知识概览（`/`） | 入库进度、知识资产构成、最近文档/对话、服务体检 |
| 语义检索 · 文档管理 · Wiki 知识库 | 混合检索、原文预览、按分类沉淀知识页 |
| 知识图谱（`/nebula/nexus`） | 层级星链 / 星核总览 / 关系网 三种视图，同一份菜单不跳出 |
| 系统设置 | 模型服务、外部采集库、移动端配对、对话记录同步、技能库、**关于与版权** |

## 版权与归属

- 页脚、设置页「关于与版权」、`/api/about`、`/api/health`、导出的 Word/PPT 文档属性，
  全部取自同一处：`config.py` 里的 `OWNER / ORG / PRODUCT / VERSION / COPYRIGHT`。
- 换交付人只改环境变量：`KB_OWNER`（署名）、`KB_ORG`（单位）、`KB_VERSION`（版本）。
- 许可证见 [LICENSE](LICENSE)：保留所有权利，未经作者书面许可不得复制、转售或以作者名义对外发布。

## 技术底座

Flask + LanceDB 向量检索 + BM25 混合排序；BGE-small-zh（ONNX/CPU）本地嵌入；DeepSeek 走 API；
页面是单页 SPA（`templates/main.html`）+ 独立的对话页（`templates/agent.html`）；数据在 `data/`、
资料在 `sources/`（都不进 git）。

## 运维

```bash
bash restart_app.sh <原因>     # 重启（先 pycheck，不过就不重启）
bash deploy/accept.sh          # 30 秒验收自检
./venv/bin/python doctor.py    # 全量体检
./kb.sh stability              # 稳定性台账
```

开发/接手前先读 [AGENTS.md](AGENTS.md) 与 [docs/HANDOFF.md](docs/HANDOFF.md)。
