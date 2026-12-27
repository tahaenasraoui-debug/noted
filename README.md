<p align="center">
  <img src="assets/banner.jpg" alt="Noted: tiered conversation memory for Claude Code" width="100%">
</p>

<p align="center">
  <img src="assets/icon.jpg" alt="Noted" width="96">
</p>

# Noted

[![CI](https://github.com/tahaenasraoui-debug/noted/actions/workflows/ci.yml/badge.svg)](https://github.com/tahaenasraoui-debug/noted/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Tiered conversation memory skill and session archiver for **Claude Code**.

Instead of stuffing entire past conversations into context, Noted indexes every session on exit and follows a strict 3-tier lookup whenever you ask about past chats:

1. **Tier 1 (`INDEX.md`)**: Scan one-line headers and tags to locate matching sessions.
2. **Tier 2 (`summaries/*.md`)**: Read only the bullet summary of matching sessions.
3. **Tier 3 (`transcripts/*.md`)**: Open the full archived conversation only when the summary lacks exact detail.

## Demo

![Noted CLI Demo](docs/assets/demo.gif)

## Directory Layout

```text
~/.claude/
├── skills/noted/
│   ├── SKILL.md                   # 3-tier lookup instructions + /noted command
│   └── scripts/log_session.py     # Detached SessionEnd summarizer & CLI archiver
└── noted/                         # Auto-created on first session exit
    ├── INDEX.md                   # Tier 1: master header table
    ├── summaries/
    │   └── 2026-11-30_a1b2c3d4.md # Tier 2: bullet summary + transcript link
    └── transcripts/
        └── 2026-11-30_a1b2c3d4.md # Tier 3: full Markdown archive
```

## Install

```bash
git clone https://github.com/tahaenasraoui-debug/noted.git ~/.claude/skills/noted
~/.claude/skills/noted/install.sh
```

`install.sh` merges the `SessionEnd` hook into `~/.claude/settings.json` without overwriting existing hooks, validates settings JSON before writing, and appends the auto-recall rule to `~/.claude/CLAUDE.md`.

## Usage

- **Automatic logging:** Exit any Claude Code session (`/exit` or `Ctrl+D`). A detached worker archives the full Markdown transcript, summarizes it with `claude -p --model haiku` (falling back locally on error or timeout), and updates `~/.claude/noted/INDEX.md`.
- **Automatic recall:** Ask about earlier chats or decisions in a new session.
- **Explicit recall / snapshot:** `/noted <question>` or `/noted save`.
- **Manual / offline archival CLI:**

```bash
python3 scripts/log_session.py --input path/to/session.jsonl --session-id a1b2c3d4 --no-llm
python3 scripts/log_session.py --input path/to/session.jsonl --dry-run --no-llm
```

Sessions with fewer than 15 characters of your own text are skipped. Use `--output-dir <folder>` or the `NOTED_DIR` environment variable to store the archive somewhere other than `~/.claude/noted`.

## Privacy

- Transcripts are saved as plain, unencrypted text in `~/.claude/noted/`. If you pasted a password or key into a chat, it is in there too.
- To write a summary, Noted sends the conversation to Claude Haiku through your own `claude` CLI. Long conversations are shortened first. The manual command with `--no-llm` sends nothing.

## Uninstall

1. In `~/.claude/settings.json`, remove the `SessionEnd` hook that runs `log_session.py`.
2. In `~/.claude/CLAUDE.md`, remove the line that mentions the `noted` skill.
3. Delete `~/.claude/skills/noted`. Your archive in `~/.claude/noted` stays until you delete it yourself.

## Development & Verification

```bash
bash -n install.sh
uvx ruff check .
uvx pytest -v
```

## Requirements

- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) CLI (`claude` on `PATH` for LLM summaries; `--no-llm` works offline)
- Python 3.9+
- Linux or macOS (`fcntl` file locking)

## License

MIT - [tahaenasraoui-debug](https://github.com/tahaenasraoui-debug)
