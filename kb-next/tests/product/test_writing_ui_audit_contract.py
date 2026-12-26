from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = KB_ROOT.parent


def test_writing_ui_audits_target_real_skill_dom_and_gate_includes_contract():
    template = (
        KB_ROOT / 'src' / 'langbot' / 'templates_user' / 'writing.html'
    ).read_text(encoding='utf-8')
    assert 'data-mode="manual"' in template
    assert 'data-pick="${esc(id)}"' in template
    assert 'id="skApply"' in template

    composer = (KB_ROOT / 'tools' / 'ui' / 'check_writing_composer.py').read_text(
        encoding='utf-8'
    )
    assert '#skList .sk-row[data-mode="manual"]' in composer
    assert '#skList .sk-row[data-pick]' in composer
    assert 'data-id' not in composer
    assert "#skApply" in composer
    assert "payload.get('skills')" in composer

    office = (REPO_ROOT / 'tools' / 'ui' / 'office_audit.py').read_text(encoding='utf-8')
    assert 'check_writing_composer.py' in office
    assert 'data-id' not in office and 'helpSheet' not in office

    gate = (KB_ROOT / 'scripts' / 'check.sh').read_text(encoding='utf-8')
    assert 'pytest tests/product' in gate


def test_writing_composer_focus_is_only_the_rounded_container():
    """输入框不能再套一个方形 focus outline；焦点由圆角 #box 的 focus-within 环表示。"""
    css = (
        KB_ROOT / 'src' / 'langbot' / 'static_user' / 'ui-v2' / 'a11y.css'
    ).read_text(encoding='utf-8')
    assert '#box > #input:focus-visible' in css
    block = css.split('#box > #input:focus-visible', 1)[1].split('}', 1)[0]
    assert 'outline: none !important' in block
    assert 'box-shadow: none !important' in block
    assert 'outline-offset: 0 !important' in block

    template = (
        KB_ROOT / 'src' / 'langbot' / 'templates_user' / 'writing.html'
    ).read_text(encoding='utf-8')
    assert 'a11y.css?v=20261226b' in template
    # WebKit 可能还缓存着旧版外部 a11y.css；页面内联必须自带同一规则兜底。
    assert '#box > #input:focus-visible' in template
    assert 'outline: none !important' in template

    composer = (KB_ROOT / 'tools' / 'ui' / 'check_writing_composer.py').read_text(
        encoding='utf-8'
    )
    assert "inputOutlineStyle" in composer and "boxFocusRing" in composer
    assert "stale-a11y" in composer, "需保留旧缓存 a11y.css 的降级回归"
