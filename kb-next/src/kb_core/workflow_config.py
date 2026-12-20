"""旧 UI 流程配置的只读兼容层（第 3 步）。

只读取 `KB_DATA_ROOT/agent_workflows.json` 的 ask 部分；写流程配置将在第 9 步
迁到 `builtin/writing_profiles`。本模块不保存、不改写旧配置文件。
"""
from __future__ import annotations

import os

from kb_core import config
from kb_core import rag_utils as ru

CONF = os.path.join(config.KB_DATA_ROOT, "agent_workflows.json")

ASK_DEFAULT = {"rewrite": True, "rerank": True, "max_evidence": 8, "min_evidence": 1}


def _legacy_flows() -> list[dict]:
    data = ru.read_json(CONF, None)
    if isinstance(data, dict) and isinstance(data.get("flows"), list):
        return [f for f in data["flows"] if isinstance(f, dict)]
    return []


def ask_opts() -> dict:
    """按旧配置里的问答流程读选项；没有配置就返回默认值。"""
    for flow in _legacy_flows():
        if flow.get("kind") == "ask" and flow.get("enabled", True):
            opts = dict(flow.get("opts") or {})
            out = dict(ASK_DEFAULT)
            for key in ("rewrite", "rerank"):
                if key in opts:
                    out[key] = bool(opts[key])
            for key in ("max_evidence", "min_evidence"):
                if key in opts:
                    try:
                        out[key] = int(opts[key])
                    except (TypeError, ValueError):
                        pass
            return out
    return dict(ASK_DEFAULT)


def _flow_from_preset(pid: str, preset: dict) -> dict:
    return {
        "id": "write:" + pid,
        "kind": "write",
        "name": preset.get("name") or pid,
        "doc": preset.get("doc") or "",
        "when": preset.get("when") or "",
        "match": {"genres": list(preset.get("genre") or []),
                  "keywords": list(preset.get("detect") or [])},
        "enabled": True,
        "sections": list(preset.get("sections") or []),
        "min_chars": int(preset.get("min_chars") or 0),
        "must": [list(x) for x in (preset.get("must") or [])],
        "max_rounds": 2,
        "max_marked_ratio": 0.35,
        "draft_extra": str(preset.get("draft_extra") or ""),
        "review_focus": list(preset.get("review_focus") or []),
        "final_checks": list(preset.get("final_checks") or []),
        "stages": [],
    }


def flow_for_write(spec: dict, task_text: str = "") -> dict:
    """旧 pipeline 参考路径用：读旧写流程或从预设生成等价流程。"""
    flows = [f for f in _legacy_flows()
             if f.get("kind") == "write" and f.get("enabled", True)]
    if not flows:
        from kb_core.writing import workflows as W
        flows = [_flow_from_preset(pid, p) for pid, p in W.PRESETS.items()]
    genre = str((spec or {}).get("genre") or "")
    text = "%s %s" % (task_text or "", (spec or {}).get("task_text") or "")
    task_type = str((spec or {}).get("task_type") or "")
    for flow in flows:
        if genre and genre in ((flow.get("match") or {}).get("genres") or []):
            return flow
    for flow in flows:
        if any(k and k in text for k in ((flow.get("match") or {}).get("keywords") or [])):
            return flow
    if task_type in ("修改", "校对", "润色"):
        hit = next((f for f in flows if f.get("id") == "write:polish"), None)
        if hit:
            return hit
    return next((f for f in flows if f.get("id") == "write:default"),
                flows[0] if flows else {})
