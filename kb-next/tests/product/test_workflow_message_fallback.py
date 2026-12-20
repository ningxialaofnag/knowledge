"""附件消息不能因为缺少 Plain 文本而无法进入 Agent。"""

from langbot.pkg.api.http.service.workflow import _message_chain_fallback_text


def test_image_only_message_gets_text_label():
    assert _message_chain_fallback_text([{'type': 'Image', 'base64': 'data:image/png;base64,AAA'}]) == '[图片]'


def test_file_only_message_keeps_file_name():
    chain = [{'type': 'File', 'name': '关于开展安全检查的通知.pdf'}]
    assert _message_chain_fallback_text(chain) == '[文件: 关于开展安全检查的通知.pdf]'


def test_file_without_name_still_has_label():
    assert _message_chain_fallback_text([{'type': 'File'}]) == '[文件]'


def test_voice_and_unknown_are_not_silently_empty():
    chain = [{'type': 'Voice'}, {'type': 'Unknown', 'text': '[图片下载失败: 缺少媒体内容]'}]
    assert _message_chain_fallback_text(chain) == '[语音][图片下载失败: 缺少媒体内容]'


def test_plain_text_is_preserved():
    assert _message_chain_fallback_text([{'type': 'Plain', 'text': '你好'}]) == '你好'
