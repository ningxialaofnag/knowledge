"""S-633 补：网关 /api/nebula/meta 真正走的是 kb-next 的 nebula_data 副本。

2.0.40 只修了根目录的 nebula_data.py（旧站 8767）。8765 网关把 /api/nebula/* 交给
新智能体（8768），它的 kb-next 副本还是只按 180 秒 TTL；而且它的
legacy_graph.get_graph() 另有 10 秒时间窗缓存，撞进窗口会把旧图当新底稿。
"""
from __future__ import annotations

import time

from langbot.pkg.product.web_user import legacy_graph, nebula_data


def test_kbnext_payload_refreshes_when_graph_file_changed(monkeypatch):
    key = {"value": (10, 100)}
    calls = []
    monkeypatch.setattr(nebula_data, "_graph_key", lambda: key["value"])
    monkeypatch.setattr(nebula_data, "_spawn_refresh", lambda: calls.append(1))
    monkeypatch.setattr(
        nebula_data,
        "_cache",
        {"ts": time.time(), "data": {"nodes": [], "links": [], "meta": {}},
         "blob": "{}", "etag": "x", "sig": "x", "graph_key": (10, 100)},
    )

    nebula_data.payload()
    nebula_data.payload_js()
    assert calls == []

    key["value"] = (11, 200)  # 编译子进程写完 graph.json
    nebula_data.payload()
    assert calls == [1]
    nebula_data.payload_js()
    assert calls == [1, 1]


def test_legacy_graph_reloads_immediately_when_graph_file_changes(monkeypatch):
    key = {"value": (1, 1)}
    graph = {"value": {"nodes": {"a": {}}, "edges": []}}
    monkeypatch.setattr(
        legacy_graph, "_cache",
        {"key": None, "graph": None, "at": 0.0, "file_key": None},
    )
    monkeypatch.setattr(legacy_graph, "_graph_file_key", lambda: key["value"])
    monkeypatch.setattr(legacy_graph.wiki_compiler, "load_graph", lambda: graph["value"])

    first = legacy_graph.get_graph()
    assert set(first["nodes"]) == {"a"}

    # 10 秒窗口内文件被编译子进程改写：必须立刻重读，不能把旧图当新底稿
    key["value"] = (2, 5)
    graph["value"] = {"nodes": {"a": {}, "b": {}}, "edges": []}
    second = legacy_graph.get_graph()
    assert second is not first
    assert set(second["nodes"]) == {"a", "b"}
