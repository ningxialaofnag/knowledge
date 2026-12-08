"""gunicorn 入口：先预热模型再暴露 app。

直接用 app:app 也能跑，但模型要等第一个请求才加载（10s+）。
预加载后 gunicorn 一启动即可服务。
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import wiki_engine  # noqa: E402

wiki_engine.get_model()
wiki_engine.get_db()

from app import app  # noqa: E402,F401
