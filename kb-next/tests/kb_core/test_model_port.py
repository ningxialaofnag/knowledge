from __future__ import annotations

import os

import pytest

from kb_core import config, model_port


def test_model_port_requires_injection():
    model_port.set_port(None)
    with pytest.raises(model_port.ModelPortNotConfigured):
        model_port.chat([{"role": "user", "content": "hi"}])
    with pytest.raises(model_port.ModelPortNotConfigured):
        list(model_port.chat_stream([{"role": "user", "content": "hi"}]))


def test_model_port_forwards_chat_and_stream():
    port = model_port.ScriptedPort("hello", events=[
        {"type": "text", "text": "he"},
        {"type": "done", "message": {"role": "assistant", "content": "he"}},
    ])
    model_port.set_port(port)
    assert model_port.chat([{"role": "user", "content": "x"}], max_tokens=12) == "hello"
    events = list(model_port.chat_stream([{"role": "user", "content": "x"}]))
    assert events[0]["type"] == "text"
    assert events[-1]["type"] == "done"
    assert [c["kind"] for c in port.calls] == ["chat", "chat_stream"]


def test_model_port_validates_shape():
    with pytest.raises(TypeError):
        model_port.set_port(object())
    model_port.set_port(None)


def test_kb_paths_are_isolated_from_production():
    assert config.KB_ROOT == os.environ["KB_TEST_ROOT"]
    assert config.KB_DATA_ROOT.startswith(config.KB_ROOT)
    assert config.KB_SOURCES_ROOT.startswith(config.KB_ROOT)
    assert config.KB_OUTPUT_ROOT.startswith(config.KB_ROOT)


def test_path_roundtrip_under_kb_root():
    p = os.path.join(config.KB_ROOT, "sources", "a.docx")
    assert config.to_abs(config.to_rel(p)) == p
    assert config.to_abs("sources/a.docx") == p


def test_output_dir_priority_and_fallback(tmp_path):
    chosen = config.resolve_output_dir(
        env={"KB_OUTPUT_DIR": str(tmp_path / "kb")}, choices=[], isdir=lambda _: False)
    assert chosen[0] == str(tmp_path / "kb")
    assert "KB_OUTPUT_DIR" in chosen[1]
    fallback = config.resolve_output_dir(env={}, choices=[], isdir=lambda _: False)
    assert fallback[0].startswith(config.KB_ROOT)
