"""`parla install-hooks` — register the Stop and Notification hooks in a
Claude Code settings.json so the daemon receives events.

We use `type: command` calling `parla _hook` (not an HTTP hook) because the
same command string works on Windows, macOS and Linux, and does not depend on
the CLI's HTTP-hook support. The merge is idempotent: existing hooks are kept
and we never add a duplicate of our own.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

_HOOK_COMMAND = "parla _hook"
# Rich set powers the "Claude is working" narration; minimal is just replies.
_EVENTS_RICH = (
    "Stop", "Notification", "StopFailure", "SessionStart",
    "PreToolUse", "PostToolUseFailure", "PreCompact",
    "SubagentStart", "SubagentStop", "UserPromptExpansion", "InstructionsLoaded",
)
_EVENTS_MINIMAL = ("Stop", "Notification")


def _hook_command(port: int | None) -> str:
    return f"{_HOOK_COMMAND} --port {port}" if port else _HOOK_COMMAND


def _settings_path(scope: str, project_dir: str | None) -> Path:
    if scope == "global":
        return Path.home() / ".claude" / "settings.json"
    base = Path(project_dir or os.getcwd())
    return base / ".claude" / "settings.json"


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (json.JSONDecodeError, OSError):
        return {}


def _is_our_hook(hook: dict) -> bool:
    return hook.get("type") == "command" and str(
        hook.get("command", "")
    ).startswith(_HOOK_COMMAND)


def _has_our_hook(entries: list) -> bool:
    return any(_is_our_hook(h) for group in entries for h in group.get("hooks", []))


def install(scope: str = "project", project_dir: str | None = None,
            port: int | None = None, minimal: bool = False) -> Path:
    path = _settings_path(scope, project_dir)
    settings = _load(path)
    hooks = settings.setdefault("hooks", {})
    command = _hook_command(port)
    events = _EVENTS_MINIMAL if minimal else _EVENTS_RICH

    for event in events:
        entries = hooks.setdefault(event, [])
        if not _has_our_hook(entries):
            entries.append(
                {"hooks": [{"type": "command", "command": command, "timeout": 10}]}
            )

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def uninstall(scope: str = "project", project_dir: str | None = None) -> Path:
    path = _settings_path(scope, project_dir)
    settings = _load(path)
    hooks = settings.get("hooks", {})
    for event in _EVENTS_RICH:  # remove ours from any event we might have added
        entries = hooks.get(event, [])
        kept = [
            group
            for group in entries
            if not any(_is_our_hook(h) for h in group.get("hooks", []))
        ]
        if kept:
            hooks[event] = kept
        else:
            hooks.pop(event, None)
    if path.exists():
        path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
