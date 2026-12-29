"""轻量知识统计：替换旧 insights 的弱依赖。

只读文档目录、向量库来源、知识页目录和图谱文件；不扫描正文、不触发入库、
不依赖 Flask 或旧 insights 的评估器。
"""
from __future__ import annotations

import glob
import os
import time

from kb_core import config
from kb_core import rag_utils as ru

CANDIDATE_EXTS = (".docx", ".doc", ".pdf", ".pptx", ".ppt", ".xlsx", ".xls",
                  ".wps", ".md", ".markdown", ".txt", ".csv", ".html", ".htm")
TEXT_EXTS = (".md", ".markdown", ".txt", ".csv", ".html", ".htm")
LIBRARY_OWNED_PREFIXES = ("对话/", "素材与成稿/")


def is_document_path(rel: str) -> bool:
    r = str(rel or "").replace("\\", "/")
    fn = os.path.basename(r).lower()
    if not fn.endswith(CANDIDATE_EXTS) or not fn:
        return False
    if fn.endswith(TEXT_EXTS) and r.startswith(LIBRARY_OWNED_PREFIXES):
        return False
    return True


def load_kpages(force: bool = False) -> list[dict]:
    pages = []
    for f in sorted(glob.glob(os.path.join(config.KB_KPAGE_DIR, "*.json"))):
        d = ru.read_json(f, None)
        if isinstance(d, dict):
            d.setdefault("quality", {})
            pages.append(d)
    pages.sort(key=lambda p: str(p.get("created", "")), reverse=True)
    return pages


def _scan_docs() -> list[dict]:
    try:
        from kb_core.knowledge import docroots
        rows = list(docroots.walk())
    except Exception:  # noqa: BLE001
        rows = []
        root = config.KB_WORKDOCS_DIR
        if os.path.isdir(root):
            for dirpath, _, files in os.walk(root):
                for name in files:
                    p = os.path.join(dirpath, name)
                    rows.append((p, os.path.relpath(p, root).replace(os.sep, "/")))
    out = []
    for path, rel in rows:
        if not is_document_path(rel):
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        if st.st_size == 0:
            continue
        out.append({
            "path": rel,
            "name": os.path.basename(path),
            "ext": os.path.splitext(path)[1].lower().lstrip("."),
            "size": st.st_size,
            "mtime": st.st_mtime,
        })
    return out


def _ingested_sources() -> set[str]:
    try:
        from kb_core import wiki_engine
        return set(str(s) for s in wiki_engine.all_sources())
    except Exception:  # noqa: BLE001
        return set()


def _rel_path(value: object) -> str:
    """night_state 记录的是绝对路径，统一成文档库相对路径后再比对。"""
    raw = str(value or "")
    if not raw:
        return ""
    try:
        from kb_core.knowledge import docroots

        rel = docroots.rel_of(raw)
        if rel is not None:
            return rel
    except Exception:  # noqa: BLE001
        pass
    try:
        rel = os.path.relpath(raw, config.KB_WORKDOCS_DIR).replace(os.sep, "/")
    except ValueError:
        return raw
    return "" if rel.startswith("..") else rel


def inventory(force: bool = False) -> dict:
    """返回旧版 meta_answer 所需的最小统计口径。"""
    docs = _scan_docs()
    ingested = _ingested_sources()
    night = ru.read_json(os.path.join(config.KB_DATA_ROOT, "night_state.json"), {}) or {}
    compiled = {
        _rel_path(p) for p in (night.get("compiled") or []) if isinstance(p, str)
    }
    failed = {
        _rel_path(p) for p in (night.get("failed") or []) if isinstance(p, str)
    }
    counts = {"completed": 0, "processing": 0, "pending": 0, "failed": 0}
    for d in docs:
        rel = d["path"]
        if rel in ingested:
            status = "completed"
        elif rel in compiled:
            status = "processing"
        elif rel in failed:
            status = "failed"
        else:
            status = "pending"
        d["status"] = status
        counts[status] += 1
    pages = load_kpages()
    return {
        "docs": docs,
        "total": len(docs),
        "counts": counts,
        "kpage_total": len(pages),
        "vector_sources": len(ingested),
        "compiled_total": len(compiled),
        "failed_total": counts["failed"],
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def vector_stats() -> dict:
    from kb_core import wiki_engine
    return wiki_engine.stats() or {}


def graph_stats() -> dict:
    try:
        from kb_core.knowledge import wiki_compiler
        graph = wiki_compiler.load_graph()
        return {"nodes": len(graph.get("nodes") or {}),
                "edges": len(graph.get("edges") or [])}
    except Exception:  # noqa: BLE001
        return {"nodes": 0, "edges": 0}


def relevant_hits(query: str, k: int = 3, max_distance: float = 0.95) -> list[dict]:
    """旧 insights.relevant_hits 的轻量替代：按向量距离做诚实过滤。"""
    try:
        from kb_core import wiki_engine
        rows = wiki_engine.search(query, max(k * 3, k))
    except Exception as e:  # noqa: BLE001
        ru.log.warning("向量检索失败 %s: %s", query, e)
        return []
    return [r for r in rows if float(r.get("score") or 9) <= max_distance][:k]
