"""Energy-based Voice Activity Detection.

Deliberately dependency-free (numpy only) so installation never breaks on
Windows. The decision is a simple RMS-vs-noise-floor comparison with an
adaptive threshold calibrated from ambient noise at startup.

For noisier environments, this module is the single seam to swap for a
neural VAD (e.g. Silero via onnxruntime) without touching the rest of Parla.
"""

from __future__ import annotations

import numpy as np

from .config import VadSettings


def rms(frame: np.ndarray) -> float:
    """Root-mean-square energy of a float32 [-1, 1] mono frame."""
    if frame.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(frame, dtype=np.float64))))


class EnergyVad:
    """Per-frame speech/no-speech decision with an adaptive threshold."""

    def __init__(self, settings: VadSettings) -> None:
        self._settings = settings
        self._noise_floor: float = 0.0
        self._threshold: float = settings.min_threshold
        self._calibrated = False

    @property
    def threshold(self) -> float:
        return self._threshold

    def calibrate(self, frames: list[np.ndarray]) -> None:
        """Estimate the noise floor from ambient frames and set the threshold."""
        if not frames:
            self._threshold = self._settings.min_threshold
            self._calibrated = True
            return
        energies = np.array([rms(f) for f in frames], dtype=np.float64)
        # Use a high percentile so a stray cough during calibration does not
        # inflate the floor too much, but transient silence does not deflate it.
        self._noise_floor = float(np.percentile(energies, 75))
        adaptive = self._noise_floor * self._settings.threshold_multiplier
        self._threshold = max(adaptive, self._settings.min_threshold)
        self._calibrated = True

    def is_speech(self, frame: np.ndarray) -> bool:
        return rms(frame) >= self._threshold
