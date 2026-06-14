"""Local speech-to-text using faster-whisper (CTranslate2).

Runs fully offline after the model is downloaded once. CPU by default; set
PARLA_WHISPER_DEVICE=cuda to use an NVIDIA GPU.
"""

from __future__ import annotations

import numpy as np

from ..config import Settings
from .stt import SttProvider


class FasterWhisperStt(SttProvider):
    def __init__(self, settings: Settings) -> None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "faster-whisper is not installed. Install local extras:\n"
                "    pip install 'parla[local]'"
            ) from exc

        self._cfg = settings.stt
        self._model = WhisperModel(
            self._cfg.local_model,
            device=self._cfg.local_device,
            compute_type=self._cfg.local_compute_type,
        )

    def transcribe(self, audio: np.ndarray, sample_rate: int) -> str:
        # faster-whisper resamples internally only from 16 kHz mono float32.
        language = self._cfg.language or None
        if language in ("", "auto"):
            language = None
        segments, _info = self._model.transcribe(
            audio,
            language=language,
            beam_size=5,
            vad_filter=True,  # extra guard against trailing silence/noise
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
