"""Text-to-speech using Microsoft Edge neural voices via edge-tts.

Free, no API key, cross-platform — and the pt-BR voices (Francisca, Antonio,
Thalita) are genuinely natural, unlike the OS engine. The service streams MP3,
which we decode to PCM with miniaudio and play through the shared AudioIO.

Not fully offline (it calls Microsoft's public endpoint), but free. For an
offline neural option, plug Piper/Kokoro behind this same interface.
"""

from __future__ import annotations

import asyncio

import numpy as np

from ..config import Settings
from .tts import TtsProvider


class EdgeTts(TtsProvider):
    def __init__(self, settings: Settings, audio_io) -> None:  # noqa: ANN001
        try:
            import edge_tts  # noqa: F401
            import miniaudio  # noqa: F401
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "edge-tts/miniaudio not installed. Install edge extras:\n"
                "    pip install 'parla[edge]'"
            ) from exc
        self._edge_tts = edge_tts
        self._miniaudio = miniaudio
        self._cfg = settings.tts
        self._audio_io = audio_io

    def speak(self, text: str, voice: str | None = None) -> None:
        if not text.strip():
            return
        mp3 = asyncio.run(self._synthesize(text, voice or self._cfg.edge_voice))
        if not mp3:
            return
        decoded = self._miniaudio.decode(mp3)  # -> DecodedSoundFile (int16 samples)
        samples = np.frombuffer(bytes(decoded.samples.tobytes()), dtype=np.int16)
        if decoded.nchannels > 1:  # downmix to mono if needed
            samples = samples.reshape(-1, decoded.nchannels).mean(axis=1).astype(np.int16)
        self._audio_io.play_pcm(samples, decoded.sample_rate)

    def stop(self) -> None:
        self._audio_io.stop()

    async def _synthesize(self, text: str, voice: str) -> bytes:
        communicate = self._edge_tts.Communicate(
            text, voice=voice, rate=self._cfg.edge_rate, pitch=self._cfg.edge_pitch
        )
        chunks = bytearray()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                chunks.extend(chunk["data"])
        return bytes(chunks)
