"""Read a Claude Code session transcript (.jsonl) and extract the assistant
text that has not been spoken yet.

Transcript shape (one JSON object per line):
  - {"type":"user","message":{"role":"user","content":"<prompt>"},"uuid":...}
  - tool results also arrive as type="user" but with a content *array* of
    tool_result blocks (no text) — those are NOT user turns.
  - {"type":"assistant","message":{"content":[{"type":"text","text":...},
    {"type":"thinking",...},{"type":"tool_use",...}]},"uuid":...}
  - On the streaming path one assistant turn is split across several lines,
    one content block per line, each with its own uuid.
  - Subagent (Task) activity is marked "isSidechain": true and is ignored.

State is kept per session_id (set of spoken assistant uuids) so repeated Stop
events never re-speak the same text.
"""

from __future__ import annotations

import json
from typing import Optional


def _entry_text(entry: dict) -> str:
    """Concatenate text blocks of an assistant entry (skip thinking/tool_use)."""
    content = entry.get("message", {}).get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts = [
        block.get("text", "")
        for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    ]
    return "".join(parts)


def _is_user_turn(entry: dict) -> bool:
    """True for a real user prompt; False for tool_result envelopes."""
    if entry.get("type") != "user":
        return False
    content = entry.get("message", {}).get("content")
    if isinstance(content, str):
        return True
    if isinstance(content, list):
        return any(
            isinstance(b, dict) and b.get("type") == "text" for b in content
        )
    return False


class TranscriptReader:
    def __init__(self) -> None:
        self._spoken: dict[str, set[str]] = {}

    def new_assistant_text(self, transcript_path: str, session_id: str) -> str:
        entries = self._load(transcript_path)
        if not entries:
            return ""

        # Find the boundary of the current turn: the last real user prompt.
        last_user_idx = -1
        for i, entry in enumerate(entries):
            if entry.get("isSidechain"):
                continue
            if _is_user_turn(entry):
                last_user_idx = i

        spoken = self._spoken.setdefault(session_id, set())
        chunks: list[str] = []
        for entry in entries[last_user_idx + 1 :]:
            if entry.get("type") != "assistant" or entry.get("isSidechain"):
                continue
            uuid = entry.get("uuid")
            if uuid and uuid in spoken:
                continue
            text = _entry_text(entry).strip()
            if uuid:
                spoken.add(uuid)
            if text:
                chunks.append(text)
        return "\n".join(chunks).strip()

    @staticmethod
    def _load(path: str) -> list[dict]:
        out: list[dict] = []
        try:
            with open(path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(obj, dict):
                        out.append(obj)
        except (OSError, FileNotFoundError):
            return []
        return out
