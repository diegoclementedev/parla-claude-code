"""`parla _hook` — the tiny bridge Claude Code calls on each hook event.

It reads the event JSON from stdin and POSTs it to the running daemon, then
exits 0 no matter what. It must never block or fail the Claude Code session,
so all errors (daemon down, timeout) are swallowed. The heavy work (reading
the transcript, TTS) happens in the daemon, off the hook's critical path.

The target port can be pinned with `--port N` (embedded by `install-hooks
--port N`), so one project always reaches its own daemon regardless of the
terminal's environment. Without it, PARLA_DAEMON_PORT / the default is used.
"""

from __future__ import annotations

import sys
import urllib.request

from ..config import Settings


def main(port: int | None = None) -> int:
    try:
        raw = sys.stdin.buffer.read()
    except Exception:
        return 0
    if not raw:
        return 0

    cfg = Settings.from_env().sidecar
    host = cfg.host
    target_port = port if port is not None else cfg.port
    url = f"http://{host}:{target_port}/hook"
    req = urllib.request.Request(
        url, data=raw, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:
        # Daemon not running or slow — do not disturb the Claude Code session.
        pass
    return 0
