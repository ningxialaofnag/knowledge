from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / 'src' / 'langbot' / 'templates_user' / 'writing.html'


def _function_body(text: str, name: str) -> str:
    start = text.index(f'async function {name}(')
    end = text.index('\n}\n', start)
    return text[start:end]


def test_confirm_recovery_uses_actual_label_not_fixed_text():
    text = TEMPLATE.read_text(encoding='utf-8')
    confirm = _function_body(text, 'confirmPrep')
    assert 'await handleStreamFailure(e, label, epoch);' in confirm
    assert "await handleStreamFailure(e, '确认并开始写作');" not in confirm
    assert "addMsg('user', esc(label));" in confirm
    assert "text: label" in confirm
    send = _function_body(text, 'send')
    assert 'await handleStreamFailure(e, text, epoch);' in send
    recover = _function_body(text, 'recoverStream')
    assert "String(msgs[lastUser].content || '').trim() !== String(userText || '').trim()" in recover
