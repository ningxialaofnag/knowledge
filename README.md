# 知识中枢 · Knowledge Hub

[![star](https://gitee.com/pcmsc/knowledge/badge/star.svg?theme=dark)](https://gitee.com/pcmsc/knowledge/stargazers)
[![fork](https://gitee.com/pcmsc/knowledge/badge/fork.svg?theme=dark)](https://gitee.com/pcmsc/knowledge/members)
![license](https://img.shields.io/badge/license-MIT-green.svg)

> 跑在自己机器上的知识库：把散在各处的文档收进来，能搜、能沉淀成知识页，再在对话里读它们，
> 直接写出 Word / PPT / Excel 落到你要的目录里。
>
> 我是方志宁，这东西本来是给自己用的——资料越攒越多，找不着、记不住、又不想一股脑传给别人家的云。
> 后来同事也要装，就做成了能双击安装的软件。现在开源，谁想用谁拿去用。

## 我为什么做这个

我平时要写制度、方案、汇报，材料散在 NAS、微信、邮箱、各种下载文件夹里。试过的办法都有毛病：

- 靠文件夹分类：分得再细也会忘，而且同一份文件会被我复制成 `最终版`、`最终版2`、`真的最终版`；
- 靠网盘搜：只能搜文件名，搜不到内容；
- 靠在线知识库：文档要上传到别人的服务器，公司资料不行；
- 靠大模型直接问：它没读过我的材料，答得再流畅也是编的。

所以我做了个自己能控制的：**资料留在本地，模型随便换，检索和写作在同一个地方。**

## 能干什么

| 入口 | 干什么 |
|---|---|
| 智能写作 `/agent` | 说一件事它就干：查知识库、读文档、写制度/方案/汇报、改稿、出 PPT，文件直接出现在对话里，可以下载 |
| 知识概览 `/` | 入库进度、知识资产构成、最近文档和对话、服务体检 |
| 语义检索 | 向量 + 关键词混合检索，中文问句也能搜到原文，点开看原文预览 |
| 文档管理 | 按目录/分类浏览、看某篇文档进了多少块、重新处理、下架 |
| Wiki 知识库 | 把同一主题的片段沉淀成知识页，而不是每次重新检索 |
| 知识图谱 `/nebula/nexus` | 层级星链 / 星核总览 / 关系网三种视图，看材料和概念怎么连起来的 |
| 系统设置 | 模型服务（任意 OpenAI 兼容端点）、外部采集库、移动端配对、技能库、关于与版权 |

<p align="center">
  <img src="docs/mac/首屏-办公助手.png" width="880" alt="首屏">
  <br><em>首屏：左边是对话和写作，右边是知识概览</em>
</p>

<p align="center">
  <img src="docs/mac/知识神经图.png" width="880" alt="知识图谱">
  <br><em>知识图谱：同一份菜单里切换「层级星链 / 星核总览 / 关系网」</em>
</p>

## 怎么跑起来

### 一、macOS（给不写代码的人）

1. 到 [发行版](https://gitee.com/pcmsc/knowledge/releases) 下载 `知识中枢-x.y.z-macOS.dmg`，双击挂载；
2. 打开「知识中枢 安装器」，按提示走完六步（Python、运行环境、依赖、模型、自检）；
3. 配模型服务：端点 + API Key + 模型名，点「测试连接」，通了才允许保存；
4. 选原文件目录（可以加多个，第一个是主目录，其余只读），点「保存」；
5. 它会自己关掉，打开「知识中枢」——文档在后台开始入库，不用等，界面已经能用了。

> 安装包自带 Python 和运行环境，不需要你会命令行。首次要下载 Python 运行时和模型（合计百来兆，看网速），慢是正常的。

<p align="center">
  <img src="docs/mac/配置-测试通过并选好目录.png" width="720" alt="配置页">
</p>

### 二、Linux / NAS（Docker）

```bash
cd deploy
cp .env.example .env          # 按需改端口、路径
docker compose up -d --build  # 首次构建 5–10 分钟，torch 的轮子比较大
curl -s http://127.0.0.1:18765/health
```

数据卷挂 `../data`（可写、要备份）、`../sources`（只读）、`../models`（只读）、`../logs`。
详细步骤和坑见 [deploy/README.md](deploy/README.md)。

### 三、从源码跑（macOS / Linux）

```bash
git clone https://gitee.com/pcmsc/knowledge.git
cd knowledge
python3.12 -m venv venv
./venv/bin/pip install -r deploy/requirements-server.txt

# 把 BGE-small-zh 模型放到 models/ 下（目录要求见 deploy/README.md）
cp deploy/.env.example .env      # 端口、模型路径、LLM 端点都在这里改

./start.sh                       # 主站 8765 + API 8766
```

跑测试：

```bash
./venv/bin/python -m pytest tests -q
```

## 数据在哪，会不会被传走

- **文档**：`sources/`（或你自己指定的原文件目录）——你的文件不动、不改名、不搬走；
- **索引**：`data/`（向量库、图、知识页、缓存）；
- **模型**：`models/`，默认用 BGE-small-zh 的 ONNX 版本在本地 CPU 上算向量；
- **大模型**：你在设置里填的那个端点，只有“写作/问答”这一步会把检索到的片段发过去；

没有账号、没有云同步、没有遥测。删掉这个目录就等于删干净。

> 唯一例外：你自己配的模型服务，请求自然要发到那个地址。想完全不联网，可以指向本机的
> Ollama 或其他本地推理服务（端点填 `http://127.0.0.1:11434/v1` 这类即可）。

## 技术底座

| 层 | 用什么 |
|---|---|
| 服务 | Flask + gunicorn，主站 8765 / API 8766，两个进程分开 |
| 向量检索 | LanceDB（本地磁盘，不用起数据库服务） |
| 关键词 | BM25（`rank-bm25`），和向量结果混合排序 |
| 嵌入 | BGE-small-zh-v1.5，ONNX Runtime，本地 CPU |
| 大模型 | 任意 OpenAI 兼容接口（DeepSeek / 通义 / Kimi / 智谱 / 本地 Ollama 都行） |
| 前端 | 单页 SPA（`templates/main.html`）+ 独立写作页（`templates/agent.html`），无构建步骤 |
| 图表 | 自绘 WebGL（`static/graph-gl.js`）+ vis-network / sigma / force-graph |
| 桌面壳 | macOS 用 WKWebView 包成原生 App（`mac/installer/AppShell.swift`） |
| 文档 | python-docx / openpyxl / python-pptx / mammoth + LibreOffice 兜底 |

## 目录结构

```
app.py                主站：页面、检索、文档管理、知识图谱、设置
api_server.py         API：/api/*（外部程序、MCP、写作流程都走它）
agent/                写作智能体（会话、技能、工作流）
wiki/  wiki_engine.py Wiki 知识页生成
docroots.py           「原文件目录可以不止一个」的路径解析（单目录时与老目录布局完全一致）
bulk_ingest.py        批量入库（扫描、解析、切片、OCR 队列）
hybrid_search.py      向量 + BM25 混合检索
insights.py           入库进度、资产统计、文档清单
mac/installer/        macOS 原生安装器 + WKWebView 壳（Swift）
deploy/               安装脚本、Docker、systemd、依赖清单
tests/                74 个测试文件
docs/                 使用手册、系统方案、架构说明、macOS 截图
static/ templates/    前端（无构建步骤，改完刷新即可）
```

数据与运行时（`data/ sources/ models/ logs/ dist/ venv/`）都在 `.gitignore` 里，不进仓库。

## 项目状态

**0.0.52（2026-12-13）** —— 早期版本，我自己在日用，同事也在用。

- ✅ macOS：能装、能配、能跑，DMG 在 [发行版](https://gitee.com/pcmsc/knowledge/releases)
- ✅ Linux / NAS：Docker 和裸机脚本都在用（我自己的 NAS 上一直在用）
- 🚧 Windows：在做，还没出安装包
- ⚠️ 接口和数据结构还会变，别把它当稳定协议

### 已知限制（先说清楚，省得你装完发现）

- **没有登录和权限**：默认只该在本机或内网跑。要放公网，请自己套反向代理加认证（见 [SECURITY.md](SECURITY.md)）；
- 单机单实例，没做过集群和多人并发写入；
- 检索质量取决于本地嵌入模型，换模型要重建索引；
- `.pptx` 正文太短（不到 30 字）会被当成“解析失败”跳过——这是我知道的坑，还没改；
- 只解析文本型 PDF；扫描件走 OCR 队列（macOS 用系统 Vision，Linux 用 Paddle）。

## 参与

- 有问题、有想法：开 [Issue](https://gitee.com/pcmsc/knowledge/issues)，模板会把该问的都问出来；
- 想改代码：看 [CONTRIBUTING.md](CONTRIBUTING.md)，请先开 Issue 说一声要改什么，别闷头提大 PR；
- 涉及安全：**不要**发公开 Issue，见 [SECURITY.md](SECURITY.md)。

我不接受的事：往软件里塞上传/统计/后门，或者把“本地优先”改成“必须联网”。

## 许可

[MIT](LICENSE)。随仓库分发的第三方 JS 单独列在 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。

简单说：你可以商用、可以改、可以再发布，保留版权声明就行；出了问题我不负责。

## 联系

方志宁 · 微信 `fangzn600795`（加的时候说一句“知识中枢”，不然我可能当广告忽略）。

---

如果这东西帮你省了点时间，点个 Star 就行，比请我喝咖啡实在。
