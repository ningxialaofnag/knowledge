"""kb_core 进程内资源的生命周期辅助（第 4 步）。

不使用 Flask/Quart 的请求上下文，也不启动后台进程；只负责在产品核心退出时
丢掉 BM25 内存索引、查询缓存与当前线程的查询编码器/LanceDB 连接引用。
"""

from __future__ import annotations

import gc


def release() -> None:
    """释放当前进程持有的 kb_core 内存资源；永不抛异常，便于关闭路径调用。"""
    try:
        from kb_core import retrieval

        try:
            retrieval.clear_cache()
        except Exception:  # noqa: BLE001
            pass
        lock = getattr(retrieval, "_INDEX_LOCK", None)
        state = getattr(retrieval, "_STATE", None)
        if lock is not None and isinstance(state, dict):
            with lock:
                state["bm25"] = None
                state["docs"] = []
                state["meta"] = []
                state["tokens"] = {}
                state["fingerprint"] = None
                state["built_at"] = 0.0
            if hasattr(retrieval, "_LAST_ERROR"):
                retrieval._LAST_ERROR = None
    except Exception:  # noqa: BLE001
        pass

    try:
        from kb_core import wiki_engine

        lock = getattr(wiki_engine, "_model_lock", None)
        if lock is not None:
            with lock:
                wiki_engine._model = None
        else:
            wiki_engine._model = None
        db = getattr(getattr(wiki_engine, "_local", None), "db", None)
        if db is not None:
            try:
                db.close()
            finally:
                wiki_engine._local.db = None
    except Exception:  # noqa: BLE001
        pass

    gc.collect()


__all__ = ["release"]
