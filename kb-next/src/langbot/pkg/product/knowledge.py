"""产品层知识服务：同进程初始化 kb_core，并在有界线程池里执行同步重活。

第 4 步边界：
- 只调用 ``kb_core`` 的普通 Python 函数，不启动 8766、不调用 /mcp、不发 HTTP 自调用；
- 检索/问答/统计/取原文统一经本服务进入有界线程池，避免阻塞 Quart 事件循环；
- 关闭时先停线程池，再释放 kb_core 的 BM25/查询缓存与查询编码器引用。
"""

from __future__ import annotations

import asyncio
import functools
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .settings import ProductSettings

LOG = logging.getLogger(__name__)

DEFAULT_WORKERS = 4
MAX_WORKERS = 16


class KnowledgeServiceError(RuntimeError):
    """知识服务未启动、已关闭或线程池不可用。"""


class KnowledgeService:
    """同步 ``kb_core`` 的异步产品适配器。

    所有方法都只做一次线程切换；真正的检索、问答、统计逻辑仍在 ``kb_core``。
    线程池上限默认 4（``KB_KNOWLEDGE_WORKERS`` 可调），避免重检索把模型调用
    与事件循环一起拖住。
    """

    def __init__(
        self,
        settings: ProductSettings | None = None,
        *,
        workers: int | None = None,
        warmup: bool | None = None,
    ) -> None:
        self.settings = settings
        raw_workers = workers
        if raw_workers is None:
            raw_workers = int(os.environ.get("KB_KNOWLEDGE_WORKERS", DEFAULT_WORKERS))
        self.workers = max(1, min(int(raw_workers), MAX_WORKERS))
        if warmup is None:
            warmup = os.environ.get("KB_WARMUP", "").lower() in ("1", "true", "yes", "on")
        self._warmup = bool(warmup)
        self._pool: ThreadPoolExecutor | None = None
        self._modules: dict[str, Any] = {}
        self._started = False
        self._closed = False
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ 生命周期
    @property
    def ready(self) -> bool:
        with self._lock:
            return self._started and not self._closed and self._pool is not None

    def start(self) -> "KnowledgeService":
        """导入 kb_core 并创建有界线程池；可重复调用。"""
        with self._lock:
            if self._closed:
                raise KnowledgeServiceError("知识服务已关闭，不能重启")
            if self._started:
                return self
            try:
                from kb_core import qa, resources, retrieval, stats
                from kb_core.knowledge import wiki_tools
            except Exception as e:  # noqa: BLE001
                raise KnowledgeServiceError(f"kb_core 初始化失败：{e}") from e
            self._modules = {
                "qa": qa,
                "resources": resources,
                "retrieval": retrieval,
                "stats": stats,
                "wiki_tools": wiki_tools,
            }
            self._pool = ThreadPoolExecutor(
                max_workers=self.workers,
                thread_name_prefix="kb-knowledge",
            )
            self._started = True
        if self._warmup:
            self._modules["retrieval"].warm_async()
        return self

    def close(self) -> None:
        """停线程池并释放 kb_core 进程内资源；可重复调用。"""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            pool, self._pool = self._pool, None
            modules = self._modules
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)
        release = modules.get("resources")
        if release is not None:
            try:
                release.release()
            except Exception as e:  # noqa: BLE001
                LOG.warning("释放 kb_core 资源失败: %s", e)

    async def aclose(self) -> None:
        """异步关闭：把等待在途查询的阻塞放到默认线程池。"""
        await asyncio.to_thread(self.close)

    def status(self) -> dict:
        with self._lock:
            ready = self._started and not self._closed and self._pool is not None
            workers = self.workers
        return {"ready": ready, "workers": workers}

    # ------------------------------------------------------------------ 线程执行
    def _get_pool(self) -> ThreadPoolExecutor:
        with self._lock:
            if not self._started:
                raise KnowledgeServiceError("知识服务尚未启动")
            if self._closed or self._pool is None:
                raise KnowledgeServiceError("知识服务已关闭")
            return self._pool

    async def _run(self, function, *args, **kwargs):
        pool = self._get_pool()
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(
                pool, functools.partial(function, *args, **kwargs)
            )
        except RuntimeError as e:
            if self._closed:
                raise KnowledgeServiceError("知识服务已关闭") from e
            raise

    def _require_modules(self) -> dict[str, Any]:
        with self._lock:
            if not self._started or self._closed:
                raise KnowledgeServiceError("知识服务尚未启动或已关闭")
            return dict(self._modules)

    # ------------------------------------------------------------------ 检索
    def _search_ex_sync(
        self,
        query: str,
        top_k: int,
        vec_weight: float,
        kw_weight: float,
        min_sim: float | None,
        min_bm25: float | None,
        use_cache: bool,
    ) -> dict:
        mods = self._require_modules()
        retrieval = mods["retrieval"]
        try:
            return retrieval.search_hybrid_ex(
                query,
                top_k=top_k,
                vec_weight=vec_weight,
                kw_weight=kw_weight,
                min_sim=min_sim,
                min_bm25=min_bm25,
                use_cache=use_cache,
            )
        except Exception as e:  # noqa: BLE001
            # 与旧 8765 主站一致：混合检索异常时回退向量检索并做相关性过滤，
            # 不把内部异常包装成“查到结果”。
            LOG.warning("混合检索失败，回退向量检索: %s", e)
            rows = mods["wiki_tools"].wiki_search(query, top_k)
            results = retrieval.filter_vector_results(rows, min_sim=min_sim, min_bm25=min_bm25)
            return {
                "results": results,
                "cached": False,
                "bm25_ready": False,
                "query": query,
                "reason": f"混合检索失败，已回退向量检索：{str(e)[:120]}",
                "mode": "vector",
            }

    async def search_ex(
        self,
        query: str,
        top_k: int = 8,
        *,
        vec_weight: float = 0.6,
        kw_weight: float = 0.4,
        min_sim: float | None = None,
        min_bm25: float | None = None,
        use_cache: bool = True,
    ) -> dict:
        """在线程池中跑混合检索，返回 kb_core 的元信息结构。"""
        return await self._run(
            self._search_ex_sync,
            query,
            top_k,
            vec_weight,
            kw_weight,
            min_sim,
            min_bm25,
            use_cache,
        )

    async def search(self, query: str, top_k: int = 8, **kwargs) -> list[dict]:
        """返回结果列表（与 kb_core.retrieval.search_hybrid 同形）。"""
        meta = await self.search_ex(query, top_k=top_k, **kwargs)
        return list(meta.get("results") or [])

    async def get(self, source: str, max_chars: int = 20000) -> str | None:
        mods = self._require_modules()
        return await self._run(
            mods["wiki_tools"].wiki_get, source, max_chars=max_chars
        )

    # ------------------------------------------------------------------ 问答 / 统计
    async def answer(
        self,
        query: str,
        k: int = 8,
        *,
        history: list[dict] | None = None,
        filters: dict | None = None,
        provided: list[dict] | None = None,
    ) -> dict:
        mods = self._require_modules()
        return await self._run(
            mods["qa"].answer,
            query,
            k=k,
            history=history,
            filters=filters,
            provided=provided,
        )

    def _search_stats_sync(self) -> dict:
        mods = self._require_modules()
        retrieval = mods["retrieval"]
        return {"index": retrieval.index_info(), "cache": retrieval.cache_stats()}

    async def search_stats(self) -> dict:
        return await self._run(self._search_stats_sync)

    def _stats_sync(self) -> dict:
        mods = self._require_modules()
        retrieval = mods["retrieval"]
        stats_mod = mods["stats"]
        out: dict[str, Any] = {
            "index": retrieval.index_info(),
            "cache": retrieval.cache_stats(),
        }
        try:
            out["vector"] = stats_mod.vector_stats()
        except Exception as e:  # noqa: BLE001
            LOG.warning("读取向量统计失败: %s", e)
            out["vector"] = {"error": str(e)[:200]}
        try:
            out["graph"] = stats_mod.graph_stats()
        except Exception as e:  # noqa: BLE001
            LOG.warning("读取图谱统计失败: %s", e)
            out["graph"] = {"error": str(e)[:200]}
        return out

    async def stats(self) -> dict:
        return await self._run(self._stats_sync)

    # ------------------------------------------------------------------ 用户壳概览
    def _inventory_sync(self, force: bool) -> dict:
        mods = self._require_modules()
        return mods["stats"].inventory(force=force)

    async def inventory(self, *, force: bool = False) -> dict:
        """扫描文档目录并归类入库状态（只读、无模型调用）。"""
        return await self._run(self._inventory_sync, force)

    def _kpages_sync(self) -> list[dict]:
        mods = self._require_modules()
        return mods["stats"].load_kpages()

    async def kpages(self) -> list[dict]:
        return await self._run(self._kpages_sync)

    def _overview_sync(self) -> dict:
        mods = self._require_modules()
        stats_mod = mods["stats"]
        inv = stats_mod.inventory()
        vector = stats_mod.vector_stats()
        graph = stats_mod.graph_stats()
        pages = stats_mod.load_kpages()
        return {
            'docs': int(inv.get('total') or 0),
            'workdocs': int(inv.get('total') or 0),
            'chunks': int(vector.get('chunks') or 0),
            'index_sources': int(vector.get('sources') or 0),
            'nodes': int(graph.get('nodes') or 0),
            'edges': int(graph.get('edges') or 0),
            'kpages': len(pages),
            'counts': inv.get('counts') or {},
            'graph': graph,
            'vector': vector,
        }

    async def overview(self) -> dict:
        """用户壳概览：文档/知识块/图谱/知识页/入库状态一次取齐。"""
        return await self._run(self._overview_sync)

    def _graph_sync(self) -> dict:
        from kb_core.knowledge import wiki_compiler

        return wiki_compiler.load_graph() or {'nodes': {}, 'edges': []}

    async def graph(self) -> dict:
        return await self._run(self._graph_sync)


def build_knowledge_service(
    settings: ProductSettings | None = None,
    **kwargs,
) -> KnowledgeService:
    """按产品设置创建并启动知识服务；BuildAppStage 与产品入口共用。"""
    if settings is None:
        from .settings import load_settings

        settings = load_settings()
    # 若 kb_core 尚未导入，这一步必须早于它：config 在首次 import 时按环境变量定路径。
    settings.apply_to_env()
    return KnowledgeService(settings, **kwargs).start()


__all__ = [
    "DEFAULT_WORKERS",
    "KnowledgeService",
    "KnowledgeServiceError",
    "build_knowledge_service",
]
