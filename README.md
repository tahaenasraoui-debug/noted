# Noted

Tiered conversation memory skill and auto-summarizer for **Claude Code**.

Instead of stuffing entire past conversations into context, Noted automatically indexes every session on exit and forces a strict 3-tier lookup whenever you ask about past chats:

1. **Tier 1 (`INDEX.md`)** — Scan one-line headers and tags to locate the right session.
2. **Tier 2 (`summaries/*.md`)** — Read only the 3–6 bullet summary of matching sessions.
3. **Tier 3 (`transcripts/*.md`)** — Open the full archived conversation **only** if the summary isn't enough.

## Directory Layout

```text
~/.claude/
├── skills/noted/
│   ├── SKILL.md                   # 3-tier lookup instructions + /noted command
│   └── scripts/log_session.py     # Detached SessionEnd summarizer & archiver
└── noted/                         # Auto-created on first session exit
    ├── INDEX.md                   # Tier 1: Master header table
    ├── summaries/
    │   └── 2026-11-30_a1b2c3d4.md # Tier 2: Bullet summary + transcript link
    └── transcripts/
        └── 2026-11-30_a1b2c3d4.md # Tier 3: Clean full Markdown archive
```

## Quick Install

```bash
git clone [https://github.com/tahaenasraoui-debug/noted.git](https://github.com/tahaenasraoui-debug/noted.git) ~/.claude/skills/noted
~/.claude/skills/noted/install.sh
```

`install.sh` safely merges the `SessionEnd` hook into `~/.claude/settings.json` without overwriting existing hooks, and adds a one-line recall hint to `~/.claude/CLAUDE.md`.

## Usage

- **Automatic logging:** Just exit any Claude Code session (`/exit` or `Ctrl+D`). A detached background worker archives the full Markdown transcript (so it survives Claude Code's 30-day `.jsonl` cleanup), summarizes it with `claude -p --model haiku`, and updates `~/.claude/noted/INDEX.md`.
- **Automatic recall:** Ask naturally in any new session (e.g., *"where did I want to study?"* or *"what did we decide about the database?"*).
- **Explicit recall:** Run `/noted <question>`.
- **Manual mid-session snapshot:** Run `/noted save`.

## Design Details

- **Non-blocking exit:** `log_session.py` detaches immediately (`start_new_session=True`) so closing Claude Code is never delayed and API calls aren't killed on exit.
- **No recursive hooks:** Calls `claude -p --bare --no-session-persistence --tools ""` with a `NOTED_HOOK_RUNNING=1` environment guard.
- **Safe for resumed sessions:** Uses file locking (`fcntl`) and updates the existing index row/files in place if you resume (`claude -r`) and close the same session again.
- **Offline fallback:** If `claude -p` fails or times out, the full transcript is still archived and indexed using your first prompt as the fallback header.

## Requirements

- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) CLI (`claude` on `PATH`)
- Python 3.9+
- Linux or macOS (`fcntl` file locking)

## License

MIT — [tahaenasraoui-debug](https://github.com/tahaenasraoui-debug)
