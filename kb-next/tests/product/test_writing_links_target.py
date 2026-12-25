from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / 'src' / 'langbot' / 'templates_user' / 'writing.html'


def test_writing_readiness_and_install_links_stay_inside_embed_shell():
    text = TEMPLATE.read_text(encoding='utf-8')
    assert 'target="_top"' not in text
    assert text.count('target="_parent"') >= 2
    assert "action.label || '去处理'" in text
    assert "row.install.label || '去安装技能'" in text
