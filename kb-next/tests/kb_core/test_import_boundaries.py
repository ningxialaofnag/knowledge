from __future__ import annotations

import importlib
import pkgutil
import sys

EXPECTED_TOOLS = {
    "kb_conv_search", "kb_search", "kb_ingest", "kb_stats", "kb_list_folders",
    "doc_read", "doc_write", "doc_long_write", "doc_revise", "doc_render",
    "doc_from_template", "doc_template_list", "doc_template_outline",
    "doc_add_image", "doc_check", "doc_rules", "pdf_write", "ppt_write",
    "xlsx_write", "diagram_make",
    "skill_list", "skill_load", "skill_read_file",
    "std_check", "web_search", "profile_get", "profile_set",
}


def _kb_core_modules() -> list[str]:
    import kb_core
    out = ["kb_core"]
    for info in pkgutil.walk_packages(kb_core.__path__, kb_core.__name__ + "."):
        out.append(info.name)
    return out


def test_import_all_kb_core_modules_without_framework():
    for name in _kb_core_modules():
        importlib.import_module(name)
    loaded = set(sys.modules)
    assert "flask" not in loaded, "kb_core 不得加载 Flask"
    assert "quart" not in loaded, "kb_core 不得加载 Quart"
    assert "langbot" not in loaded, "kb_core 不得加载 LangBot"


def test_registry_has_all_27_tools_and_schemas():
    from kb_core.tools.registry import load_builtin_tools, registry
    load_builtin_tools()
    assert set(registry.names()) == EXPECTED_TOOLS
    schemas = registry.schemas()
    assert len(schemas) == 27
    assert all(s["type"] == "function" for s in schemas)
    assert all(s["function"]["name"] in EXPECTED_TOOLS for s in schemas)
    # 每个工具的参数都是可序列化的 JSON Schema 对象。
    import json
    json.dumps(schemas, ensure_ascii=False)


def test_wiki_engine_lazy_onnx_import_uses_kb_core(monkeypatch):
    """抽取后函数内的 embed_onnx 延迟导入必须落到 kb_core.embedding。

    这个分支只在「没有 torch / 配置 onnx 查询编码器 / 查询时报错回退」时才走，
    模块级 import 检查发现不了，所以用假编码器真正触发 get_model()。
    """
    from kb_core import embedding, wiki_engine

    class FakeOnnxEncoder:
        def __init__(self, model_dir, onnx_path, threads=4):
            self.args = (model_dir, onnx_path, threads)

    monkeypatch.setattr(embedding, "OnnxEncoder", FakeOnnxEncoder)
    monkeypatch.setenv("RAG_QUERY_ENCODER", "onnx")
    monkeypatch.setattr(wiki_engine, "_model", None)
    try:
        model = wiki_engine.get_model()
        assert isinstance(model, FakeOnnxEncoder)
    finally:
        monkeypatch.setattr(wiki_engine, "_model", None)
