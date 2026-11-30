Paste this as `README.md`. Put the two images in `assets/` as `banner.jpg` and `icon.jpg` first, or the pictures at the top will be broken.

````markdown
<p align="center">
  <img src="assets/banner.jpg" alt="Noted — tiered conversation memory for Claude Code" width="100%">
</p>

<p align="center">
  <img src="assets/icon.jpg" alt="Noted" width="96">
</p>

# Noted

Tiered conversation memory skill and auto-summarizer for **Claude Code**.

Instead of stuffing entire past conversations into context, Noted indexes every session on exit and forces a strict 3-tier lookup whenever you ask about past chats:

1. **Tier 1 (`INDEX.md`)** — Scan one-line headers and tags to locate the right session.
2. **Tier 2 (`summaries/*.md`)** — Read only the 3–6 bullet summary of matching sessions.
3. **Tier 3 (`transcripts/*.md`)** — Open the full archived conversation **only** if the summary isn't enough.

## Directory layout

```text
~/.claude/
├── skills/noted/
│   ├── SKILL.md                   # 3-tier lookup instructions + /noted command
│   └── scripts/log_session.py     # Detached SessionEnd summarizer & archiver
└── noted/                         # Auto-created on first session exit
    ├── INDEX.md                   # Tier 1: master header table
    ├── summaries/
    │   └── 2026-11-30_a1b2c3d4.md # Tier 2: bullet summary + transcript link
    └── transcripts/
        └── 2026-11-30_a1b2c3d4.md # Tier 3: clean full Markdown archive
```

## Install

```bash
git clone https://github.com/tahaenasraoui-debug/noted.git ~/.claude/skills/noted
~/.claude/skills/noted/install.sh
```

`install.sh` merges the `SessionEnd` hook into `~/.claude/settings.json` without overwriting existing hooks, and adds a one-line recall hint to `~/.claude/CLAUDE.md`.

## Usage

- **Automatic logging.** Exit any Claude Code session (`/exit` or `Ctrl+D`). A detached worker archives the full Markdown transcript (so it survives Claude Code's 30-day `.jsonl` cleanup), summarizes it with `claude -p --model haiku`, and updates `~/.claude/noted/INDEX.md`.
- **Automatic recall.** Ask in a new session, for example *"where did I want to study?"* or *"what did we decide about the database?"*
- **Explicit recall.** `/noted <question>`
- **Mid-session snapshot.** `/noted save`

## Design

- **Non-blocking exit.** `log_session.py` detaches immediately (`start_new_session=True`), so closing Claude Code is never delayed and the API call is not killed on exit.
- **No recursive hooks.** The summarizer runs `claude -p --bare --no-session-persistence --tools ""` behind a `NOTED_HOOK_RUNNING=1` guard.
- **Safe for resumed sessions.** File locking (`fcntl`) updates the existing index row and files in place if you resume (`claude -r`) and close the same session again.
- **Offline fallback.** If `claude -p` fails or times out, the full transcript is still archived and indexed, using your first prompt as the header.

## Requirements

- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) CLI (`claude` on `PATH`)
- Python 3.9+
- Linux or macOS (`fcntl` file locking)

## License

MIT — [tahaenasraoui-debug](https://github.com/tahaenasraoui-debug)
````
