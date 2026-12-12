# 知识中枢 · LLM Wiki Platform

> **作者：方志宁　© 2026 方志宁 · 知识中枢　保留所有权利　微信 fangzn600795**
> 个人自建的企业知识库 + 写作智能体，运行在私有 NAS 上：资料入库 → 向量/BM25 混合检索 →
> 知识图谱与 Wiki 沉淀 → 对话里读材料、写成 Word / PPT / Excel 并交付到共享目录。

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
