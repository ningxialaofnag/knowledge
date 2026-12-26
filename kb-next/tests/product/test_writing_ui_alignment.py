from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = KB_ROOT.parent


def test_writing_ui_matches_docs_real_entry_and_no_dead_branches():
    template = (
        KB_ROOT / 'src' / 'langbot' / 'templates_user' / 'writing.html'
    ).read_text(encoding='utf-8')
    assert 'class="pr-source"' in template and 'sourceLabels' in template
    assert "if (name === 'sk'){ loadSkillOptions();" in template
    assert "case 'skill':" not in template
    assert "case 'materials':" not in template
    assert "case 'writing_readiness':" not in template
    assert 'kb_agent_prompt' not in template
    guides = sorted((REPO_ROOT / 'docs').glob('界面一览-*.md'))
    assert guides, '缺少 docs/界面一览-*.md 图册'
    guide = guides[-1].read_text(encoding='utf-8')
    manual = (REPO_ROOT / 'docs' / '用户手册.md').read_text(encoding='utf-8')
    assert '可直接发给智能写作' not in guide
    assert '不提供“发给智能写作”按钮' in manual


def test_docs_no_absolute_nas_vol2_links():
    docs = REPO_ROOT / 'docs'
    offenders = [
        str(path.relative_to(REPO_ROOT))
        for path in docs.rglob('*.md')
        if '/vol2/@appdata' in path.read_text(encoding='utf-8')
    ]
    assert offenders == []
