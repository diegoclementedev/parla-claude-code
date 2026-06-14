"""Cross-platform microphone capture and speaker playback via sounddevice.

The capture model is intentionally half-duplex: the input stream is only open
while we are listening for a turn, and it is closed while the assistant speaks.
This sidesteps acoustic echo without needing AEC, at the cost of barge-in
(interrupting the bot mid-sentence), which is left as a future enhancement.
"""

from __future__ import annotations

import collections
import queue
import threading
from typing import Optional

import numpy as np
import sounddevice as sd

from .config import AudioSettings, VadSettings
from .vad import EnergyVad, rms


class AudioIO:
    def __init__(self, audio: AudioSettings, vad_settings: VadSettings) -> None:
        self._audio = audio
        self._vad_settings = vad_settings
        self._frame_samples = int(audio.sample_rate * audio.frame_ms / 1000)
        self._interrupt = threading.Event()  # set to stop playback gracefully

    # ------------------------------------------------------------------ capture
    def record_turn(self) -> Optional[np.ndarray]:
        """Block until the user speaks a full utterance; return float32 mono audio.

        Returns None if a turn could not be captured (e.g. only silence within
        the max-utterance window).
        """
        vad = EnergyVad(self._vad_settings)
        frames_q: "queue.Queue[np.ndarray]" = queue.Queue()

        def callback(indata, _frames, _time, status):  # noqa: ANN001
            if status:
                # Overflows are non-fatal; keep going.
                pass
            frames_q.put(indata[:, 0].copy())

        preroll_len = max(1, int(self._vad_settings.preroll_ms / self._audio.frame_ms))
        preroll: "collections.deque[np.ndarray]" = collections.deque(maxlen=preroll_len)

        collected: list[np.ndarray] = []
        in_speech = False
        silence_frames = 0
        speech_frames = 0

        silence_limit = int(self._vad_settings.silence_ms / self._audio.frame_ms)
        min_speech = int(self._vad_settings.min_speech_ms / self._audio.frame_ms)
        max_frames = int(self._vad_settings.max_utterance_ms / self._audio.frame_ms)
        calib_frames = int(self._vad_settings.calibration_ms / self._audio.frame_ms)

        with sd.InputStream(
            samplerate=self._audio.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=self._frame_samples,
            device=self._audio.input_device,
            callback=callback,
        ):
            # 1) Calibrate the noise floor from the first frames.
            calib: list[np.ndarray] = []
            for _ in range(calib_frames):
                calib.append(frames_q.get())
            vad.calibrate(calib)

            # 2) Listen.
            total = 0
            while True:
                frame = frames_q.get()
                total += 1
                speaking_now = vad.is_speech(frame)

                if not in_speech:
                    preroll.append(frame)
                    if speaking_now:
                        speech_frames += 1
                        if speech_frames >= min_speech:
                            in_speech = True
                            collected.extend(preroll)
                            preroll.clear()
                    else:
                        speech_frames = 0
                    if total > max_frames:
                        return None
                else:
                    collected.append(frame)
                    if speaking_now:
                        silence_frames = 0
                    else:
                        silence_frames += 1
                        if silence_frames >= silence_limit:
                            break
                    if len(collected) > max_frames:
                        break

        if not collected:
            return None
        return np.concatenate(collected).astype(np.float32)

    # ----------------------------------------------------------------- playback
    def play_pcm(self, samples: np.ndarray, sample_rate: int) -> None:
        """Play int16 or float32 mono PCM in blocks, blocking until done.

        Uses a managed OutputStream written block by block so a skip can stop
        feeding it and close the stream cleanly. This avoids the abrupt
        sd.stop() abort that makes Core Audio print 'PaMacCore err=-50'.
        """
        if samples.dtype == np.int16:
            data = samples.astype(np.float32) / 32768.0
        else:
            data = samples.astype(np.float32)
        data = np.ascontiguousarray(data).reshape(-1, 1)
        self._interrupt.clear()
        block = 2048
        try:
            with sd.OutputStream(
                samplerate=sample_rate,
                channels=1,
                dtype="float32",
                device=self._audio.output_device,
            ) as stream:
                for start in range(0, len(data), block):
                    if self._interrupt.is_set():
                        break  # stop feeding; `with` closes the stream cleanly
                    stream.write(data[start:start + block])
        except Exception as exc:  # playback issues must not kill the speaker loop
            print(f"[parla] playback error: {exc}", file=__import__("sys").stderr,
                  flush=True)

    def stop(self) -> None:
        """Request a graceful stop of the utterance playing now; play_pcm stops
        feeding the stream and closes it without aborting (no -50 error)."""
        self._interrupt.set()

    @staticmethod
    def list_devices() -> str:
        return str(sd.query_devices())
