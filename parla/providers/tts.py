"""Text-to-speech provider interface and factory."""

from __future__ import annotations

import abc

from ..config import Settings


class TtsProvider(abc.ABC):
    @abc.abstractmethod
    def speak(self, text: str, voice: str | None = None) -> None:
        """Synthesize `text` (optionally with a specific voice) and play it,
        blocking until playback finishes."""

    def stop(self) -> None:
        """Interrupt playback in progress, if the backend supports it.
        Default: no-op. Used to skip the current utterance without killing
        the daemon."""


def build_tts(settings: Settings, audio_io) -> TtsProvider:  # noqa: ANN001
    backend = settings.tts.backend
    if backend == "system":
        from .tts_system import SystemTts

        return SystemTts(settings)
    if backend == "openai":
        from .tts_openai import OpenAiTts

        return OpenAiTts(settings, audio_io)
    if backend == "edge":
        from .tts_edge import EdgeTts

        return EdgeTts(settings, audio_io)
    raise ValueError(
        f"Unknown TTS backend: {backend!r} (expected 'system', 'openai' or 'edge')"
    )
