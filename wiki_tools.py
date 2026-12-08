# -*- coding: utf-8 -*-
"""把同目录的 tools.py 以独立模块名加载，避开与 tools/ 包的命名冲突。

背景（2026-12-06）：本目录既有 tools/ 包（doc_read、doc_render、registry 等），
又有 tools.py（memory-wiki 的 wiki_ingest / wiki_search / wiki_get）。
`import tools` 永远命中包，于是 tools.wiki_get 不存在，/api/get 直接 500
（AttributeError: module 'tools' has no attribute 'wiki_get'）。
这里用文件路径单独加载，包与脚本各归各位，互不影响。
"""
import importlib.util
import os
import sys

_ALIAS = 'kb_wiki_tools'
_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools.py')

if _ALIAS not in sys.modules:
    _spec = importlib.util.spec_from_file_location(_ALIAS, _PATH)
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules[_ALIAS] = _mod
    _spec.loader.exec_module(_mod)
else:
    _mod = sys.modules[_ALIAS]

wiki_ingest = _mod.wiki_ingest
wiki_search = _mod.wiki_search
wiki_get = _mod.wiki_get

__all__ = ['wiki_ingest', 'wiki_search', 'wiki_get']
