# 知识库系统审计与修复任务书

## 你的角色
你是资深全栈工程师，负责对一个已部署的"RAG + LLM Wiki 知识管理系统"做全面审计并修复问题。

## 系统位置
- 根目录：`/vol2/@appdata/trim.openclaw/rag-stack/`
- 服务端口：8765
- Python 虚拟环境：`./venv/`
- 启动命令：`./venv/bin/python app.py`

## 系统架构
```
文档源(sources/workdocs/) → markitdown/OCR 转换 → LanceDB 向量库
                                    ↓
                          DeepSeek 编译 → 知识页(data/knowledge_pages/)
                                    ↓
                    知识图谱(data/graph.json) ← 实体/概念/决策抽取
                                    ↓
            Flask 服务(app.py) → 九个前端页面(templates/main.html)
```

## 核心组件
| 文件 | 职责 |
|---|---|
| `app.py` | Flask 主服务，提供网页和 API |
| `wiki_engine.py` | 向量库操作（LanceDB + bge-small-zh-v1.5） |
| `hybrid_search.py` | 混合检索（向量 + BM25） |
| `knot.py` | 知识页生成器（LLM 提炼要点+原文证据） |
| `kpage_quality.py` | 知识页质量校验（证据是否来自原文） |
| `knowledge_evolve.py` | 知识自我优化（合并重复概念、发现新关联） |
| `conv_realtime.py` | 对话实时同步 |
| `conversation_sync.py` | 对话全量导出 |
| `doc_pipeline.py` | 文档转换流水线 |
| `ocr_engine.py` | PaddleOCR 扫描件识别 |
| `upload_handler.py` | 文件上传处理 |
| `config_manager.py` | 配置管理 |
| `auto_worker.py` | 自动工作流调度 |
| `wiki_compiler.py` | 图谱构建 |
| `templates/main.html` | 前端九页面（单文件） |
| `data/graph.json` | 知识图谱数据 |
| `data/conversations/` | 对话按天归档 |
| `data/knowledge_pages/` | 知识页 JSON |
| `data/config/system.json` | 系统配置 |

## 审计任务清单

### 一、代码质量审计
1. 检查所有 Python 文件的语法错误、未定义变量、未处理的异常
2. 检查是否有硬编码路径（应改为配置项）
3. 检查资源泄漏（文件句柄、数据库连接是否关闭）
4. 检查并发安全问题（多个进程同时写 LanceDB 是否会锁冲突）
5. 检查异常处理是否吞掉了错误（`except: pass` 滥用）

### 二、功能完整性审计
逐项验证以下 API 能否正常工作（用 curl 测试）：
- `GET /` 主页面
- `GET /api/stats` 统计
- `GET /api/graph` 图谱数据
- `GET /api/docs` 文档列表
- `GET /api/conversations` 对话列表
- `GET /api/topics` 主题密度
- `GET /api/kpages` 知识页
- `GET /api/eval` 评估指标
- `GET /api/config` 配置读取
- `POST /api/config` 配置写入
- `GET /api/inbox` 收件箱
- `POST /api/upload` 文件上传
- `POST /api/run_task` 手动任务
- `GET /api/search?q=xxx` 检索

### 三、性能审计
1. 检索响应时间（目标 <500ms，首次<3s）
2. 页面加载时间（目标 <2s）
3. `/api/graph` 返回大 JSON（2900+节点）是否影响性能
4. BM25 索引是否每次请求都重建（应该缓存）
5. 是否应该加缓存层

### 四、数据一致性审计
1. 向量库里有但图谱没有的文档 → 需要补图谱
2. 图谱里有但向量库没有的节点 → 需要清理
3. 知识页的 `source_name` 能否在文档库中找到对应文件
4. 对话归档的完整性（是否有断档）
5. 配置文件的默认值是否合理

### 五、稳定性审计
1. 服务崩溃后能否自动重启（cron 守护是否有效）
2. 长时间运行是否内存泄漏
3. 日志是否会无限增长（需要轮转）
4. 端口冲突时如何处理（已知问题：8765 被旧进程占用）

### 六、安全审计
1. 是否有命令注入风险（文件路径拼接）
2. 上传文件是否校验类型和大小
3. 是否有路径穿越漏洞（`../`）
4. API 是否需要认证（当前无认证，局域网可访问）

## 修复要求

1. **发现的问题必须修复**，不只是报告
2. 修复后必须**验证有效**（用 curl 或 Python 测试）
3. 所有修改**必须备份**（`文件.bak.时间戳`）
4. **不许删除任何现有功能**，只做增强
5. 涉及重启服务的改动，最后统一重启一次

## 交付要求

完成后输出报告，包含：
1. 发现的问题清单（分类、严重程度）
2. 每个问题的修复方式
3. 验证结果（测试用例和输出）
4. 修改的文件列表
5. 遗留问题（无法修复的，说明原因）

## 约束
- 工作目录：`/vol2/@appdata/trim.openclaw/rag-stack/`
- 使用 `./venv/bin/python` 解释器
- 不要修改 `sources/workdocs/` 里的原始文档
- 不要动 `/vol2/@appdata/trim.openclaw/openclaw/` 下的 OpenClaw 配置文件
