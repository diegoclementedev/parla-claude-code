"""Speech-to-text using the OpenAI audio transcription API.

Requires OPENAI_API_KEY. Audio is encoded to an in-memory 16-bit WAV (stdlib
`wave`, no extra dependency) before upload.
"""

from __future__ import annotations

import io
import wave

import numpy as np

from ..config import Settings
from .stt import SttProvider


def _float32_to_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    pcm16 = np.clip(audio, -1.0, 1.0)
    pcm16 = (pcm16 * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm16.tobytes())
    return buf.getvalue()


class OpenAiStt(SttProvider):
    def __init__(self, settings: Settings) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "openai is not installed. Install OpenAI extras:\n"
                "    pip install 'parla[openai]'"
            ) from exc
        if not settings.openai_api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is required for the OpenAI STT backend."
            )
        self._client = OpenAI(api_key=settings.openai_api_key)
        self._cfg = settings.stt

    def transcribe(self, audio: np.ndarray, sample_rate: int) -> str:
        wav_bytes = _float32_to_wav_bytes(audio, sample_rate)
        file_tuple = ("turn.wav", wav_bytes, "audio/wav")
        language = self._cfg.language
        kwargs = {}
        if language and language not in ("auto",):
            kwargs["language"] = language
        result = self._client.audio.transcriptions.create(
            model=self._cfg.openai_model,
            file=file_tuple,
            **kwargs,
        )
        return (result.text or "").strip()
