# parla

**Voice for the Claude Code CLI — straight from your terminal.**

Two modes:

- **`parla listen` (sidecar)** — keep using the Claude Code CLI exactly as you
  do today (type, or use the built-in `/voice` dictation). A background daemon
  watches Claude's output and **speaks the replies back to you**. Your workflow
  doesn't change; you just start hearing the answers.
- **`parla call` (two-way)** — a full hands-free loop where *parla* is the host:
  it captures the mic, transcribes, asks Claude Code (headless), and speaks the
  reply.

Both share the same speech stack:

- 🆓 **Local-first & free by default** — speech-to-text with
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper); text-to-speech
  with the OS engine, or **free neural pt-BR voices via Microsoft Edge**
  (`PARLA_TTS=edge`, no API key).
- 🔑 **Optional OpenAI** — flip one setting to use the OpenAI transcription and
  speech APIs.
- 🎙️ **A distinct voice per project** — in sidecar mode each project gets its
  own pt-BR voice, so you can tell them apart by ear with several sessions open.
- 💻 **Cross-platform** — Windows, macOS and Linux. Audio I/O via
  [`sounddevice`](https://python-sounddevice.readthedocs.io/) (PortAudio).
- 🧩 **Pluggable** — STT and TTS sit behind small interfaces; swapping a
  provider (or adding Piper/Kokoro/Silero) is a single class.

> `parla` is an independent open-source project. It is not affiliated with or
> endorsed by Anthropic. "Claude" and "Claude Code" are trademarks of Anthropic.

---

## Sidecar mode (`parla listen`) — recommended

This is the "keep using Claude Code normally, just hear the answers" mode, and
it's the simplest to live with.

```
you type / dictate in Claude Code (normal, visible)
        │
        ▼
  Claude Code answers ──▶ Stop hook ──▶ parla daemon (background)
                                          │ reads the transcript .jsonl
                                          │ extracts the new reply, strips markdown
                                          ▼
                                       🔊 speaks it
```

Setup (once per project, or `--global` for all projects):

```bash
pip install "parla[local]"     # free local TTS; or [openai]
parla install-hooks            # registers Stop + Notification hooks in .claude/settings.json
```

Then, in a spare terminal:

```bash
parla listen                   # start the daemon; leave it running
```

Now use the Claude Code CLI as you always do. Every time Claude finishes a
reply, you hear it; when it asks for permission, you hear that too. To talk
back, just type — or use Claude Code's built-in `/voice` dictation for full
hands-free.

How it captures the output: the hooks send each event to the daemon, which
reads the session transcript (`transcript_path`) and speaks only the new
assistant text. It **never scrapes the terminal** (no ANSI parsing) and the
hook returns immediately, so Claude Code is never blocked. Code blocks are
skipped (replaced by a short spoken note) — reading code aloud is useless.

Remove the hooks anytime with `parla uninstall-hooks`.

### Sounding like Claude is working (verbosity)

By default the sidecar narrates the *middle* of a turn, not just the final
answer, so long agentic runs don't feel frozen. Pick how much you want to hear
with `parla listen --verbosity <level>`:

- **quiet** — only the final reply and permission/attention prompts.
- **normal** (default) — also speaks the text Claude writes before each tool and
  a short narration of the action ("rodando os testes", "editando Main.cs",
  "consultando datadog"), plus session start, context compaction, and failures.
- **verbose** — also announces subagent completions.

What gets narrated comes from the hook events: `PreToolUse` (preamble text +
action), `PostToolUseFailure` (only failures), `StopFailure` (why a turn
stopped — rate limit, overload), `SessionStart`, `PreCompact`, and `SubagentStop`.
Tool calls are humanised, never read verbatim — a Bash call speaks Claude's own
short description, file tools speak the basename, MCP tools name their server.

It also announces *how* Claude is working, by name where the event allows:

- **MCP server** — `mcp__<server>__<tool>` tool calls → "consultando datadog".
- **Specialist subagent** — `SubagentStart`/`SubagentStop` carry `agent_type` →
  "Chamando o especialista review-csharp" / "review-csharp concluiu".
- **Skill** — the `Skill` tool (model-invoked, via PreToolUse) and
  `UserPromptExpansion` (a `/skill` typed directly) → "usando a skill sabatina".
- **Rule / CLAUDE.md** — best-effort only (verbose). Rules are injected into
  context, not "read" mid-turn, so `InstructionsLoaded` announces generically
  ("Regras do projeto carregadas"); it can't reliably name which rule.

If you want zero narration overhead, install only the reply hooks:
`parla install-hooks --minimal`.

### Voices — pt-BR that doesn't sound robotic

The OS engine (`system`) is robotic in Portuguese. For natural pt-BR, free and
without a key, use the **edge** backend (Microsoft neural voices, the same ones
Azure exposes):

```bash
pip install "parla[edge]"
parla listen --tts edge
```

Default is `pt-BR-FranciscaNeural`; other good ones are `pt-BR-AntonioNeural`
and `pt-BR-ThalitaNeural` (`edge-tts --list-voices` shows them all). Edge is not
fully offline (it calls Microsoft's public endpoint) but it's free. For an
offline neural option, plug Piper or Kokoro behind the same `TtsProvider`.

**A distinct voice per project.** With several sessions open, telling them apart
by name gets old — so the sidecar gives each project its own voice. It's on by
default (round-robin over the voice pool) and pairs perfectly with edge's pt-BR
voices. Pin them explicitly if you like:

```bash
export PARLA_VOICE_MAP="nexinvoice:pt-BR-AntonioNeural,mutuus:pt-BR-FranciscaNeural"
```

Turn it off with `PARLA_VOICE_PER_PROJECT=false`.

---

### Which session does it read? And multiple projects at once

The daemon never guesses. Every hook event carries the `session_id`, `cwd` and
`transcript_path` of the session that fired it, and `parla _hook` forwards that
JSON as-is — so the daemon reads exactly the right transcript. The real question
with several Claude Code sessions running at once is *audio routing*. Three ways
to handle it:

- **One daemon, announced (default).** Install hooks `--global` and run a single
  `parla listen`. When the speaking source changes, it prefixes the project name
  ("Em nexinvoice. …"), so a shared daemon stays intelligible. Audio is still
  serial (one reply finishes before the next starts). Turn it off with
  `--no-announce`.
- **One daemon per project, on its own port (full isolation).** Pin a port when
  installing per-project hooks, then run a daemon per project — each can even use
  a different output device (`PARLA_OUTPUT_DEVICE`):
  ```bash
  cd nexinvoice && parla install-hooks --port 8888
  cd ../mutuus  && parla install-hooks --port 8889
  # terminal A:
  parla listen --port 8888
  # terminal B:
  parla listen --port 8889
  ```
- **One daemon, filtered.** Use global hooks but make a daemon speak only one
  project: `parla listen --match mutuus` ignores every session whose `cwd`
  doesn't contain `mutuus`.

**What happens when two sessions reply at once?** With a single daemon the
speaker is serial: utterances never overlap. If session A is mid-reply when
session B finishes, B is queued and spoken right after A — in arrival order,
each in its own voice, with the project announced ("Em mutuus. …") at the moment
it's actually played. Concurrent hooks are handled on separate threads but the
voice assignment is locked, so two projects starting at the exact same instant
still each get a stable, distinct voice. The trade-off: B waits for A to finish,
so a long reply in A delays B. If you'd rather hear them truly in parallel, run
one daemon per project on its own port and send each to a different output
device (`PARLA_OUTPUT_DEVICE`) — though two voices at once is harder to follow,
which is why serial is the default.

---

## Two-way mode (`parla call`)


Each turn is half-duplex: the microphone is open only while you speak, and
closes while Parla talks, which avoids echo without acoustic cancellation.
Conversation context is preserved across turns using Claude Code's documented
headless pattern (`--output-format json` to capture the `session_id`, then
`--resume <session_id>` on every following turn, all from the same directory).

---

## Prerequisites

1. **Python 3.10+**
2. **Claude Code CLI**, installed and logged in:
   ```bash
   npm install -g @anthropic-ai/claude-code
   claude            # run once to log in, then exit
   ```
   (Requires Node.js — see the Claude Code docs for the current supported
   version.)
3. **An audio backend** (PortAudio ships with the `sounddevice` wheels on
   Windows/macOS; on Linux you may need system packages — see below).

---

## Install

```bash
# free, fully-local stack (Whisper STT + OS TTS)
pip install "parla[local]"

# OpenAI providers instead (or in addition)
pip install "parla[openai]"

# everything
pip install "parla[all]"
```

From source:
```bash
git clone https://github.com/your-org/parla.git
cd parla
pip install -e ".[local]"
```

### Platform notes

**Windows** (primary target)
- Run from **PowerShell** or **Git Bash** (a real terminal, not inside WSL —
  audio passthrough in WSL is unreliable).
- TTS uses SAPv5, already present on Windows. Microphone access uses WASAPI via
  PortAudio — no extra install.
- If `claude` is not found, make sure the npm global bin is on `PATH`
  (`npm config get prefix`).

**macOS**
- TTS uses `NSSpeechSynthesizer` (built in). Grant microphone permission to your
  terminal app on first run.

**Ubuntu / Linux**
- Install audio + TTS system packages:
  ```bash
  sudo apt install -y libportaudio2 espeak-ng
  ```
- For an NVIDIA GPU, set `PARLA_WHISPER_DEVICE=cuda` and
  `PARLA_WHISPER_COMPUTE=float16`.

---

## Usage

```bash
# free local stack, talking in Brazilian Portuguese, default project = current dir
parla

# pick the project Claude Code operates on
parla --cwd /path/to/repo

# use OpenAI for both STT and TTS
parla --stt openai --tts openai

# smaller, faster local model
parla --stt local --model small --language pt

# disable streaming (wait for the full reply before speaking)
parla --no-stream

# list audio devices (to set PARLA_INPUT_DEVICE / PARLA_OUTPUT_DEVICE)
parla --devices
```

Replies **stream by default**: Parla speaks each sentence the moment it is
generated (via `--output-format stream-json`), so the first words come out
while Claude is still writing the rest. Use `--no-stream` for the
wait-then-speak behaviour.

Say a **stop word** (`"parar a call"`, `"encerrar call"`, `"tchau parla"`) or
press **Ctrl+C** to end the call.

Configuration is via CLI flags or a `.env` file — copy `.env.example` to `.env`.
CLI flags override environment variables.

---

## Local vs OpenAI — trade-offs

| | Local (default) | OpenAI |
|---|---|---|
| Cost | Free | Per minute / per character |
| Privacy | Audio never leaves your machine | Audio/text sent to OpenAI |
| Quality | Good (Whisper) / modest (OS TTS) | Higher, especially TTS |
| First run | Downloads the Whisper model (~1.5 GB for `medium`) | Instant |
| Hardware | CPU fine; GPU faster | Negligible local load |

The **brain** (Claude Code) is independent of this choice. Its cost depends on
how you authenticate `claude` (your subscription session vs. an API key).

---

## Permissions & safety

A hands-free voice agent that can edit files or run commands is a real risk.
Parla defaults to the **safe** posture: actions that need approval are simply
not taken (the CLI runs without elevated permissions). Raise this **only**
deliberately:

```env
PARLA_CLAUDE_PERMISSION_MODE=acceptEdits   # let it edit files
PARLA_CLAUDE_ALLOWED_TOOLS=Read,Bash,Edit  # scope the tools it may use
PARLA_CLAUDE_DANGEROUS_SKIP=true           # ⚠️ skip ALL permission prompts
```

Prefer scoping `allowedTools` and committing a per-project
`.claude/settings.json` over blanket skipping.

---

## Extending

- **Higher-quality local TTS** — implement `TtsProvider` with Piper or Kokoro
  and register it in `parla/providers/tts.py`.
- **Neural VAD** — replace `EnergyVad` in `parla/vad.py` with a Silero
  (onnxruntime) detector; nothing else changes.
- **Barge-in** — let the user interrupt mid-sentence by keeping the mic open
  during playback with acoustic echo cancellation.

---

## Renaming the project

`parla` is a placeholder name. To rebrand: rename the `parla/` package folder,
update `name`/`[project.scripts]` in `pyproject.toml`, the `PARLA_*` env prefix
in `parla/config.py`, and search-replace the string in the source. It's a
mechanical find-and-replace.

## License

MIT — see [LICENSE](LICENSE).
