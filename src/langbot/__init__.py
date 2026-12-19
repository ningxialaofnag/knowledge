"""LangBot - upstream package retained under the 知识中枢 product fork."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version('knowledgehub')
except PackageNotFoundError:  # source-tree import before `uv sync`
    __version__ = '0.1.0-dev.1'
