"""IM 通道层。

Python 侧（bridge.py）只负责把「收到消息」和「发出消息」翻译成本地 HTTP；
真正的平台协议在 channels/node/ 里的独立 Node 进程（第三阶段实现）。
"""
