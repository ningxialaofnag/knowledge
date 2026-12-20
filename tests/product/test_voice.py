import io
import wave

import numpy as np

from langbot.pkg.product.voice import ProductVoiceService, merge_voice_transcript


def test_voice_only_message_uses_transcript():
    assert merge_voice_transcript('[语音]', '能看着我发的这个图片吗') == '能看着我发的这个图片吗'


def test_mixed_message_keeps_text_and_appends_transcript():
    assert (
        merge_voice_transcript('[语音]\n给我写个通知', '明天上午九点开会')
        == '给我写个通知\n\n[语音转文字]\n明天上午九点开会'
    )


def test_empty_transcript_leaves_text_untouched():
    assert merge_voice_transcript('[语音]', '') == '[语音]'


def test_voice_service_is_disabled_without_model(monkeypatch):
    monkeypatch.delenv('KB_ASR_MODEL', raising=False)
    service = ProductVoiceService(None)
    assert service.available is False
    assert service.model_dir == ''


def test_wav_is_read_and_resampled_to_16k():
    samples = (np.sin(np.linspace(0, 6.28 * 440, 480) * 0).astype(np.int16)).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(samples * 3)
    audio = ProductVoiceService._wav_to_audio(buf.getvalue())
    assert len(audio) == 960
    assert audio.dtype == np.float32
