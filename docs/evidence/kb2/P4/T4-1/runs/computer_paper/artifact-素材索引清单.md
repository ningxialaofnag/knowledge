# 本次素材索引清单

- 启用/命中库：用户提供资料
- 被关闭的库：无

## 内部私有库（0 条）
（本次未取到素材）

## 行业标准库（0 条）
（本次未取到素材）

## 学术文献库（0 条）
（本次未取到素材）

## 用户提供资料（12 条）
1. 《本会话资料区》  
   - 来源：用户在本会话提供的资料#provided-1  
   - 摘要：下面是用户在本对话里亲手提供的资料（共 1 份）。这是**用户给的材料**，比知识库检索结果优先引用；提到时说「你提供的《X》」，不要当成公司文档。  【素材：RAG-材料.md】 Large pre-trained language models have been shown to store factual knowledge in their parameters, and achieve state-of-the-art re
2. 《论文完整出处信息：Lewis 等，NeurIPS 2020，arXiv:2005.11401v4，2021-04-12 修订》  
   - 来源：用户提供的《RAG-材料.md》#provided-2  
   - 摘要：来源：Patrick Lewis 等，Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks，NeurIPS 2020，arXiv:2005.11401v4（2021-04-12 修订）。（文件头「检索增强生成（RAG）真实材料摘录」出处行）
3. 《RAG 的核心主张：结合预训练参数化记忆与非参数化记忆进行语言生成，在三个开放域问答任务上达到当时最新水平》  
   - 来源：用户提供的《RAG-材料.md》#provided-3  
   - 摘要：models which combine pre-trained parametric and non-parametric memory for language generation（「摘要（原文）」段）
4. 《论文同时指出：仅参数化语言模型在知识密集型任务上表现落后于任务专属架构，其来源可追溯性与世界知识更新仍是开放问题》  
   - 来源：用户提供的《RAG-材料.md》#provided-4  
   - 摘要：on knowledge-intensive tasks, their performance lags behind task-specific architectures. Additionally, providing provenance for their decisions and updating their world knowledge remain open research problems.（「摘要（原文）」段）
5. 《摘要中用一句话说明两种 RAG 形式的区别：一种对整段生成序列使用同一批检索到的段落，另一种每个 token 可使用不同段落》  
   - 来源：用户提供的《RAG-材料.md》#provided-5  
   - 摘要：We compare two RAG formulations, one which conditions on the same retrieved passages across the whole generated sequence, the other can use different passages per token.（「摘要（原文）」段）
6. 《RAG-Sequence 与 RAG-Token 的中文定义表述》  
   - 来源：用户提供的《RAG-材料.md》#provided-6  
   - 摘要：两种形式：RAG-Sequence 对整段输出使用同一批检索文档；RAG-Token 在每个 token 上对不同文档分别边缘化。（「方法与实验设置」第 3 条）
7. 《参数化记忆与非参数化记忆的构成：BART-large 约 400M 参数；2018 年 12 月维基百科快照切分为 2100 万段 100 词文档，并使用 FA》  
   - 来源：用户提供的《RAG-材料.md》#provided-7  
   - 摘要：参数化记忆：预训练 BART-large（约 400M 参数）；非参数化记忆：2018 年 12 月维基百科快照切分的 2100 万段 100 词文档，使用 FAISS 建索引。（「方法与实验设置」第 1 条）
8. 《检索器为 DPR 双编码器，查询编码器与文档编码器均基于 BERT-base，并通过最大内积搜索进行检索》  
   - 来源：用户提供的《RAG-材料.md》#provided-8  
   - 摘要：检索器：DPR 双编码器，查询编码器和文档编码器均基于 BERT-base，使用最大内积搜索。（「方法与实验设置」第 2 条）
9. 《端到端训练时固定文档编码器与索引，只微调查询编码器与 BART 生成器》  
   - 来源：用户提供的《RAG-材料.md》#provided-9  
   - 摘要：端到端训练时固定文档编码器和索引，只微调查询编码器与 BART 生成器。（「方法与实验设置」第 4 条）
10. 《评测数据集与指标：NQ、TriviaQA（TQA）、WebQuestions（WQ）、CuratedTrec（CT），指标为 Exact Match》  
   - 来源：用户提供的《RAG-材料.md》#provided-10  
   - 摘要：开放域问答数据集：Natural Questions (NQ)、TriviaQA (TQA)、WebQuestions (WQ)、CuratedTrec (CT)，指标为 Exact Match (EM)。（「方法与实验设置」第 5 条）
11. 《表 1 中的 EM 数值（T5-11B、T5-11B+SSM、REALM、DPR 四个基线模型，部分单元格为空白「—」）》  
   - 来源：用户提供的《RAG-材料.md》#provided-11  
   - 摘要：| T5-11B | 34.5 | — | 50.1 | 37.4 | — |；| T5-11B+SSM | 36.6 | — | 60.5 | 44.7 | — |；| REALM | 40.4 | — | — | 40.7 | 46.8 |；| DPR | 41.5 | 57.9 | — | 41.1 | 50.6 |（「表 1：开放域问答测试集 EM（原文）」）
12. 《表 1 中的 RAG-Token 与 RAG-Sequence 的 EM 数值》  
   - 来源：用户提供的《RAG-材料.md》#provided-12  
   - 摘要：| RAG-Token | 44.1 | 55.2 | 66.1 | 45.5 | 50.0 |；| RAG-Sequence | 44.5 | 56.8 | 68.0 | 45.2 | 52.2 |（「表 1：开放域问答测试集 EM（原文）」）

