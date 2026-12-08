"""知识中枢办公智能体。

模块划分：
  events.py   流式事件契约（对外唯一输出格式）
  session.py  会话存储 + 热上下文窗口
  memory.py   摘要压缩（把老轮次变成摘要，腾出窗口）
  runtime.py  工具循环（LLM → 工具 → 回灌 → 直到出答案）
  workflows/  长文档、改稿等多步编排
"""
__version__ = '0.1.0'
