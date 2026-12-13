# 第三方组件与许可声明

这个仓库里有两类第三方东西：**随仓库分发的文件**（放在 `static/` 里，克隆下来就在）
和**运行时依赖**（靠 `pip` 装，不随仓库分发）。两类都列出，省得有人问。

如果发现哪一项写得不对，或者漏了，请开 Issue 指出——我改。

---

## 一、随仓库分发的第三方代码（`static/`）

| 文件 | 组件 | 版本 | 许可 | 上游 |
|---|---|---|---|---|
| `static/force-graph.min.js` | force-graph | 1.52.1（文件头自带版本号） | MIT | <https://github.com/vasturiano/force-graph> |
| `static/vis-network.min.js` | vis-network | 9.1.9（文件头 `@version`） | Apache-2.0 / MIT 双许可（文件头声明 Apache 2.0） | <https://github.com/visjs/vis-network> |
| `static/sigma.min.js` | sigma.js | 未标注版本 | MIT | <https://github.com/jacomyal/sigma.js> |
| `static/graphology.min.js` | graphology | 未标注版本 | MIT | <https://github.com/graphology/graphology> |
| `static/cosmos.js` | cosmos.gl（含 d3 的部分模块） | 未标注版本 | MIT（cosmos.gl）/ ISC（d3） | <https://github.com/cosmosgl/graph> · <https://github.com/d3/d3> |

说明：

- 上面四个“未标注版本”的文件是从上游产物直接拷进 `static/` 的，压缩版把版本号去掉了，
  我没法只凭文件内容确定确切版本，所以不编。**这几个文件目前在主界面里没有被引用**，
  是早期做图谱时留下的；下次清理会一起处理（见 [CHANGELOG](CHANGELOG.md) 的 Unreleased）。
- `static/graph-gl.js` 是**本项目自己写的**（知识图谱的 WebGL2 画法）。其中的“神经星环”思路
  借自一个开源可视化项目 **agent-display** 的思路（当初没记下仓库地址，所以这里不给链接，也不冒充是自己想的），
  画法是重写的，没有拷贝它的代码；
  这里记一笔，免得被当成原创。
- `static/graphology-core.js` 是一个从 CDN 抓取失败留下的 48 字节占位文件（内容是一行
  `Not found: ...`），已删除，不在本清单里。

## 二、运行时 Python 依赖（不随仓库分发）

依赖清单在 [`deploy/requirements-server.txt`](deploy/requirements-server.txt)（Linux/NAS）
和 [`deploy/requirements-mac.txt`](deploy/requirements-mac.txt)（macOS 安装包）。
它们各自带着自己的许可，以各上游仓库 / PyPI 页面为准，这里只列用途，避免我记错版本条款：

| 依赖 | 用途 |
|---|---|
| Flask、gunicorn、flask-cors | Web 服务 |
| lancedb、pyarrow、numpy、pandas | 本地向量库与数据处理 |
| onnxruntime | 本地跑 BGE 嵌入模型 |
| sentence-transformers、transformers、tokenizers、torch | 可选的句向量/重排 |
| rank-bm25、jieba | 中文关键词检索与分词 |
| requests | 调模型接口 |
| python-docx、openpyxl、python-pptx、mammoth | 解析/导出 Word、Excel、PPT |
| paddleocr / paddlepaddle（可选） | Linux 上的扫描件 OCR |

Python 依赖是通过 `pip install` 装的，**不包含在本仓库里**，所以本仓库的 MIT 许可不覆盖它们；
但它们也不影响你把本项目的代码拿去用。

## 三、模型

- 默认嵌入模型：**BGE-small-zh-v1.5**（BAAI），ONNX 版本，本地 CPU 推理。
  许可与使用条件以模型仓库的声明为准（<https://huggingface.co/BAAI/bge-small-zh-v1.5>）。
  模型文件本身**不在本仓库**，需要自己下载放到 `models/`。
- 大模型不打包、不内置：由使用者在设置里填自己的端点与 Key。

## 四、如果你要加新依赖

两条要求：

1. 依赖的许可必须允许分发（MIT / Apache-2.0 / BSD / ISC 都行；GPL 类请先开 Issue 讨论，
   因为会传染整个项目）；
2. 加到 `requirements-*.txt` 的同时，在这一页补一行：组件、版本、许可、上游地址。

## 五、本项目的许可

见 [LICENSE](LICENSE)（MIT）。第三方组件的许可优先于本项目许可适用于它们自己的代码。
