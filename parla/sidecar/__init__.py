"""Sidecar mode: speak Claude Code's output while you use it normally."""

from .daemon import VoiceDaemon
from .transcript import TranscriptReader

__all__ = ["VoiceDaemon", "TranscriptReader"]
