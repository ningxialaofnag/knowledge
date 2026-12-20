"""Local voice-message transcription for the product.

The WeChat adapter delivers voice messages as SILK audio.  The product used to
hand them to the Agent without any transcript, so the Agent could only say it
could not hear them.  This service decodes the audio and runs a local
faster-whisper model (configured by ``KB_ASR_MODEL``) before the workflow
routes the message.
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import io
import os
import threading
import time
import wave
from typing import Any

import numpy as np

from langbot.pkg.utils import audio as audio_utils

DEFAULT_LANGUAGE = 'zh'


class ProductVoiceService:
    """Transcribe voice attachments; disabled cleanly when no model is installed."""

    def __init__(self, ap: Any) -> None:
        self.ap = ap
        self.model_dir = os.environ.get('KB_ASR_MODEL', '').strip()
        self.language = os.environ.get('KB_ASR_LANGUAGE', DEFAULT_LANGUAGE).strip() or None
        self.initial_prompt = os.environ.get('KB_ASR_PROMPT', '以下是普通话的句子，请用简体中文输出。').strip() or None
        self.enabled = os.environ.get('KB_ASR_ENABLED', '1').strip().lower() not in {'0', 'false', 'off', 'no'}
        try:
            self.threads = max(1, int(os.environ.get('KB_ASR_THREADS', '4') or 4))
        except ValueError:
            self.threads = 4
        self._model = None
        self._load_lock = threading.Lock()
        self._infer_lock = asyncio.Lock()

    @property
    def available(self) -> bool:
        return bool(
            self.enabled
            and self.model_dir
            and os.path.isdir(self.model_dir)
            and importlib.util.find_spec('faster_whisper') is not None
            and importlib.util.find_spec('pilk') is not None
        )

    def _get_model(self):
        if self._model is None:
            with self._load_lock:
                if self._model is None:
                    from faster_whisper import WhisperModel

                    started = time.monotonic()
                    self._model = WhisperModel(
                        self.model_dir,
                        device='cpu',
                        compute_type='int8',
                        cpu_threads=self.threads,
                    )
                    if getattr(self.ap, 'logger', None) is not None:
                        self.ap.logger.info(
                            'Local ASR model loaded: %s (%.1fs)',
                            os.path.basename(self.model_dir.rstrip('/')),
                            time.monotonic() - started,
                        )
        return self._model

    @staticmethod
    def _decode_data_url(value: str) -> bytes:
        raw = str(value or '').strip()
        if not raw:
            raise ValueError('empty voice payload')
        if ',' in raw:
            _, data = raw.split(',', 1)
        else:
            data = raw
        return base64.b64decode(data, validate=False)

    @staticmethod
    def _wav_to_audio(wav_bytes: bytes) -> np.ndarray:
        with wave.open(io.BytesIO(wav_bytes), 'rb') as wf:
            sample_rate = wf.getframerate()
            channels = wf.getnchannels()
            width = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())
        if width != 2:
            raise ValueError(f'unsupported wav sample width: {width}')
        audio = np.frombuffer(frames, dtype='<i2').astype(np.float32) / 32768.0
        if channels > 1:
            audio = audio.reshape(-1, channels).mean(axis=1)
        if sample_rate != 16000:
            from scipy.signal import resample_poly

            audio = resample_poly(audio, 16000, sample_rate).astype(np.float32)
        return audio

    async def _to_wav(self, raw: bytes) -> bytes:
        source = audio_utils.detect_audio_format(raw)
        if source == 'silk':
            return await audio_utils.transcode_audio(raw, 'wav', 'silk')
        if source in ('', 'unknown'):
            raise ValueError('unknown audio format')
        return await audio_utils.transcode_audio(raw, 'wav', source)

    async def warmup(self) -> None:
        if self.available:
            try:
                await asyncio.to_thread(self._get_model)
            except Exception as exc:  # noqa: BLE001 - warmup is best effort
                if getattr(self.ap, 'logger', None) is not None:
                    self.ap.logger.warning('Local ASR warmup failed: %s', type(exc).__name__)

    async def transcribe_data_url(self, data_url: str) -> str:
        if not self.available:
            return ''
        try:
            raw = self._decode_data_url(data_url)
            wav = await self._to_wav(raw)
            audio = self._wav_to_audio(wav)
            if not len(audio):
                return ''
            async with self._infer_lock:
                return await asyncio.to_thread(self._transcribe, audio)
        except Exception as exc:  # noqa: BLE001 - voice failure must not drop the message
            if getattr(self.ap, 'logger', None) is not None:
                self.ap.logger.warning('Voice transcription failed: %s', type(exc).__name__)
            return ''

    def _transcribe(self, audio: np.ndarray) -> str:
        model = self._get_model()
        started = time.monotonic()
        segments, info = model.transcribe(
            audio,
            language=self.language,
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
            initial_prompt=self.initial_prompt,
        )
        text = ''.join(segment.text for segment in segments).strip()
        if getattr(self.ap, 'logger', None) is not None:
            self.ap.logger.info(
                'Voice transcribed: %d chars in %.1fs (audio %.1fs)',
                len(text),
                time.monotonic() - started,
                getattr(info, 'duration', 0.0) or 0.0,
            )
        return text

    async def transcribe_chain(self, chain: list[dict[str, Any]]) -> str:
        if not self.available:
            return ''
        texts: list[str] = []
        for part in chain or []:
            if not isinstance(part, dict) or part.get('type') != 'Voice':
                continue
            data_url = part.get('base64') or ''
            if not data_url:
                continue
            text = await self.transcribe_data_url(str(data_url))
            if text:
                texts.append(text)
        return ' '.join(texts).strip()


def merge_voice_transcript(text: str, transcript: str) -> str:
    """Use the transcript for voice-only messages, append it for mixed ones."""
    transcript = (transcript or '').strip()
    if not transcript:
        return text
    original = str(text or '').strip()
    without_voice = original.replace('[语音]', '').strip()
    if not without_voice:
        return transcript
    return f'{without_voice}\n\n[语音转文字]\n{transcript}'


__all__ = ['ProductVoiceService', 'merge_voice_transcript']
