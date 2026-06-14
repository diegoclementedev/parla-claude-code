"""Turn markdown-ish assistant text into something pleasant to read aloud.

Code fences are dropped (reading code char-by-char is useless over voice) and
replaced with a short spoken placeholder; inline emphasis, headers, list
markers and links are stripped to their visible text.
"""

from __future__ import annotations

import re

_FENCE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE = re.compile(r"`([^`]+)`")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_HEADER = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_BULLET = re.compile(r"^\s*[-*+]\s+", re.MULTILINE)
_NUMBERED = re.compile(r"^\s*\d+\.\s+", re.MULTILINE)
_BOLD_ITALIC = re.compile(r"(\*\*|__|\*|_)(.+?)\1")
_BLOCKQUOTE = re.compile(r"^\s*>\s?", re.MULTILINE)
_MULTISPACE = re.compile(r"[ \t]{2,}")
_MULTINEWLINE = re.compile(r"\n{3,}")

_CODE_PLACEHOLDER = "  (trecho de código omitido)  "


def clean_for_speech(text: str) -> str:
    if not text:
        return ""
    text = _FENCE.sub(_CODE_PLACEHOLDER, text)
    text = _IMAGE.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = _INLINE_CODE.sub(r"\1", text)
    text = _HEADER.sub("", text)
    text = _BLOCKQUOTE.sub("", text)
    text = _BULLET.sub("", text)
    text = _NUMBERED.sub("", text)
    text = _BOLD_ITALIC.sub(r"\2", text)
    text = _MULTISPACE.sub(" ", text)
    text = _MULTINEWLINE.sub("\n\n", text)
    return text.strip()
