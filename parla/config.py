"""Configuration loading.

Precedence (highest first): CLI args > environment variables (.env) > defaults.
All settings are plain data; no side effects here.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Literal, Optional

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv is optional at runtime
    pass


SttBackend = Literal["local", "openai"]
TtsBackend = Literal["system", "openai", "edge"]


def _safe_getcwd() -> str:
    """os.getcwd() can raise FileNotFoundError if the current directory was
    deleted/recreated (e.g. unzipping over the folder you're standing in).
    Fall back to the home directory so parla never crashes on startup."""
    try:
        return os.getcwd()
    except OSError:
        return os.path.expanduser("~")


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = _env(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _parse_voice_map(raw: str | None) -> tuple[tuple[str, str], ...]:
    """Parse "project:voice,other:voice" into (("project","voice"), ...)."""
    if not raw:
        return ()
    pairs = []
    for item in raw.split(","):
        if ":" in item:
            project, voice = item.split(":", 1)
            project, voice = project.strip(), voice.strip()
            if project and voice:
                pairs.append((project, voice))
    return tuple(pairs)


@dataclass(frozen=True)
class AudioSettings:
    sample_rate: int = 16_000          # Whisper expects 16 kHz mono
    frame_ms: int = 30                 # VAD frame size
    input_device: Optional[int] = None  # None = system default
    output_device: Optional[int] = None


@dataclass(frozen=True)
class VadSettings:
    # Energy-based VAD. Tuned for a quiet desk environment.
    calibration_ms: int = 500          # ambient-noise sampling at startup
    threshold_multiplier: float = 2.5  # speech is N x the noise floor...
    min_threshold: float = 0.010       # ...but never below this absolute RMS
    min_speech_ms: int = 250           # ignore blips shorter than this
    silence_ms: int = 900              # trailing silence that ends a turn
    preroll_ms: int = 300              # audio kept before speech was detected
    max_utterance_ms: int = 30_000     # hard cap per turn


@dataclass(frozen=True)
class SttSettings:
    backend: SttBackend = "local"
    language: str = "pt"               # ISO code; "" or "auto" = autodetect
    # local (faster-whisper)
    local_model: str = "medium"        # tiny|base|small|medium|large-v3|...
    local_device: str = "auto"         # cpu|cuda|auto
    local_compute_type: str = "default"  # int8|int8_float16|float16|...
    # openai
    openai_model: str = "whisper-1"    # or gpt-4o-transcribe


@dataclass(frozen=True)
class TtsSettings:
    backend: TtsBackend = "system"
    # system (pyttsx3): voice id is OS-specific; empty = best match for language
    system_voice: str = ""
    rate_wpm: Optional[int] = None     # None = engine default
    # openai
    openai_model: str = "gpt-4o-mini-tts"  # or tts-1 / tts-1-hd
    openai_voice: str = "alloy"
    openai_sample_rate: int = 24_000   # OpenAI PCM output rate
    # edge (Microsoft neural voices, free, no key) — excellent for pt-BR
    edge_voice: str = "pt-BR-FranciscaNeural"
    edge_rate: str = "+0%"             # e.g. "+10%" faster
    edge_pitch: str = "+0Hz"


@dataclass(frozen=True)
class BrainSettings:
    """How we drive the Claude Code CLI in headless mode."""
    binary: str = "claude"             # resolved via PATH if not absolute
    streaming: bool = True             # speak sentences as they generate (lower latency)
    model: str = ""                    # "" = Claude Code default; or opus|sonnet|full id
    cwd: str = field(default_factory=_safe_getcwd)  # project the agent operates on
    max_turns: int = 0                 # 0 = no cap; >0 passes --max-turns
    permission_mode: str = ""          # "" | default | acceptEdits | plan | bypassPermissions
    dangerously_skip_permissions: bool = False
    allowed_tools: str = ""            # e.g. "Read,Bash,Edit"
    timeout_s: int = 240               # subprocess timeout per turn
    append_system_prompt: str = (
        "You are talking to the user out loud over a voice call. "
        "Keep answers short, conversational and free of markdown, code blocks, "
        "tables or bullet symbols, because everything you write is read aloud by "
        "a TTS engine. If you must reference code, describe it briefly instead of "
        "dumping it. Reply in the same language the user speaks."
    )


@dataclass(frozen=True)
class SidecarSettings:
    """The `parla listen` daemon that speaks Claude Code's output."""
    host: str = "127.0.0.1"
    port: int = 8888
    speak_notifications: bool = True   # speak permission/attention prompts
    announce_project: bool = True      # prefix "Em <project>:" when the source changes
    match: str = ""                    # only speak events whose cwd contains this substring
    verbosity: str = "normal"          # quiet | normal | verbose
    speak_progress: bool = True        # speak the `●` prose blocks as they stream, mid-turn
    narrate_tools: bool = False        # announce every tool use (Read/Edit/Bash…); off = quieter
    # Distinct voice per project (great with the 'edge' backend's pt-BR voices).
    voice_per_project: bool = True
    voice_pool: tuple[str, ...] = (
        "pt-BR-FranciscaNeural",
        "pt-BR-AntonioNeural",
        "pt-BR-ThalitaNeural",
    )
    voice_map: tuple[tuple[str, str], ...] = ()  # ((project, voice), ...) manual override


@dataclass(frozen=True)
class Settings:
    language: str = "pt-BR"
    stop_words: tuple[str, ...] = ("parar a call", "encerrar call", "tchau parla")
    openai_api_key: Optional[str] = None
    audio: AudioSettings = field(default_factory=AudioSettings)
    vad: VadSettings = field(default_factory=VadSettings)
    stt: SttSettings = field(default_factory=SttSettings)
    tts: TtsSettings = field(default_factory=TtsSettings)
    brain: BrainSettings = field(default_factory=BrainSettings)
    sidecar: SidecarSettings = field(default_factory=SidecarSettings)

    @staticmethod
    def from_env() -> "Settings":
        return Settings(
            language=_env("PARLA_LANGUAGE", "pt-BR"),
            openai_api_key=_env("OPENAI_API_KEY"),
            audio=AudioSettings(
                sample_rate=_env_int("PARLA_SAMPLE_RATE", 16_000),
                frame_ms=_env_int("PARLA_FRAME_MS", 30),
                input_device=(
                    int(v) if (v := _env("PARLA_INPUT_DEVICE")) is not None else None
                ),
                output_device=(
                    int(v) if (v := _env("PARLA_OUTPUT_DEVICE")) is not None else None
                ),
            ),
            vad=VadSettings(
                threshold_multiplier=_env_float("PARLA_VAD_MULTIPLIER", 2.5),
                min_threshold=_env_float("PARLA_VAD_MIN_THRESHOLD", 0.010),
                silence_ms=_env_int("PARLA_VAD_SILENCE_MS", 900),
            ),
            stt=SttSettings(
                backend=_env("PARLA_STT", "local"),  # type: ignore[arg-type]
                language=_env("PARLA_STT_LANGUAGE", "pt"),
                local_model=_env("PARLA_WHISPER_MODEL", "medium"),
                local_device=_env("PARLA_WHISPER_DEVICE", "auto"),
                local_compute_type=_env("PARLA_WHISPER_COMPUTE", "default"),
                openai_model=_env("PARLA_OPENAI_STT_MODEL", "whisper-1"),
            ),
            tts=TtsSettings(
                backend=_env("PARLA_TTS", "system"),  # type: ignore[arg-type]
                system_voice=_env("PARLA_SYSTEM_VOICE", ""),
                rate_wpm=(
                    int(v) if (v := _env("PARLA_TTS_RATE")) is not None else None
                ),
                openai_model=_env("PARLA_OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
                openai_voice=_env("PARLA_OPENAI_TTS_VOICE", "alloy"),
                edge_voice=_env("PARLA_EDGE_VOICE", "pt-BR-FranciscaNeural"),
                edge_rate=_env("PARLA_EDGE_RATE", "+0%"),
                edge_pitch=_env("PARLA_EDGE_PITCH", "+0Hz"),
            ),
            brain=BrainSettings(
                binary=_env("PARLA_CLAUDE_BIN", "claude"),
                streaming=_env_bool("PARLA_BRAIN_STREAMING", True),
                model=_env("PARLA_CLAUDE_MODEL", ""),
                cwd=_env("PARLA_CLAUDE_CWD", _safe_getcwd()),
                max_turns=_env_int("PARLA_CLAUDE_MAX_TURNS", 0),
                permission_mode=_env("PARLA_CLAUDE_PERMISSION_MODE", ""),
                dangerously_skip_permissions=_env_bool(
                    "PARLA_CLAUDE_DANGEROUS_SKIP", False
                ),
                allowed_tools=_env("PARLA_CLAUDE_ALLOWED_TOOLS", ""),
                timeout_s=_env_int("PARLA_CLAUDE_TIMEOUT", 240),
            ),
            sidecar=SidecarSettings(
                host=_env("PARLA_DAEMON_HOST", "127.0.0.1"),
                port=_env_int("PARLA_DAEMON_PORT", 8888),
                speak_notifications=_env_bool("PARLA_SPEAK_NOTIFICATIONS", True),
                announce_project=_env_bool("PARLA_ANNOUNCE_PROJECT", True),
                match=_env("PARLA_MATCH", ""),
                verbosity=_env("PARLA_VERBOSITY", "normal"),
                speak_progress=_env_bool("PARLA_SPEAK_PROGRESS", True),
                narrate_tools=_env_bool("PARLA_NARRATE_TOOLS", False),
                voice_per_project=_env_bool("PARLA_VOICE_PER_PROJECT", True),
                voice_map=_parse_voice_map(_env("PARLA_VOICE_MAP", "")),
            ),
        )
