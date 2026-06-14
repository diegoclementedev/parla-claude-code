"""Translate a Claude Code tool call into a short, speakable phrase.

The goal is presence, not transcription: "rodando os testes", not the full
command. Claude usually fills a human `description` on Bash calls — we prefer
that. File tools speak just the basename. MCP tools name their server.
"""

from __future__ import annotations

import os


def _basename(path: str | None) -> str:
    if not path:
        return ""
    return os.path.basename(str(path).rstrip("/\\"))


def _bash(ti: dict) -> str:
    desc = (ti.get("description") or "").strip()
    if desc:
        return desc[:80]
    cmd = (ti.get("command") or "").strip()
    if not cmd:
        return "rodando um comando"
    first = cmd.split()[0]
    return f"rodando {first}"


def _file(verb: str):
    return lambda ti: f"{verb} {_basename(ti.get('file_path'))}".strip()


def _skill(ti: dict) -> str:
    name = (ti.get("name") or ti.get("skill") or ti.get("command") or "").strip()
    return f"usando a skill {name}" if name else "usando uma skill"


_HANDLERS = {
    "Bash": _bash,
    "Read": _file("lendo"),
    "Edit": _file("editando"),
    "MultiEdit": _file("editando"),
    "Write": _file("escrevendo"),
    "NotebookEdit": _file("editando o notebook"),
    "Grep": lambda ti: "procurando no código",
    "Glob": lambda ti: "procurando arquivos",
    "WebSearch": lambda ti: "pesquisando na web",
    "WebFetch": lambda ti: "abrindo uma página",
    # Housekeeping tools are too chatty for voice — silence them.
    "TodoWrite": lambda ti: "",
    "Skill": _skill,
    # Task is intentionally not narrated here: the SubagentStart event announces
    # the spawn with the specialist's name, avoiding a double announcement.
    "Task": lambda ti: "",
}


def narrate_tool(tool_name: str | None, tool_input: dict | None) -> str:
    name = tool_name or ""
    ti = tool_input or {}
    if name.startswith("mcp__"):
        parts = name.split("__")
        server = parts[1] if len(parts) > 1 else "um serviço externo"
        return f"consultando {server}"
    handler = _HANDLERS.get(name)
    if handler:
        return handler(ti)
    # Unknown tools are not narrated — avoids noise like "usando task create".
    return ""
