"""The `parla listen` daemon.

A small local HTTP service that Claude Code hooks POST events to. It owns the
TTS engine and a single speaker thread, so audio never overlaps. The HTTP
handler only enqueues work and returns immediately, so hooks never block
Claude Code.

Endpoints:
  POST /hook    - receives a hook event JSON (Stop / Notification / …)
  GET  /health  - liveness check
"""

from __future__ import annotations

import json
import os
import queue
import re
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from ..config import Settings
from ..providers import build_tts
from .narrate import narrate_tool
from .speech_cleanup import clean_for_speech
from .transcript import TranscriptReader

_SHUTDOWN = object()

# Each event's minimum verbosity level to be spoken.
_LEVELS = {"quiet": 0, "normal": 1, "verbose": 2}
_EVENT_MIN_LEVEL = {
    "Stop": 0,
    "Notification": 0,
    "StopFailure": 0,
    "SessionStart": 1,
    "PreToolUse": 1,
    "PreCompact": 1,
    "PostToolUseFailure": 1,
    "SubagentStart": 1,
    "UserPromptExpansion": 1,
    "SubagentStop": 2,
    "InstructionsLoaded": 2,
}


class VoiceDaemon:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._reader = TranscriptReader()
        self._jobs: "queue.Queue[object]" = queue.Queue()
        self._tts = self._build_tts(settings)
        self._worker = threading.Thread(target=self._speak_loop, daemon=True)
        self._last_spoken_project: Optional[str] = None
        self._lock = threading.Lock()  # guards voice assignment (concurrent hooks)
        # Per-project voice assignment (round-robin from the pool + manual map).
        self._voice_map = dict(settings.sidecar.voice_map)
        self._voice_pool = list(settings.sidecar.voice_pool)
        self._assigned: dict[str, str] = {}
        self._next_voice = 0

    # TTS may need an AudioIO (OpenAI PCM playback); the system backend does
    # not, so we avoid importing sounddevice unless required.
    @staticmethod
    def _build_tts(settings: Settings):
        audio_io = None
        if settings.tts.backend in ("openai", "edge"):
            from ..audio import AudioIO

            audio_io = AudioIO(settings.audio, settings.vad)
        return build_tts(settings, audio_io)

    # ------------------------------------------------------------- speaker
    def _speak_loop(self) -> None:
        """Single serial speaker: utterances never overlap. The project is
        announced here (at playback time) so the announcement matches the order
        you actually hear, regardless of what order the hooks arrived in.
        """
        while True:
            job = self._jobs.get()
            if job is _SHUTDOWN:
                return
            text, voice, project = job
            text = str(text).strip()
            if not text:
                continue
            if (self._settings.sidecar.announce_project and project
                    and project != self._last_spoken_project):
                text = f"Em {project}. {text}"
            self._last_spoken_project = project or self._last_spoken_project
            try:
                self._tts.speak(text, voice)
            except Exception as exc:  # never let a bad utterance kill the loop
                print(f"[parla] TTS error: {exc}", file=sys.stderr, flush=True)

    def enqueue(self, text: str, voice: Optional[str] = None,
                project: Optional[str] = None) -> None:
        if text and text.strip():
            self._jobs.put((text, voice, project))

    def skip(self) -> None:
        """Cut the utterance playing now; the queue continues with the next."""
        self._tts.stop()

    def clear(self) -> None:
        """Cut the current utterance and drop everything still queued."""
        drained = 0
        try:
            while True:
                self._jobs.get_nowait()
                drained += 1
        except queue.Empty:
            pass
        self._tts.stop()
        return drained

    def _voice_for(self, project: str) -> Optional[str]:
        """Resolve the voice for a project: manual map, else round-robin pool.
        Called under self._lock because concurrent hooks may assign at once."""
        sc = self._settings.sidecar
        if project and project in self._voice_map:
            return self._voice_map[project]
        if not sc.voice_per_project or not project or not self._voice_pool:
            return None  # provider default
        if project not in self._assigned:
            self._assigned[project] = self._voice_pool[
                self._next_voice % len(self._voice_pool)
            ]
            self._next_voice += 1
        return self._assigned[project]

    def _say(self, event: dict, text: str) -> None:
        project = self._project_name(event)
        with self._lock:
            voice = self._voice_for(project)
        self.enqueue(text, voice, project)

    def _log(self, event: dict, line: str) -> None:
        """Terminal log line, tagged with timestamp + project so concurrent
        sessions are easy to follow on screen (mirrors the per-project voice)."""
        project = self._project_name(event) or "?"
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] [{project}] {line}", file=sys.stderr, flush=True)

    # ------------------------------------------------------------- routing
    def _accepts(self, event: dict) -> bool:
        """Apply the optional cwd filter (one daemon focused on one project)."""
        needle = self._settings.sidecar.match
        if not needle:
            return True
        return needle in (event.get("cwd") or "")

    @staticmethod
    def _project_name(event: dict) -> str:
        cwd = event.get("cwd") or ""
        return os.path.basename(cwd.rstrip("/\\")) if cwd else ""

    def _level_ok(self, event_name: str) -> bool:
        current = _LEVELS.get(self._settings.sidecar.verbosity, 1)
        needed = _EVENT_MIN_LEVEL.get(event_name)
        return needed is not None and current >= needed

    def handle_event(self, event: dict) -> None:
        if not self._accepts(event):
            return
        name = event.get("hook_event_name") or event.get("hookEventName")
        if not name or not self._level_ok(name):
            return
        # Inside a subagent everything is marked isSidechain. We don't narrate the
        # subagent's internal steps — only the start/stop announced from the parent.
        if event.get("isSidechain") and name not in ("SubagentStart", "SubagentStop"):
            return
        handler = {
            "Stop": self._handle_stop,
            "Notification": self._handle_notification,
            "StopFailure": self._handle_stop_failure,
            "SessionStart": self._handle_session_start,
            "PreToolUse": self._handle_pre_tool,
            "PreCompact": self._handle_precompact,
            "PostToolUseFailure": self._handle_tool_failure,
            "SubagentStart": self._handle_subagent_start,
            "SubagentStop": self._handle_subagent_stop,
            "UserPromptExpansion": self._handle_skill_command,
            "InstructionsLoaded": self._handle_instructions_loaded,
        }.get(name)
        if handler:
            handler(event)

    def _speak_assistant_text(self, event: dict) -> None:
        """Speak whatever new assistant text is in the transcript (deduped)."""
        path = event.get("transcript_path")
        session_id = event.get("session_id") or "default"
        if not path:
            return
        spoken = clean_for_speech(self._reader.new_assistant_text(path, session_id))
        if spoken:
            self._log(event, f"🔊 {spoken}")
            self._say(event, spoken)

    def _handle_stop(self, event: dict) -> None:
        self._speak_assistant_text(event)

    def _handle_pre_tool(self, event: dict) -> None:
        tool = event.get("tool_name") or ""
        sc = self._settings.sidecar
        # Speak the prose Claude wrote before this tool, in real time (the `●`
        # blocks). Independent from tool-action narration.
        if sc.speak_progress:
            self._speak_assistant_text(event)
        # Tool-action narration: Skill is always announced; other tools only
        # when narrate_tools is on.
        if tool == "Skill" or sc.narrate_tools:
            action = narrate_tool(tool, event.get("tool_input"))
            if action:
                self._log(event, f"⚙️  {action}")
                self._say(event, action)

    def _handle_tool_failure(self, event: dict) -> None:
        action = narrate_tool(event.get("tool_name"), event.get("tool_input"))
        msg = f"Falhou: {action}" if action else "Uma ação falhou."
        self._log(event, f"⚠️  {msg}")
        self._say(event, msg)

    def _handle_stop_failure(self, event: dict) -> None:
        reason = (
            event.get("reason")
            or event.get("subtype")
            or event.get("error")
            or ""
        )
        mapping = {
            "rate_limit": "Pausa: atingiu o limite de taxa.",
            "overloaded": "Pausa: o serviço está sobrecarregado.",
            "billing_error": "Pausa: problema de cobrança.",
        }
        msg = mapping.get(str(reason), "O turno terminou com um erro.")
        self._log(event, f"⛔ {msg}")
        self._say(event, msg)

    def _handle_session_start(self, event: dict) -> None:
        project = self._project_name(event)
        msg = f"Sessão iniciada em {project}." if project else "Sessão iniciada."
        self._say(event, msg)

    def _handle_precompact(self, event: dict) -> None:
        self._say(event, "Compactando o contexto, um instante.")

    def _handle_subagent_stop(self, event: dict) -> None:
        agent = (event.get("agent_type") or "").strip()
        self._say(event, f"{agent} concluiu." if agent else "Subagente concluído.")

    def _handle_subagent_start(self, event: dict) -> None:
        agent = (event.get("agent_type") or "").strip()
        msg = (f"Chamando o especialista {agent}." if agent
               else "Chamando um subagente especialista.")
        self._log(event, f"🧠 {msg}")
        self._say(event, msg)

    def _handle_skill_command(self, event: dict) -> None:
        # Direct `/skill` invocation path (PreToolUse covers model-invoked skills).
        name = (event.get("command_name") or event.get("command") or "").strip()
        if name:
            self._say(event, f"Usando a skill {name}.")

    def _handle_instructions_loaded(self, event: dict) -> None:
        # Best-effort: rules/CLAUDE.md are injected, not "read" at runtime, and
        # the event may not name which one. Announce generically (+ source if any).
        src = (event.get("source") or event.get("path") or "").strip()
        if src:
            self._say(event, f"Carreguei as regras de {os.path.basename(src)}.")
        else:
            self._say(event, "Regras do projeto carregadas.")

    def _handle_notification(self, event: dict) -> None:
        if not self._settings.sidecar.speak_notifications:
            return
        # A permission prompt pauses the turn (no Stop fires), so any prose Claude
        # wrote just before it is still pending. Flush it first, otherwise
        # "preciso da sua permissão" is spoken before the reply that preceded it.
        if self._settings.sidecar.speak_progress:
            self._speak_assistant_text(event)
        raw = (event.get("message") or "").strip()
        if raw:
            message = self._localize_notification(raw)
            if message:
                self._log(event, f"🔔 {message}")
                self._say(event, message)

    @staticmethod
    def _localize_notification(message: str) -> str:
        """Claude Code notifications come in English; speak a pt-BR equivalent.
        Returns "" for notifications we choose not to speak (e.g. idle/waiting)."""
        low = message.lower()
        perm = re.search(r"permission to use (\w[\w-]*)", message, re.IGNORECASE)
        if perm:
            return f"Preciso da sua permissão para usar {perm.group(1)}."
        if "permission" in low or "approve" in low or "allow" in low:
            return "Preciso da sua permissão."
        if "waiting for your input" in low or "waiting for" in low or "idle" in low:
            return ""  # idle/waiting is noise — don't speak it
        # Unknown notification: avoid reading raw English with a pt-BR voice.
        return "Preciso da sua atenção."

    # ------------------------------------------------------------- serving
    def serve_forever(self) -> None:
        self._worker.start()
        cfg = self._settings.sidecar
        server = ThreadingHTTPServer((cfg.host, cfg.port), _make_handler(self))
        print(self._banner(), file=sys.stderr, flush=True)
        self.enqueue("Parla escutando. Pode usar o Claude Code normalmente.")
        # Keyboard controls in this terminal (skip/clear), if interactive.
        threading.Thread(target=self._input_loop, daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n👋  Encerrando o parla listen.", file=sys.stderr, flush=True)
        finally:
            self._jobs.put(_SHUTDOWN)
            server.shutdown()

    def _input_loop(self) -> None:
        """Read simple keyboard commands from this terminal so the user can skip
        a long utterance without Ctrl+C. No-op when stdin isn't a TTY."""
        if not getattr(sys.stdin, "isatty", lambda: False)():
            return
        print("   ENTER = pular fala atual · 'c'+ENTER = limpar fila",
              file=sys.stderr, flush=True)
        try:
            for line in sys.stdin:
                cmd = line.strip().lower()
                if cmd == "":
                    self.skip()
                    print("⏭️  pulei a fala atual", file=sys.stderr, flush=True)
                elif cmd == "c":
                    n = self.clear()
                    print(f"🧹 fila limpa ({n} na espera)", file=sys.stderr, flush=True)
        except (EOFError, ValueError):
            return  # stdin closed (e.g. backgrounded) — just stop listening

    def _banner(self) -> str:
        cfg = self._settings.sidecar
        return (
            "── parla listen ───────────────────────────────────\n"
            f"  TTS : {self._settings.tts.backend}\n"
            f"  http: http://{cfg.host}:{cfg.port}/hook\n"
            f"  fala: resposta final"
            + (" + avisos de permissão" if cfg.speak_notifications else "")
            + "\n"
            "  Registre os hooks com:  parla install-hooks\n"
            "  ENTER = pular fala · 'c'+ENTER = limpar fila · Ctrl+C = sair\n"
            "────────────────────────────────────────────────────"
        )


def _make_handler(daemon: VoiceDaemon):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:  # silence default access log
            pass

        def _respond(self, code: int, body: dict) -> None:
            payload = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                self._respond(200, {"status": "ok"})
            else:
                self._respond(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path == "/skip":
                daemon.skip()
                self._respond(200, {"ok": True, "action": "skip"})
                return
            if self.path == "/clear":
                n = daemon.clear()
                self._respond(200, {"ok": True, "action": "clear", "dropped": n})
                return
            if self.path != "/hook":
                self._respond(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length", 0) or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                event = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._respond(400, {"error": "invalid json"})
                return
            # Enqueue and return immediately; speaking happens off the request.
            try:
                daemon.handle_event(event if isinstance(event, dict) else {})
            except Exception as exc:  # pragma: no cover
                print(f"[parla] hook error: {exc}", file=sys.stderr, flush=True)
            self._respond(200, {"ok": True})

    return Handler


def run(settings: Optional[Settings] = None) -> int:
    VoiceDaemon(settings or Settings.from_env()).serve_forever()
    return 0
