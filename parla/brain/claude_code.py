"""The 'brain': drives the Claude Code CLI in headless mode via subprocess.

Why subprocess instead of the Agent SDK: it reuses the exact authentication of
the `claude` you already run in your terminal (your subscription session), with
no separate OAuth flow, and the CLI surface is enough for a turn-based voice
loop.

Conversation continuity uses the documented headless pattern: capture the
session_id on the first turn and pass --resume <id> on every following turn,
always from the same `cwd` (session lookup is scoped to the project directory
and its git worktrees).

Two response modes:
  * ask(prompt)        -> one BrainReply (uses --output-format json)
  * ask_stream(prompt) -> yields sentences as they are generated
                          (uses --output-format stream-json --verbose
                           --include-partial-messages)
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
from dataclasses import dataclass
from typing import Iterator, Optional

from ..config import BrainSettings
from ..streaming import SentenceStreamer


class BrainError(RuntimeError):
    pass


@dataclass
class BrainReply:
    text: str
    session_id: Optional[str]
    cost_usd: Optional[float]
    duration_ms: Optional[int]
    is_error: bool


_STREAM_SENTINEL = object()


def _resolve_binary(binary: str) -> str:
    """Resolve the claude executable across platforms.

    shutil.which honours PATHEXT on Windows, so a bare 'claude' resolves to
    claude.cmd / claude.exe when present.
    """
    if os.path.isabs(binary) and os.path.exists(binary):
        return binary
    found = shutil.which(binary)
    if found:
        return found
    raise BrainError(
        f"Could not find the Claude Code CLI ('{binary}') on PATH.\n"
        "Install it with:  npm install -g @anthropic-ai/claude-code\n"
        "and make sure you are logged in (run `claude` once interactively)."
    )


class ClaudeCodeBrain:
    def __init__(self, settings: BrainSettings) -> None:
        self._cfg = settings
        self._binary = _resolve_binary(settings.binary)
        self._session_id: Optional[str] = None
        self._last_cost: Optional[float] = None

    @property
    def session_id(self) -> Optional[str]:
        return self._session_id

    @property
    def last_cost_usd(self) -> Optional[float]:
        return self._last_cost

    # ------------------------------------------------------------ command build
    def _common_flags(self) -> list[str]:
        cmd: list[str] = []
        if self._session_id:
            cmd += ["--resume", self._session_id]
        if self._cfg.append_system_prompt:
            cmd += ["--append-system-prompt", self._cfg.append_system_prompt]
        if self._cfg.model:
            cmd += ["--model", self._cfg.model]
        if self._cfg.max_turns > 0:
            cmd += ["--max-turns", str(self._cfg.max_turns)]
        if self._cfg.allowed_tools:
            cmd += ["--allowedTools", self._cfg.allowed_tools]
        if self._cfg.dangerously_skip_permissions:
            cmd += ["--dangerously-skip-permissions"]
        elif self._cfg.permission_mode:
            cmd += ["--permission-mode", self._cfg.permission_mode]
        return cmd

    def _build_command(self, prompt: str, *, streaming: bool) -> list[str]:
        cmd = [self._binary, "-p", prompt]
        if streaming:
            cmd += [
                "--output-format", "stream-json",
                "--verbose",
                "--include-partial-messages",
            ]
        else:
            cmd += ["--output-format", "json"]
        cmd += self._common_flags()
        return cmd

    # -------------------------------------------------------------- non-stream
    def ask(self, prompt: str) -> BrainReply:
        cmd = self._build_command(prompt, streaming=False)
        try:
            completed = subprocess.run(
                cmd, cwd=self._cfg.cwd, capture_output=True, text=True,
                encoding="utf-8", timeout=self._cfg.timeout_s, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise BrainError(f"Claude Code timed out after {self._cfg.timeout_s}s.") from exc
        except FileNotFoundError as exc:  # pragma: no cover
            raise BrainError(
                "Failed to launch the Claude Code CLI. On Windows, ensure Node "
                "and the npm global bin are on PATH."
            ) from exc
        if completed.returncode != 0 and not completed.stdout.strip():
            raise BrainError(
                f"Claude Code exited with code {completed.returncode}.\n"
                f"stderr: {completed.stderr.strip()[:2000]}"
            )
        return self._parse_json(completed.stdout, completed.stderr)

    def _parse_json(self, stdout: str, stderr: str) -> BrainReply:
        payload = self._extract_json(stdout)
        if payload is None:
            text = stdout.strip() or stderr.strip()
            return BrainReply(text, self._session_id, None, None, not text)
        session_id = payload.get("session_id") or self._session_id
        if session_id:
            self._session_id = session_id
        cost = payload.get("total_cost_usd")
        if cost is None and isinstance(payload.get("cost"), dict):
            cost = payload["cost"].get("total_cost")
        self._last_cost = cost
        return BrainReply(
            text=(payload.get("result") or "").strip(),
            session_id=session_id,
            cost_usd=cost,
            duration_ms=payload.get("duration_ms"),
            is_error=bool(payload.get("is_error", False)),
        )

    @staticmethod
    def _extract_json(stdout: str) -> Optional[dict]:
        stripped = stdout.strip()
        if not stripped:
            return None
        try:
            obj = json.loads(stripped)
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            pass
        for line in reversed(stripped.splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        return obj
                except json.JSONDecodeError:
                    continue
        return None

    # ------------------------------------------------------------------ stream
    def ask_stream(self, prompt: str) -> Iterator[str]:
        """Yield sentences of Claude's reply as they are generated."""
        cmd = self._build_command(prompt, streaming=True)
        try:
            proc = subprocess.Popen(
                cmd, cwd=self._cfg.cwd, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1,
            )
        except FileNotFoundError as exc:  # pragma: no cover
            raise BrainError(
                "Failed to launch the Claude Code CLI. On Windows, ensure Node "
                "and the npm global bin are on PATH."
            ) from exc

        q: "queue.Queue[object]" = queue.Queue()

        def reader() -> None:
            try:
                for sentence in self._parse_stream(iter(proc.stdout.readline, "")):
                    q.put(sentence)
            finally:
                q.put(_STREAM_SENTINEL)

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()

        produced = False
        while True:
            item = q.get()
            if item is _STREAM_SENTINEL:
                break
            produced = True
            yield item  # type: ignore[misc]

        try:
            proc.wait(timeout=self._cfg.timeout_s)
        except subprocess.TimeoutExpired:
            proc.kill()
        if not produced and proc.returncode not in (0, None):
            raise BrainError(f"Claude Code exited with code {proc.returncode}.")

    def _parse_stream(self, lines: Iterator[str]) -> Iterator[str]:
        """Parse NDJSON stream lines and yield complete sentences.

        Prefers token-level text_delta events; falls back to whole assistant
        text blocks if partial messages are unavailable (older CLI), without
        double-speaking when both are present.
        """
        streamer = SentenceStreamer()
        saw_delta = False
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue  # tolerate non-JSON log noise
            if not isinstance(obj, dict):
                continue

            sid = obj.get("session_id")
            if sid:
                self._session_id = sid
            if obj.get("type") == "result":
                cost = obj.get("total_cost_usd")
                if cost is not None:
                    self._last_cost = cost

            text = self._delta_text(obj)
            if text is not None:
                saw_delta = True
                for sentence in streamer.feed(text):
                    yield sentence
                continue
            if not saw_delta:
                block_text = self._assistant_text(obj)
                if block_text:
                    for sentence in streamer.feed(block_text):
                        yield sentence

        tail = streamer.flush()
        if tail:
            yield tail

    @staticmethod
    def _delta_text(obj: dict) -> Optional[str]:
        if obj.get("type") != "stream_event":
            return None
        delta = (obj.get("event") or {}).get("delta") or {}
        if delta.get("type") == "text_delta":
            return delta.get("text") or ""
        return None

    @staticmethod
    def _assistant_text(obj: dict) -> str:
        if obj.get("type") != "assistant":
            return ""
        content = (obj.get("message") or {}).get("content") or []
        parts = [
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        return "".join(parts)
