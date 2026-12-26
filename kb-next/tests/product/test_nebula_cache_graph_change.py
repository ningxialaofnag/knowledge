"""S-633：编译子进程写完 graph.json 后，星云底稿不能还要等 180 秒 TTL 才看到新图。

invalidate() 只清调用方进程自己的 _cache；fast_compile.py / night_worker.py 是子进程，
它们的 invalidate() 碰不到常驻 app 进程的底稿。修法：取底稿时比对 graph.json 的
(mtime_ns, size)，一变就按过期处理（旧底稿先发，后台重算）。
"""
from __future__ import annotations

import importlib.util
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load_nebula():
    spec = importlib.util.spec_from_file_location("nebula_data_s633", ROOT / "nebula_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ready(mod, key):
    mod._cache.update(ts=time.time(), data={"nodes": [], "links": [], "meta": {}},
                      blob="{}", etag="x", sig="x", graph_key=key)


def test_payload_refreshes_when_graph_file_changed(monkeypatch):
    mod = _load_nebula()
    calls = []
    key = {"value": (10, 100)}
    monkeypatch.setattr(mod, "_graph_key", lambda: key["value"])
    monkeypatch.setattr(mod, "_spawn_refresh", lambda: calls.append(1))
    _ready(mod, (10, 100))

    mod.payload()
    mod.payload_js()
    assert calls == []  # 文件没变：不重算

    key["value"] = (11, 200)  # 编译子进程写完 graph.json
    mod.payload()
    assert calls == [1]
    mod.payload_js()
    assert calls == [1, 1]


def test_stale_also_covers_ttl_and_old_cache_without_key(monkeypatch):
    mod = _load_nebula()
    monkeypatch.setattr(mod, "_graph_key", lambda: (10, 100))
    _ready(mod, (10, 100))
    assert mod._stale(0) is False
    assert mod._stale(mod.GRAPH_TTL + 1) is True
    mod._cache.pop("graph_key")
    assert mod._stale(0) is True  # 升级后旧缓存没有 graph_key：先标脏一次，重建后补上
