"""Command-line entry point for Parla.

Subcommands:
  call           two-way voice conversation (parla is the host)   [default]
  listen         sidecar daemon: speak Claude Code's output while you use it
  install-hooks  register Stop/Notification hooks in a Claude Code settings.json
  uninstall-hooks
  _hook          internal: bridge a hook event to the daemon (called by Claude)
  --devices      list audio devices and exit
"""

from __future__ import annotations

import argparse
import dataclasses
import sys

from . import __version__
from .config import Settings


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="parla",
        description="Voice for the Claude Code CLI, from your terminal.",
    )
    p.add_argument("--version", action="version", version=f"parla {__version__}")
    p.add_argument("--devices", action="store_true", help="List audio devices and exit.")

    sub = p.add_subparsers(dest="command")

    call = sub.add_parser("call", help="Two-way voice conversation (default).")
    _add_call_args(call)

    listen = sub.add_parser("listen", help="Sidecar: speak Claude Code's output.")
    listen.add_argument("--tts", choices=["system", "openai", "edge"],
                        help="TTS backend (edge = free neural pt-BR).")
    listen.add_argument("--voice", help="Default voice id (e.g. pt-BR-AntonioNeural).")
    listen.add_argument("--port", type=int, help="Daemon port (default 8888).")
    listen.add_argument("--match", help="Only speak sessions whose cwd contains this.")
    listen.add_argument("--no-announce", action="store_true",
                        help="Don't prefix the project name when the source changes.")
    listen.add_argument("--verbosity", choices=["quiet", "normal", "verbose"],
                        help="quiet=replies only; normal=+actions; verbose=+subagents.")

    inst = sub.add_parser("install-hooks", help="Register hooks in settings.json.")
    inst.add_argument("--global", dest="global_scope", action="store_true",
                      help="Write to ~/.claude/settings.json instead of the project.")
    inst.add_argument("--project", help="Project directory (default: current dir).")
    inst.add_argument("--port", type=int,
                      help="Pin the daemon port for this project's hooks.")
    inst.add_argument("--minimal", action="store_true",
                      help="Only register Stop + Notification (no work narration).")

    uninst = sub.add_parser("uninstall-hooks", help="Remove parla hooks.")
    uninst.add_argument("--global", dest="global_scope", action="store_true")
    uninst.add_argument("--project")

    hook = sub.add_parser("_hook", help=argparse.SUPPRESS)
    hook.add_argument("--port", type=int)

    skip = sub.add_parser("skip", help="Skip the utterance the daemon is speaking now.")
    skip.add_argument("--port", type=int)
    hush = sub.add_parser("hush", help="Skip current utterance and clear the queue.")
    hush.add_argument("--port", type=int)

    # Allow bare `parla` (no subcommand) to behave like `parla call`.
    _add_call_args(p)
    return p


def _add_call_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--stt", choices=["local", "openai"])
    parser.add_argument("--tts", choices=["system", "openai", "edge"])
    parser.add_argument("--model", help="Whisper model for local STT.")
    parser.add_argument("--language", help="Spoken language ISO code for STT.")
    parser.add_argument("--cwd", help="Project directory Claude Code operates on.")
    parser.add_argument("--claude-model", help="Claude model alias or id.")
    parser.add_argument("--no-stream", action="store_true",
                        help="Disable streaming TTS in `call`.")


def _apply_overrides(settings: Settings, args: argparse.Namespace) -> Settings:
    stt, tts, brain = settings.stt, settings.tts, settings.brain
    if getattr(args, "stt", None):
        stt = dataclasses.replace(stt, backend=args.stt)
    if getattr(args, "model", None):
        stt = dataclasses.replace(stt, local_model=args.model)
    if getattr(args, "language", None):
        stt = dataclasses.replace(stt, language=args.language)
    if getattr(args, "tts", None):
        tts = dataclasses.replace(tts, backend=args.tts)
    if getattr(args, "cwd", None):
        brain = dataclasses.replace(brain, cwd=args.cwd)
    if getattr(args, "claude_model", None):
        brain = dataclasses.replace(brain, model=args.claude_model)
    if getattr(args, "no_stream", False):
        brain = dataclasses.replace(brain, streaming=False)
    return dataclasses.replace(settings, stt=stt, tts=tts, brain=brain)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command in ("skip", "hush"):
        import json as _json
        import urllib.request
        from .config import Settings as _S
        port = getattr(args, "port", None) or _S.from_env().sidecar.port
        endpoint = "/clear" if args.command == "hush" else "/skip"
        url = f"http://127.0.0.1:{port}{endpoint}"
        try:
            req = urllib.request.Request(url, data=b"", method="POST")
            with urllib.request.urlopen(req, timeout=2) as resp:
                _json.loads(resp.read() or b"{}")
            print("⏭️  pulei a fala atual" if args.command == "skip"
                  else "🧹 fila limpa")
            return 0
        except Exception:
            print("Não consegui falar com o daemon. O `parla listen` está rodando?",
                  file=sys.stderr)
            return 1

    if args.command == "_hook":
        from .sidecar.hook_bridge import main as hook_main
        return hook_main(port=getattr(args, "port", None))

    if args.devices:
        from .audio import AudioIO
        print(AudioIO.list_devices())
        return 0

    if args.command in ("install-hooks", "uninstall-hooks"):
        from .sidecar import hooks_install
        scope = "global" if getattr(args, "global_scope", False) else "project"
        if args.command == "install-hooks":
            path = hooks_install.install(scope=scope,
                                         project_dir=getattr(args, "project", None),
                                         port=getattr(args, "port", None),
                                         minimal=getattr(args, "minimal", False))
            print(f"Hooks registrados em: {path}")
            port = getattr(args, "port", None)
            listen_cmd = "parla listen" + (f" --port {port}" if port else "")
            print(f"Agora rode `{listen_cmd}` num terminal e use o Claude Code normalmente.")
        else:
            path = hooks_install.uninstall(scope=scope,
                                           project_dir=getattr(args, "project", None))
            print(f"Hooks removidos de: {path}")
        return 0

    if args.command == "listen":
        import dataclasses as _dc
        settings = Settings.from_env()
        sc = settings.sidecar
        tts = settings.tts
        if getattr(args, "tts", None):
            tts = _dc.replace(tts, backend=args.tts)
        if getattr(args, "voice", None):
            tts = _dc.replace(
                tts, edge_voice=args.voice, openai_voice=args.voice,
                system_voice=args.voice,
            )
        if getattr(args, "port", None):
            sc = _dc.replace(sc, port=args.port)
        if getattr(args, "match", None):
            sc = _dc.replace(sc, match=args.match)
        if getattr(args, "no_announce", False):
            sc = _dc.replace(sc, announce_project=False)
        if getattr(args, "verbosity", None):
            sc = _dc.replace(sc, verbosity=args.verbosity)
        settings = _dc.replace(settings, sidecar=sc, tts=tts)
        from .sidecar.daemon import run as run_daemon
        return run_daemon(settings)

    # default / `call`
    settings = _apply_overrides(Settings.from_env(), args)
    from .orchestrator import Orchestrator
    try:
        Orchestrator(settings).run()
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
