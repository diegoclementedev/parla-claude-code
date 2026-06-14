"""Text-to-speech using the OpenAI speech API.

Requests raw PCM (16-bit, 24 kHz mono) and plays it through the shared AudioIO,
so playback honours the configured output device.
"""

from __future__ import annotations

import numpy as np

from ..config import Settings
from .tts import TtsProvider


class OpenAiTts(TtsProvider):
    def __init__(self, settings: Settings, audio_io) -> None:  # noqa: ANN001
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "openai is not installed. Install OpenAI extras:\n"
                "    pip install 'parla[openai]'"
            ) from exc
        if not settings.openai_api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is required for the OpenAI TTS backend."
            )
        self._client = OpenAI(api_key=settings.openai_api_key)
        self._cfg = settings.tts
        self._audio_io = audio_io

    def speak(self, text: str, voice: str | None = None) -> None:
        if not text.strip():
            return
        with self._client.audio.speech.with_streaming_response.create(
            model=self._cfg.openai_model,
            voice=voice or self._cfg.openai_voice,
            input=text,
            response_format="pcm",  # 16-bit signed LE, 24 kHz, mono
        ) as response:
            chunks = bytearray()
            for chunk in response.iter_bytes():
                chunks.extend(chunk)
        if not chunks:
            return
        samples = np.frombuffer(bytes(chunks), dtype="<i2")
        self._audio_io.play_pcm(samples, self._cfg.openai_sample_rate)

    def stop(self) -> None:
        self._audio_io.stop()
