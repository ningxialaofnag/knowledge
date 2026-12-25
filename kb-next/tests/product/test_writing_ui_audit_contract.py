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
