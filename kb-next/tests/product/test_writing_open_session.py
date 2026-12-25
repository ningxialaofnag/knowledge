from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / 'src' / 'langbot' / 'templates_user' / 'writing.html'


def test_open_session_waits_for_history_before_switching_sid_and_reports_failure():
    text = TEMPLATE.read_text(encoding='utf-8')
    assert 'let openSessionSeq = 0;' in text
    start = text.index('async function openSession(sid){')
    body = text[start:text.index('\n}\n', start)]
    assert 'const seq = ++openSessionSeq;' in body
    assert body.index('fetch(') < body.index('SID = sid;')
    guard = body.index('if (seq !== openSessionSeq) return;')
    assert guard < body.index('SID = sid;')
    assert 'if (!d.ok) return;' not in body
    assert '切换会话失败：' in body
    assert 'addMsg(\'error\'' in body
    assert 'if (seq !== openSessionSeq) return;' in body[body.index('} catch(e) {'):]
