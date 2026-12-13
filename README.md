# 知识中枢 · Knowledge Hub

[![star](https://gitee.com/pcmsc/knowledge/badge/star.svg?theme=dark)](https://gitee.com/pcmsc/knowledge/stargazers)
[![fork](https://gitee.com/pcmsc/knowledge/badge/fork.svg?theme=dark)](https://gitee.com/pcmsc/knowledge/members)
![license](https://img.shields.io/badge/license-MIT-green.svg)
![platform](https://img.shields.io/badge/platform-macOS%20%7C%20fnOS%20%7C%20Linux-blue)

> **跑在自己机器上的私有知识库平台：RAG 找证据，LLM Wiki 沉淀结论，然后把结论写成 Word / PPT / Excel。**
>
> 装在自己的 Mac 或飞牛 NAS 上，资料留在本地。整条链路是：
> **资料入库 → 向量 + BM25 混合检索 → 知识图谱与 Wiki 沉淀 → 对话里读材料、成文、交付到指定目录（含共享盘）。**

它不是「聊天界面 + 上传几个文件」那种壳子，也不是网盘加个搜索框。整套系统由两个引擎咬合而成：

| 引擎 | 干什么 | 你得到什么 |
|---|---|---|
| **RAG（检索增强生成）** | 文档解析 → 按段落切块 → BGE 向量 + BM25 双路召回 → RRF 融合 → 相关性阈值 → LLM 重排 | 问一句话直接命中**原文段落**，每条带文件名和相似度，点开就是原件那一屏，不是模型转述 |
| **LLM Wiki（知识沉淀）** | 大模型把整篇文档编译成「知识页」：一句话摘要 + 3~6 条要点 + 标签分类 | 不用每次从零检索；每条要点都挂着**逐字原文证据**，对不上的那条直接丢掉 |
| **写作与交付** | 对话里读材料、按体裁成文、逐条标 `[n]` 引用 | 直接生成 Word / PPT / Excel / PDF，落到你指定目录，对话里给下载 |

两层不是各干各的：知识页的证据必须逐字来自同一份原文，检索命中的段落能跳到对应知识页，知识页的每条要点能回到原文——**RAG 保证"说得出出处"，LLM Wiki 保证"看得懂全貌"**。

数据不出机器：解析、切块、向量化、检索、图谱全部在本机 CPU 上完成（不需要 GPU）。
整条链路里唯一的外部请求，是把检索到的几段证据发给你**自己配的**模型端点
（DeepSeek / 通义 / Kimi / 智谱都行，指向本机 Ollama 就全离线）。

<p align="center">
  <img src="docs/screenshots/06-neural.jpg" alt="知识神经图：以「中枢」为中心的知识网络">
</p>

## 下载

安装包放在 [发行版页面](https://gitee.com/pcmsc/knowledge/releases)。**做好的直接给包，没做的直说。**

| 平台 | 版本 | 安装包 | 状态 |
|---|---|---|---|
| **飞牛 fnOS（NAS，x86_64）** | 0.0.52 | `kb-agent_0.0.52_all.fpk` | 🚧 打包中，出包后挂到 [发行版](https://gitee.com/pcmsc/knowledge/releases) · [先看安装说明](docs/安装-飞牛NAS.md) |
| **macOS 13+**（Apple Silicon / Intel） | 0.0.52 | `知识中枢-0.0.52-macOS.dmg`（约 30 MB） | ✅ **[下载 dmg](https://gitee.com/pcmsc/knowledge/releases/download/v0.0.52/%E7%9F%A5%E8%AF%86%E4%B8%AD%E6%9E%A2-0.0.52-macOS.dmg)** · [安装说明](docs/安装-macOS.md) |
| **Linux**（Debian / Ubuntu / openSUSE） | 0.0.52 | Docker 镜像 / 源码 | ✅ [部署手册](deploy/README.md) |
| **Windows 10 / 11** | — | — | 🚧 敬请期待（在做，还没出包） |

> 版本对不上不用慌：主页右下角显示当前版本，程序目录里也有 `VERSION` 文件。
> **升级只换程序，`data/` 里的知识库不动。**

我是方志宁，这东西本来是给自己用的——资料越攒越多，找不着、记不住、又不想一股脑传给别人家的云。
后来同事也要装，就做成了能双击安装的软件。现在开源，谁想用谁拿去用。

## 它解决什么问题

| 你的处境 | 常见做法为什么不行 | 这里怎么做 |
|---|---|---|
| 记得有份文件说过这事，想不起文件名，更想不起在哪个盘 | 文件夹分类靠记性；网盘只能搜文件名 | 按内容搜：中文问句直接搜到段落，点开看原文 |
| 同一份材料有 `最终版`、`最终版2`、`真的最终版` | 手动改名、手动删，越理越乱 | 内容指纹识别重复，入库时就去重 |
| 想让大模型帮你写，但它没读过你的资料 | 拖几个文件给它，只能看当前这几份，看完就忘，不知道就编 | 先检索你的库，把证据编号摆出来，再让它写；没证据就直说 |
| 材料散在 NAS、微信、邮箱、下载文件夹 | 各存各的，谁也搜不到谁 | 原文件目录可以指定多个，第一个可写、其余只读，它只读不改 |
| 公司/内部资料不敢上传到在线知识库 | 在线库都要先上传 | 解析、向量化、检索全在本机；只有"组织语言"这一步发给你自己配的模型 |
| 每次问 AI 都从零开始，上次问过的结论留不下 | 聊天记录翻不到，也没法复用 | 把文档编译成知识页存下来，下次直接看结论、顺着证据回原文 |

## 界面一览

下面这些截图是在一套演示库上截的（6 篇办公制度/流程文档，42 个图谱节点），不是效果图。

### 知识概览：一屏看清库里有什么

![知识概览](docs/screenshots/01-overview.jpg)

文档数、图谱节点、关联边、知识资产构成、主题密度、最近文档——入库进度实时同步，不用去翻日志。

### 语义检索：问一句话，给原文出处

![语义检索](docs/screenshots/02-search.jpg)

向量 + BM25 混合召回，按相关性排序。每条结果带**来源文件名**和相似度，点开就是原文那一屏，不是模型转述。

### 文档管理：拖进来就能用

![文档管理](docs/screenshots/03-docs.jpg)

按文件夹组织，显示入库状态；支持批量上传、查重、移动、下架。**只读你的原文件，不改名、不搬走。**

### Wiki 知识库：结论层

![Wiki 知识库](docs/screenshots/04-wiki.jpg)

私有文档库、素材与成稿、对话记录，外加行业标准 / 学术文献 / 法律法规 / 技术规范四个外部采集库。
每篇文档编译成知识页：摘要 + 3~6 条要点，每条挂逐字证据。

### 知识图谱：文档、概念、决策连起来

![知识图谱](docs/screenshots/05-graph.jpg)

六类节点（文档 / 实体 / 概念 / 决策 / 想法 / 对话），星云、层级、关系三种视图。点一个节点能看到它跟谁连着。

### 知识神经图：主题热度一眼看出

![知识神经图](docs/screenshots/06-neural.jpg)

以「中枢」为中心按关联度放射，右侧是主题热度榜——哪类知识最密集、哪些还是空白，看颜色和亮度就知道。

### 智能写作：对话里出文件

![智能写作](docs/screenshots/07-agent.jpg)

一个对话框搞定：问答、放素材、写制度/方案/汇报，直接生成 Word / PPT / Excel。不用记命令，说话就行。

### 系统设置：模型、目录、生成参数

![系统设置](docs/screenshots/08-settings.jpg)

第一次用只需要配两处，都在这一页：

1. **模型服务**——端点地址（任意 OpenAI 兼容接口）、API Key、模型名。
   填完必须点「**测试连接**」：它会真的发一次请求，通过才允许保存。
   这样不会出现"配好了到用的时候才发现 Key 错"。换模型只影响生成，不动你的文件。
2. **原文件目录**——可以加多个：第一个可写，其余只读，它只读不改、不改名、不搬走。
   保存后立刻开始后台入库，主页自动刷新进度。

其余是可调项：知识生成参数（temperature / 最大 tokens）、批处理大小与并发（一次编译多少篇知识页）、
外部采集源开关（行业标准 / 学术文献 / 法律法规 / 技术规范的自动采集）。

## 对个人到底有什么用

**1. 写制度、方案、汇报，不用再从零憋。**
你说"写一份 XX 项目验收方案，参考库里的规范和去年的方案"，它先去检索、把命中的段落编号列出来，再按体裁成文，每句话后面标 `[n]`。写完直接生成 `.docx` 落到你指定目录。你不满意可以指着 `[3]` 说"这条不对"，它能回到原文那一句。

**2. 找旧材料，靠一句话而不是文件名。**
"上次那个说数据贯通的文件"——它不要求你记得标题，中文问句直接命中正文段落，点开就是原文那一屏，不是它转述的。

**3. 一份文件"讲什么"，不用通读。**
知识页把一篇文档压成：一句话摘要 + 3~6 条要点，每条要点后面挂着原文证据。几十页的规范，先看这一页，觉得有用再回原文。

**4. 换电脑、换模型，资料不重建。**
原文不动、不改名；索引在 `data/` 里；模型端点填谁都行（DeepSeek、通义、Kimi、智谱，或者本机 Ollama）。换模型只影响"生成"，不影响你的文件。

**5. 内部资料不出机器。**
解析、切块、向量化、检索全部本机完成。整条链路里唯一的外部请求是：把你检索到的几段证据发给**你自己配的**模型服务。不想联网就把端点指向本机 Ollama，全离线也能跑。

## 技术路线：为什么是 RAG + LLM Wiki

只用 RAG，问题很明显：每次提问都从零检索一遍，答案是一堆片段拼起来的，**跨文档的结论拼不出来**；问"这份规范整体要求什么"，它只能给你几个不相邻的段落。

只做 Wiki，问题也很明显：靠人写，**覆盖不全、更新滞后**；而且细节问题（"第 3.2 条怎么规定的"）它答不了，还是得回原文。

所以这里是两层，各干各的活：

| 层 | 谁负责 | 产出 | 用在哪 |
|---|---|---|---|
| 原文层（RAG） | 分块 + 向量 + BM25 混合检索 | 带出处的证据片段 | 问答、写作的引用、点开看原文 |
| 结论层（LLM Wiki） | 大模型把整篇文档编译成知识页 | 摘要、要点、标签、分类，每条要点挂逐字证据 | Wiki 页浏览、知识图谱、问答的「相关页」 |

两层不是各跑各的，有三条硬连接：

1. **同一份原文**：知识页的证据必须逐字来自入库的原文，不是模型转述；
2. **同一套证据口径**：证据经归一化（去空白、标点、括号）后与原文比对，找不到就丢掉这条要点；要点全丢就判定编译失败，**宁可没有知识页，也不写一份看着通顺但没依据的**；
3. **双向可达**：检索命中的片段能跳到对应知识页；知识页的每条要点能回到原文。

一句话：**RAG 保证"说得出出处"，LLM Wiki 保证"看得懂全貌"。**

## 实现方法

### 1）入库：从一堆文件到可检索的索引

```
原文件（可多个目录，附加目录只读）
  → 格式识别：不信扩展名，按文件头纠正（.docx 其实是老 .doc、PDF 改名成 .docx 这类都见过）
  → 解析：PDF / DOCX / DOC / XLSX / PPTX / WPS / MD / TXT / CSV / HTML
           扫描件进 OCR 队列（macOS 用系统 Vision，Linux 用 PaddleOCR）
  → 清洗，按段落分块：600 字一块、80 字重叠；超长段落切在换行/句号处，表格行不切半
  → 向量化：BGE-small-zh-v1.5，ONNX Runtime，本机 CPU
  → 写 LanceDB（向量 + 元数据），同时重建 BM25（jieba 分词）索引
```

工程上几个必须的：跨进程文件锁（入库和检索同时跑不会写坏）、JSON 原子写、断点续跑（随时可停，恢复后接着来）、内容 hash 幂等（同一份文件重复扫不会重复入）。

### 2）检索：一条问句怎么变成带出处的证据

```
问句
  → 多轮对话先补全指代（"它/这个项目" → 具体对象），只输出检索句，不回答问题
  → 双路召回：向量 top 2k + BM25 top 2k
  → RRF 融合（k=60，向量权重 0.6 / 关键词 0.4）
  → 相关性阈值：向量相似度 < 0.20 且 BM25 < 8 的直接丢掉；全丢就返回空
  → LLM 重排：候选 14 条按相关性排序，留 8 条（重排失败就保持原序，不影响主流程）
  → 证据编号 [1]..[n]，每条带来源文件名和命中片段
  → 生成答案时逐条标引用；没有证据就说没查到，不编
```

这里有两个刻意的设计：**检索为空就返回空**（上层能区分"没查到"和"查到弱相关"，不会硬凑）；**重排是可关的**（配置里能关掉，慢机器上关掉快 1~2 秒）。

### 3）沉淀：文档怎么变成知识页

```
一篇文档
  → 取正文（上限 12000 字，控制 token）
  → LLM 编译成知识页 JSON：标题 / 一句话摘要 / 3–6 条要点 / 标签 / 分类
  → 每条要点必须带 evidence：原文逐字片段，30 字内
  → 归一化后与原文比对，对不上就丢弃这条；要点全丢 = 编译失败，不写页
  → 内容 hash 没变就不重编（LLM 调用贵）；变了才重编，可断点续跑
  → 落到 data/knowledge_pages/<id>.json，三处共用：Wiki 页、知识图谱、问答的相关页
```

### 4）写作与交付：从证据到文件

```
你的话 + 临时给的材料（优先级最高，和库里证据冲突时会明说"你的资料写 X，库里的写 Y"）
  → 检索证据
  → 按体裁成文（通知 / 方案 / 纪要 / 报告 / 汇报…），逐条标 [n]
  → 需要文件就生成 docx / xlsx / pptx / pdf，落到你指定的目录，对话里直接给下载
```

## 架构

```
          浏览器：知识概览 / Wiki / 知识图谱 / 智能写作 / 文档管理
                                │
          ┌─────────────────────┴──────────────────────┐
          │  Flask 主站 :8765        FastAPI :8766      │
          │  页面·检索·问答·图谱      /api/* 给外部程序   │
          └─────────────────────┬──────────────────────┘
                                │
          ┌─────────────────────┴──────────────────────┐
          │  检索层  向量(LanceDB) + BM25 → RRF → 重排   │
          │  沉淀层  LLM 编译知识页（逐字证据校验）        │
          │  生成层  任意 OpenAI 兼容模型（可指向本机）    │
          └─────────────────────┬──────────────────────┘
                                │
          ┌─────────────────────┴──────────────────────┐
          │  索引  data/lancedb · data/bm25_fast        │
          │        · data/knowledge_pages · 图谱 JSON    │
          │  原文  sources/（你的文件，不动、不改名）      │
          └─────────────────────┬──────────────────────┘
                                ▲
   后台入库流水线：采集 → 解析 → 分块 → 向量化 → 写库（可断点续跑）
```

| 组件 | 进程 / 端口 | 职责 |
|---|---|---|
| Web 主站 | `app.py`（Flask）`:8765` | 页面、检索、问答、文档管理、知识图谱、设置 |
| 检索 API | `api_server.py`（FastAPI）`:8766` | `/api/search`、`/api/get`、`/api/stats`，给外部程序用 |
| 入库流水线 | `bulk_ingest.py` | 扫描、解析、分块、向量化、写库 |
| 知识页编译 | `kpage_batch.py` / `knot.py` | 把文档编译成知识页，校验证据，断点续跑 |
| OCR 队列 | `ocr_engine.py` | 扫描件识别 |
| MCP 服务 | `mcp_kb_server.py`（stdio） | 让 AI 智能体能查库 |
| 桌面壳 | `mac/installer/AppShell.swift` | macOS 原生窗口 + 安装器 |

## 实测规模

我自己的 NAS 上（2026-12-05 统计）：**7,554 份文档 / 113,632 个分块 / 向量库 3.2 GB / 知识图谱 13,219 个节点**，单机 CPU 跑，没有 GPU。

日常使用里，检索一条问句在秒级返回；全量重建 BM25 索引约几分钟，所以放在夜里做，白天用旧索引（向量检索始终是最新的）。

## 支持的环境

| 平台 | 怎么装 | 状态 |
|---|---|---|
| **飞牛 fnOS（NAS）** | 应用中心 fpk 安装包（`deploy/build_fpk.sh` 产出）；或 Docker；或源码 + systemd | ✅ 我自己这台长期在跑，跑得最久、最稳的一路 |
| **macOS 13+**（Apple Silicon / Intel） | DMG 安装包，自带 Python 与运行环境；也可以从源码跑 | ✅ 双击能装，0.0.52 已出包 |
| **Linux**（Debian / Ubuntu 系） | Docker；或 `deploy/install.sh` + systemd | ✅ 可用，脚本按幂等写的，重复执行不会覆盖已有配置 |
| **openSUSE MicroOS** | Docker（同 Linux 一路，容器方式最省事） | ✅ 实测可跑；源码安装也可 |
| **Windows** | — | 🚧 敬请期待，还没有安装包 |

上面三路（NAS / macOS / Linux）都**同时提供安装包和源码**：NAS 用 fpk 或 Docker，Mac 用 DMG，Linux 用 Docker；不想用包的直接 `git clone` 从源码跑。

**跑得动的最低配置**（下面的数字是实测的，不是估的）：

| 项 | 需要多少 | 依据 |
|---|---|---|
| CPU | 双核起，**不需要 GPU** | 向量化、检索、OCR 全在 CPU 上；i3-N305 这种低功耗 U 也能跑 |
| 内存 | 8GB 起，4GB 会很紧 | 主服务常驻约 2.4GB（14.8 万块时），索引子进程峰值约 1.9GB |
| 磁盘 | 程序 + 运行环境约 1GB，模型约 1GB，索引按文档量长 | 我这边 11.3 万块 → 向量库 3.2GB |
| 并发 | **单实例**，不要开多 worker | LanceDB 文件锁 + 进程内 BM25，多 worker 会内存翻倍、索引不一致 |

> 全量重建 BM25 索引是重活（8 万块实测约 400 秒），所以我把它放在夜里做，白天用旧索引；向量检索始终是最新的。

## 怎么跑起来

两条路，按你的机器选。**普通用户只需要看对应的那一份，照着一步一步做**：

| 你的机器 | 下载什么 | 详细步骤 |
|---|---|---|
| **macOS**（13+，Apple Silicon / Intel） | `知识中枢-x.y.z-macOS.dmg`（约 30 MB） | [macOS 安装与配置](docs/安装-macOS.md) |
| **飞牛 NAS（fnOS 1.2.03+）** | `kb-agent_x.y.z_all.fpk` | [飞牛 NAS 安装与配置](docs/安装-飞牛NAS.md) |
| 其他 Linux / 想自己折腾 | Docker 或源码 | 见本节后面 |

两份说明都写全了：装之前查什么、每一步会看到什么、第一次怎么配模型和目录、装好怎么打开、
怎么升级卸载、出问题按症状怎么查。安装包都在 [发行版页面](https://gitee.com/pcmsc/knowledge/releases)。

### macOS 速览（完整版 → [docs/安装-macOS.md](docs/安装-macOS.md)）

1. 下载 `知识中枢-x.y.z-macOS.dmg`，双击挂载；
2. 打开「知识中枢 安装器」；首次可能被 Gatekeeper 拦，去「隐私与安全性 → 仍要打开」放行一次；
3. 按六项清单从上往下装（Python → 虚拟环境 → 依赖 → 模型 → 程序），前一项没装好后一项是灰的；
4. 全绿后点「配置」：模型服务（端点 + Key + 模型名，**测试连接通过才允许保存**）+ 原文件目录；
5. 保存即开始后台入库，主页自动打开。以后从「应用程序」里双击「知识中枢」即可。

<p align="center">
  <img src="docs/screenshots/09-mac-installer.jpg" alt="安装器首屏" width="46%">
  <img src="docs/screenshots/10-mac-config.jpg" alt="配置页" width="46%">
</p>

安装器长这样（左：六项安装清单，从上往下按序解锁；右：第一次配置，模型 + 目录）：

<p align="center">
  <img src="docs/screenshots/12-mac-steps.jpg" alt="六项清单按序解锁" width="46%">
  <img src="docs/screenshots/11-mac-app.jpg" alt="装完打开的首屏" width="46%">
</p>

装完打开是原生窗口（不是浏览器标签页）：左边导航、右边内容，关掉再打开还是同一个知识库。

### 飞牛 NAS 速览（完整版 → [docs/安装-飞牛NAS.md](docs/安装-飞牛NAS.md)）

1. 下载 `kb-agent_x.y.z_all.fpk`；
2. 飞牛桌面 → **应用中心 → 手动安装**，选这个包；
3. 等它建用户、解压程序、初始化数据目录，状态变「已启动」；
4. 打开：桌面图标 / 应用中心「打开」/ 浏览器 `http://<你的NAS地址>:8765/agent`；
5. 第一次配置同样两件事：系统设置里填模型服务、加原文件目录。手机连同一 Wi-Fi 也能用。

> NAS 上程序在 `target/`，数据在 `var/`，配置在 `etc/kb-agent.env`；**升级只换 target，知识库不动**。

### 开发者：Docker / 裸机 / 源码

```bash
# Docker（Linux / NAS）
cd deploy
cp .env.example .env          # 按需改端口、路径
docker compose up -d --build  # 首次构建 5–10 分钟，torch 的轮子比较大
curl -s http://127.0.0.1:18765/health

# 从源码（macOS / Linux）
git clone https://gitee.com/pcmsc/knowledge.git
cd knowledge
python3.12 -m venv venv
./venv/bin/pip install -r deploy/requirements-server.txt
# 把 BGE-small-zh 模型放到 models/ 下（目录要求见 deploy/README.md）
cp deploy/.env.example .env      # 端口、模型路径、LLM 端点都在这里改
./start.sh                       # 主站 8765 + API 8766
```

数据卷挂 `../data`（可写、要备份）、`../sources`（只读）、`../models`（只读）、`../logs`。
Docker、裸机、fpk 打包、升级回滚、诊断配额的细节见 [deploy/README.md](deploy/README.md)。

跑测试：

```bash
# 测试是独立脚本，直接用 python 跑，不需要 pytest
./venv/bin/python tests/test_docroots.py
./venv/bin/python tests/test_content_guard.py

# 或者一次跑完（自己挑关心的几组，全套会拉外部服务）
for t in tests/test_docroots.py tests/test_content_guard.py tests/test_runtime_files.py; do
  echo "--- $t"; ./venv/bin/python "$t" || break
done
```

每个脚本最后一行会是「全部通过」或 `FAIL: 0`。**要起服务、连网、占端口的用例不在这一层**，
所以别指望 `tests/` 全跑一遍就绿——按目录里的说明挑。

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
# 测试是独立脚本，直接用 python 跑，不需要 pytest
./venv/bin/python tests/test_docroots.py
./venv/bin/python tests/test_content_guard.py

# 或者一次跑完（自己挑关心的几组，全套会拉外部服务）
for t in tests/test_docroots.py tests/test_content_guard.py tests/test_runtime_files.py; do
  echo "--- $t"; ./venv/bin/python "$t" || break
done
```

每个脚本最后一行会是「全部通过」或 `FAIL: 0`。**要起服务、连网、占端口的用例不在这一层**，
所以别指望 `tests/` 全跑一遍就绿——按目录里的说明挑。

## 数据在哪，会不会被传走

- **文档**：`sources/`（或你自己指定的原文件目录）——你的文件不动、不改名、不搬走；
- **索引**：`data/`（向量库、知识页、图谱、缓存）；
- **模型**：`models/`，默认用 BGE-small-zh-v1.5 的 ONNX 版本在本地 CPU 上算向量；
- **大模型**：你在设置里填的那个端点，只有"写作/问答"这一步会把检索到的片段发过去；

没有账号、没有云同步、没有遥测。删掉这个目录就等于删干净。

> 唯一例外：你自己配的模型服务，请求自然要发到那个地址。想完全不联网，可以指向本机的
> Ollama 或其他本地推理服务（端点填 `http://127.0.0.1:11434/v1` 这类即可）。

## 技术栈

| 层 | 用什么 |
|---|---|
| 服务 | Flask + gunicorn，主站 8765 / API 8766，两个进程分开 |
| 向量检索 | LanceDB（本地磁盘，不用起数据库服务） |
| 关键词 | BM25（`rank-bm25` + jieba 分词），和向量结果做 RRF 融合 |
| 嵌入 | BGE-small-zh-v1.5，ONNX Runtime，本地 CPU |
| 重排 | 用大模型对候选证据排一次序（可关） |
| 知识页 | 大模型编译，逐字证据校验（`kpage_quality.py`） |
| 知识图谱 | 文档 / 知识页 / 概念三类节点，层级星链、星核总览、关系网三种视图 |
| 大模型 | 任意 OpenAI 兼容接口（DeepSeek / 通义 / Kimi / 智谱 / 本地 Ollama 都行） |
| 前端 | 单页 SPA（`templates/main.html`）+ 独立写作页（`templates/agent.html`），无构建步骤 |
| 图表 | 自绘 WebGL（`static/graph-gl.js`）+ force-graph（`static/force-graph.min.js`） |
| 桌面壳 | macOS 用 WKWebView 包成原生 App（`mac/installer/AppShell.swift`） |
| 文档 | python-docx / openpyxl / python-pptx / mammoth + LibreOffice 兜底 |

## 目录结构

```
app.py                主站：页面、检索、文档管理、知识图谱、设置（113 个路由）
api_server.py         API：/api/*（外部程序、MCP、写作流程都走它）
agent/                写作智能体（会话、技能、工作流、交付导出）
wiki_engine.py        向量库读写 + 分块 + 检索（历史命名，实际是 RAG 的存储层）
hybrid_search.py      向量 + BM25 的 RRF 融合检索
knot.py               文档 → 知识页（LLM 编译）
kpage_batch.py        知识页批量编译（并行、断点续跑）
kpage_quality.py      知识页证据校验
extlib/               外部采集库（标准/文献/法规），含条目 → 知识页的编译
insights.py           入库进度、资产统计、文档清单
bulk_ingest.py        批量入库（扫描、解析、切片、OCR 队列）
docroots.py           「原文件目录可以不止一个」的路径解析
mac/installer/        macOS 原生安装器 + WKWebView 壳（Swift）
deploy/               安装脚本、Docker、systemd、依赖清单
tests/                81 个测试文件
docs/                 使用手册、系统方案、架构说明、macOS 截图
static/ templates/    前端（无构建步骤，改完刷新即可）
```

数据与运行时（`data/ sources/ models/ logs/ dist/ venv/`）都在 `.gitignore` 里，不进仓库。

## 文档

**按你的机器，先看对应的一份安装说明**：

- [macOS 安装与配置](docs/安装-macOS.md)：下载 → 安装 → 第一次配置 → 打开 → 升级/卸载 → 排错，每步写清看到什么；
- [飞牛 NAS 安装与配置](docs/安装-飞牛NAS.md)：应用中心装 fpk → 启动 → 打开 → 配置 → 备份 → 升级/卸载。

其余：

- [部署手册](deploy/README.md)：Docker、裸机、fpk 打包、升级回滚、配额与诊断
- [macOS 版说明](mac/README.md)：安装包怎么打的、装在哪、怎么跑
- [常见问题](docs/faq.md)：装完搜不到、Office 进不来、模型连不上、内存涨——按症状查
- [系统方案](docs/知识中枢系统方案.md) / [技术架构说明](docs/知识中枢技术架构说明文档.md)：更细的设计

## 项目状态

**0.0.52（2026-12-13）** —— 早期版本，我自己在日用，同事也在用。

- ✅ macOS：能装、能配、能跑，DMG 在 [发行版](https://gitee.com/pcmsc/knowledge/releases)
- ✅ Linux / NAS：Docker 和裸机脚本都在用（我自己的 NAS 上一直在用）
- 🚧 Windows：在做，还没出安装包
- ⚠️ 接口和数据结构还会变，别把它当稳定协议

### 已知限制（先说清楚，省得你装完发现）

- **没有登录和权限**：默认只该在本机或内网跑。要放公网，请自己套反向代理加认证（见 [SECURITY.md](SECURITY.md)）；
- **知识页是模型编的**：evidence 只能保证"这句话确实在原文里"，不能保证"这是最该说的那句"；要点可能漏，别把知识页当权威，要定论回原文；
- **知识页不是每篇都有**：编译是后台队列，文档多的时候要跑一阵；没编的文档照样能被 RAG 检索到，只是没有知识页；
- 单机单实例，没做过集群和多人并发写入；
- 检索质量取决于本地嵌入模型，换模型要重建索引；
- `.pptx` 正文太短（不到 30 字）会被当成"解析失败"跳过——这是我知道的坑，还没改；
- 只解析文本型 PDF；扫描件走 OCR 队列（macOS 用系统 Vision，Linux 用 Paddle）。

## 参与

- 有问题、有想法：开 [Issue](https://gitee.com/pcmsc/knowledge/issues)，模板会把该问的都问出来；
- 想改代码：看 [CONTRIBUTING.md](CONTRIBUTING.md)，请先开 Issue 说一声要改什么，别闷头提大 PR；
- 涉及安全：**不要**发公开 Issue，见 [SECURITY.md](SECURITY.md)。

我不接受的事：往软件里塞上传/统计/后门，或者把"本地优先"改成"必须联网"。

## 许可

[MIT](LICENSE)。随仓库分发的第三方 JS 单独列在 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。

简单说：你可以商用、可以改、可以再发布，保留版权声明就行；出了问题我不负责。

## 免责声明

本项目按「现状」提供，不附带任何明示或默示的担保，包括但不限于适销性、特定用途适用性和不侵权的担保。

- **备份是你自己的事**：第一次用请在测试目录里试，别拿唯一的原件开刀；
- **知识页是模型编译的**：条目可能漏、可能没抓住重点，别把它当权威依据，要定论回原文核对；
- **没有登录鉴权**：默认只该在本机或内网跑，直接挂公网被扫是使用方式的问题，不是软件的漏洞——详见 [SECURITY.md](SECURITY.md)；
- 因为使用本项目造成的数据损坏、检索不准、模型答错、项目延期等直接或间接损失，我和贡献者不承担责任（法律另有强制规定的除外）。

## 致谢

- 感谢最早帮我试装的几位同事——你们卡住的地方，后来都变成了 [docs/faq.md](docs/faq.md) 里的一条条；
- 感谢这些开源项目，没有它们这事干不成：LanceDB、ONNX Runtime、BGE（BAAI）、rank-bm25、jieba、Flask、python-docx / openpyxl / python-pptx、force-graph、vis-network，完整清单与许可见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)；
- 知识图谱的画法参考过开源项目 **agent-display** 的思路，代码是重写的，这里记一笔，免得被当成原创。

关于 AI：代码和文档在撰写过程中用到了 AI 编程助手做辅助，**设计取舍、验证和最终判断由我负责**——README 里的功能描述和实测数字，都来自我自己这台机器上真跑出来的结果。

## 联系

方志宁 · 问题与建议请在 [Gitee 仓库](https://gitee.com/pcmsc/knowledge) 提 Issue。

---

如果这东西帮你省了点时间，点个 Star 就行，比请我喝咖啡实在。
