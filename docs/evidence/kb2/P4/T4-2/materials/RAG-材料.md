# 检索增强生成（RAG）真实材料摘录

> 来源：Patrick Lewis 等，Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks，NeurIPS 2020，arXiv:2005.11401v4（2021-04-12 修订）。
> 原文链接：https://arxiv.org/abs/2005.11401v4 。以下为原文摘要、方法要点和表 1 的摘录，供 T4-1 真实材料测试使用。

## 摘要（原文）

Large pre-trained language models have been shown to store factual knowledge in their parameters, and achieve state-of-the-art results when fine-tuned on downstream NLP tasks. However, their ability to access and precisely manipulate knowledge is still limited, and hence on knowledge-intensive tasks, their performance lags behind task-specific architectures. Additionally, providing provenance for their decisions and updating their world knowledge remain open research problems. Pre-trained models with a differentiable access mechanism to explicit non-parametric memory can overcome this issue, but have so far been only investigated for extractive downstream tasks. We explore a general-purpose fine-tuning recipe for retrieval-augmented generation (RAG) -- models which combine pre-trained parametric and non-parametric memory for language generation. We introduce RAG models where the parametric memory is a pre-trained seq2seq model and the non-parametric memory is a dense vector index of Wikipedia, accessed with a pre-trained neural retriever. We compare two RAG formulations, one which conditions on the same retrieved passages across the whole generated sequence, the other can use different passages per token. We fine-tune and evaluate our models on a wide range of knowledge-intensive NLP tasks and set the state-of-the-art on three open domain QA tasks, outperforming parametric seq2seq models and task-specific retrieve-and-extract architectures. For language generation tasks, we find that RAG models generate more specific, diverse and factual language than a state-of-the-art parametric-only seq2seq baseline.

## 方法与实验设置

- 参数化记忆：预训练 BART-large（约 400M 参数）；非参数化记忆：2018 年 12 月维基百科快照切分的 2100 万段 100 词文档，使用 FAISS 建索引。
- 检索器：DPR 双编码器，查询编码器和文档编码器均基于 BERT-base，使用最大内积搜索。
- 两种形式：RAG-Sequence 对整段输出使用同一批检索文档；RAG-Token 在每个 token 上对不同文档分别边缘化。
- 端到端训练时固定文档编码器和索引，只微调查询编码器与 BART 生成器。
- 开放域问答数据集：Natural Questions (NQ)、TriviaQA (TQA)、WebQuestions (WQ)、CuratedTrec (CT)，指标为 Exact Match (EM)。

## 表 1：开放域问答测试集 EM（原文）

| 模型 | NQ | TQA 标准集 | TQA-Wiki | WQ | CT |
| --- | --- | --- | --- | --- | --- |
| T5-11B | 34.5 | — | 50.1 | 37.4 | — |
| T5-11B+SSM | 36.6 | — | 60.5 | 44.7 | — |
| REALM | 40.4 | — | — | 40.7 | 46.8 |
| DPR | 41.5 | 57.9 | — | 41.1 | 50.6 |
| RAG-Token | 44.1 | 55.2 | 66.1 | 45.5 | 50.0 |
| RAG-Sequence | 44.5 | 56.8 | 68.0 | 45.2 | 52.2 |

## 其他原文信息

- 论文指出，RAG 在三个开放域问答任务上达到当时最新水平，优于仅参数化 seq2seq 模型和任务专属的检索-抽取架构。
- 在语言生成任务上，RAG 生成内容比仅参数化的 seq2seq 基线更具体、更多样、更符合事实。
- 在 FEVER 事实核查任务上，RAG 的结果与使用强检索监督的流水线模型相差 4.3% 以内。
- 论文是 NeurIPS 2020 接收论文；代码在 HuggingFace Transformers 中开源。

## 使用约束

- 只能使用以上材料明确给出的事实、数字、作者、会议和链接；材料没有给出的数字、作者、实验结果或引用，不得编造。
- 可以引用上述 arXiv 论文；不得虚构其他文献。
