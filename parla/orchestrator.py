"""Conversation orchestrator: the listen -> transcribe -> think -> speak loop.

Half-duplex by design (see audio.py). Each turn:
  1. capture an utterance with VAD
  2. transcribe it (STT provider)
  3. send the text to the Claude Code brain (keeps session via --resume)
  4. speak the reply (TTS provider)
"""

from __future__ import annotations

import sys
import unicodedata

from .audio import AudioIO
from .brain import BrainError, ClaudeCodeBrain
from .config import Settings
from .providers import build_stt, build_tts


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.lower().strip(" .!?,").strip()


class Orchestrator:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._audio = AudioIO(settings.audio, settings.vad)
        self._stt = build_stt(settings)
        self._tts = build_tts(settings, self._audio)
        self._brain = ClaudeCodeBrain(settings.brain)
        self._stop_words = {_normalize(w) for w in settings.stop_words}

    def _is_stop(self, text: str) -> bool:
        norm = _normalize(text)
        return any(sw and sw in norm for sw in self._stop_words)

    def _log(self, msg: str) -> None:
        print(msg, file=sys.stderr, flush=True)

    def run(self) -> None:
        self._log(self._banner())
        self._tts.speak("Estou na linha. Pode falar.")
        try:
            while True:
                self._log("\n🎙️  Ouvindo… (fale; pausa encerra o turno)")
                audio = self._audio.record_turn()
                if audio is None:
                    self._log("… nada capturado, continuo ouvindo.")
                    continue

                self._log("📝  Transcrevendo…")
                text = self._stt.transcribe(audio, self._settings.audio.sample_rate)
                if not text:
                    self._log("… não entendi, pode repetir?")
                    continue
                self._log(f"🗣️  Você: {text}")

                if self._is_stop(text):
                    self._tts.speak("Encerrando a call. Até logo.")
                    self._log("👋  Stop word detectada. Encerrando.")
                    return

                self._log("🤖  Pensando (Claude Code)…")
                self._respond(text)
        except KeyboardInterrupt:
            self._log("\n👋  Ctrl+C — encerrando a call.")

    def _respond(self, prompt: str) -> None:
        """Run one brain turn and speak the reply (streaming when enabled)."""
        try:
            if self._settings.brain.streaming:
                self._respond_streaming(prompt)
            else:
                self._respond_blocking(prompt)
        except BrainError as exc:
            self._log(f"⚠️  {exc}")
            self._tts.speak("Tive um problema ao falar com o Claude Code.")

    def _respond_streaming(self, prompt: str) -> None:
        spoken_any = False
        full: list[str] = []
        for sentence in self._brain.ask_stream(prompt):
            spoken_any = True
            full.append(sentence)
            self._log(f"💬  {sentence}")
            self._tts.speak(sentence)  # first sentence plays while the rest generates
        if not spoken_any:
            self._log("⚠️  Resposta vazia do Claude Code.")
            self._tts.speak("Não consegui gerar uma resposta agora.")
            return
        cost = self._brain.last_cost_usd
        if cost:
            self._log(f"   (custo do turno: ${cost:.4f})")

    def _respond_blocking(self, prompt: str) -> None:
        reply = self._brain.ask(prompt)
        if reply.is_error or not reply.text:
            self._log("⚠️  Resposta vazia ou com erro do Claude Code.")
            self._tts.speak("Não consegui gerar uma resposta agora.")
            return
        cost = f" | ${reply.cost_usd:.4f}" if reply.cost_usd else ""
        self._log(f"💬  Claude: {reply.text}{cost}")
        self._tts.speak(reply.text)

    def _banner(self) -> str:
        s = self._settings
        skip = s.brain.dangerously_skip_permissions
        perm = (
            "DANGEROUS-SKIP ⚠️"
            if skip
            else (s.brain.permission_mode or "default (seguro)")
        )
        return (
            "── parla ──────────────────────────────────────────\n"
            f"  STT : {s.stt.backend}"
            + (f" ({s.stt.local_model})" if s.stt.backend == "local" else "")
            + "\n"
            f"  TTS : {s.tts.backend}\n"
            f"  brain: Claude Code  | cwd: {s.brain.cwd}\n"
            f"  streaming: {'on' if s.brain.streaming else 'off'}  | permissões: {perm}\n"
            "  Para encerrar: diga uma stop word ou pressione Ctrl+C.\n"
            "────────────────────────────────────────────────────"
        )
