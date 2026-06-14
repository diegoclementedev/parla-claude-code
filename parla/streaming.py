"""Incremental sentence segmentation for streaming TTS.

Text deltas arrive token-by-token from the model. We buffer them and emit a
chunk as soon as a sentence boundary is seen, so TTS can start speaking the
first sentence while the rest is still being generated.

A long run without terminal punctuation is flushed on a soft character limit
(broken at the last comma when possible) so the assistant never goes silent
for too long mid-thought.
"""

from __future__ import annotations

import re

_BOUNDARY = re.compile(r"[.!?…]+[\"')\]]*\s|\n+")
_LAST_COMMA = re.compile(r"^(.*[,;:])\s")


class SentenceStreamer:
    def __init__(self, min_chars: int = 2, soft_limit: int = 220) -> None:
        self._buf = ""
        self._min = min_chars
        self._soft_limit = soft_limit

    def feed(self, text: str) -> list[str]:
        self._buf += text
        out: list[str] = []
        while True:
            chunk = self._take_next()
            if chunk is None:
                break
            if len(chunk) >= self._min:
                out.append(chunk)
        return out

    def flush(self) -> str:
        tail = self._buf.strip()
        self._buf = ""
        return tail

    def _take_next(self) -> str | None:
        m = _BOUNDARY.search(self._buf)
        if m:
            end = m.end()
            chunk = self._buf[:end].strip()
            self._buf = self._buf[end:]
            return chunk
        # No terminal punctuation yet: only cut if we've buffered too much.
        if len(self._buf) >= self._soft_limit:
            comma = _LAST_COMMA.match(self._buf)
            if comma:
                cut = comma.end(1)
                chunk = self._buf[:cut].strip()
                self._buf = self._buf[cut:].lstrip()
                return chunk
        return None
