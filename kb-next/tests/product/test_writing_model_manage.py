"""W-71 / S-585：写作输入框右侧的「模型设置」按钮必须明显、可见、可点。"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "src" / "langbot"


def test_writing_model_manage_is_visible_button() -> None:
    writing = (ROOT / "templates_user" / "writing.html").read_text(encoding="utf-8")
    css = (ROOT / "static_user" / "ui-v2" / "agent-premium.css").read_text(encoding="utf-8")

    assert 'id="modelManage"' in writing
    assert 'class="model-manage"' in writing
    assert '<span class="mm-t">模型设置</span>' in writing
    assert 'aria-label="模型设置"' in writing
    # 旧写法把整个入口在 ≤560px 隐藏；现在窄屏只隐藏文字，保留 34px 图标按钮
    assert '#modelBar .model-lab,#modelBar .model-manage,#modelBar .model-scope{display:none}' not in writing
    assert '#modelBar .model-manage .mm-t{display:none}' in writing
    # 点击走 KB_ROOT（子路径部署也正确），parent 与自身都兼容
    assert "const modelManage = $('#modelManage');" in writing
    assert 'window.parent && window.parent.KB_ROOT' in writing
    assert "?page=settings#agent_model" in writing
    assert 'window.parent.location.href = manageUrl' in writing
    # 模型列表读取失败时不能让下拉变灰点不动
    assert "sel.disabled = false;\n    sel.title = '模型列表读取失败" in writing
    # 入口做成 34px 高的带边框按钮，而不是 46×25 的小文本
    assert ".model-manage {" in css
    assert "height: 34px;" in css
    assert "border: 1px solid var(--lt-line);" in css
    assert ".model-manage svg" in css
