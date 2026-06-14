"""Local, offline text-to-speech using the operating system's speech engine
via pyttsx3 (SAPI5 on Windows, NSSpeechSynthesizer on macOS, espeak on Linux).

This is the most portable free option: no model download, works out of the box
on Windows and macOS. On Linux it requires espeak/espeak-ng to be installed.
Quality is modest; for higher quality switch PARLA_TTS=openai, or plug a local
neural engine (Piper/Kokoro) behind the TtsProvider interface.
"""

from __future__ import annotations

from ..config import Settings
from .tts import TtsProvider


class SystemTts(TtsProvider):
    def __init__(self, settings: Settings) -> None:
        try:
            import pyttsx3
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "pyttsx3 is not installed. It ships with the base install; "
                "reinstall with: pip install parla"
            ) from exc

        self._pyttsx3 = pyttsx3
        self._cfg = settings.tts
        self._language = settings.language
        self._current_engine = None  # set while speaking, for stop()
        # A fresh engine is created per utterance: pyttsx3's run loop is not
        # reliably reusable across calls on every platform.

    def _configure(self, engine, voice: str | None = None) -> None:  # noqa: ANN001
        if self._cfg.rate_wpm:
            engine.setProperty("rate", self._cfg.rate_wpm)
        voice_id = voice or self._cfg.system_voice or self._best_voice_id(engine)
        if voice_id:
            engine.setProperty("voice", voice_id)

    def _best_voice_id(self, engine) -> str:  # noqa: ANN001
        """Pick a voice matching the configured language when possible."""
        lang = self._language.lower()
        short = lang.split("-")[0]
        try:
            voices = engine.getProperty("voices")
        except Exception:
            return ""
        for voice in voices:
            haystack = " ".join(
                str(x).lower()
                for x in (
                    getattr(voice, "id", ""),
                    getattr(voice, "name", ""),
                    getattr(voice, "languages", ""),
                )
            )
            if lang in haystack or short in haystack:
                return voice.id
        return ""

    def speak(self, text: str, voice: str | None = None) -> None:
        if not text.strip():
            return
        engine = self._pyttsx3.init()
        self._current_engine = engine
        try:
            self._configure(engine, voice)
            engine.say(text)
            engine.runAndWait()
        finally:
            try:
                engine.stop()
            except Exception:
                pass
            self._current_engine = None

    def stop(self) -> None:
        engine = self._current_engine
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass
