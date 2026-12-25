from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / 'src' / 'langbot' / 'templates_user' / 'writing.html'


def test_new_chat_resets_attachments_and_aborts_old_stream():
    text = TEMPLATE.read_text(encoding='utf-8')
    new_chat = text[text.index("$('#newBtn').onclick"):]
    new_chat = new_chat[:new_chat.index('};') + 2]
    assert 'streamEpoch += 1;' in new_chat
    assert 'activeStreamController.abort();' in new_chat
    assert 'busy = false;' in new_chat
    assert 'attachments = []; renderAttachments();' in new_chat
    assert 'curBubble = null; window._tools = null; window._roles = null; window._raw = \'\';' in new_chat

    handle = text[text.index('function handleEvent(ev, epoch){'):]
    handle = handle[:handle.index('/*', 0)]
    assert 'if (epoch != null && epoch !== streamEpoch) return;' in handle
    assert 'handleEvent(JSON.parse(raw.slice(5).trim()), epoch)' in text
    assert text.count('const epoch = streamEpoch;') >= 2
    assert text.count('signal: streamCtl.signal') >= 2
    assert text.count('await handleStreamFailure(e, text, epoch);') >= 1
    assert text.count('await handleStreamFailure(e, label, epoch);') >= 1
    assert text.count('if (epoch === streamEpoch) {') >= 2
    assert 'async function handleStreamFailure(e, userText, epoch){' in text
    assert 'async function recoverStream(sid, userText, epoch){' in text
    assert 'if (epoch != null && epoch !== streamEpoch) return false;' in text
