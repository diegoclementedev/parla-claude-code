"""Speech-to-text provider interface and factory."""

from __future__ import annotations

import abc

import numpy as np

from ..config import Settings


class SttProvider(abc.ABC):
    """Transcribe float32 mono audio (at settings.audio.sample_rate) to text."""

    @abc.abstractmethod
    def transcribe(self, audio: np.ndarray, sample_rate: int) -> str: ...


def build_stt(settings: Settings) -> SttProvider:
    backend = settings.stt.backend
    if backend == "local":
        from .stt_local import FasterWhisperStt

        return FasterWhisperStt(settings)
    if backend == "openai":
        from .stt_openai import OpenAiStt

        return OpenAiStt(settings)
    raise ValueError(f"Unknown STT backend: {backend!r} (expected 'local' or 'openai')")
