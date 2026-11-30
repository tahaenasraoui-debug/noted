#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="$HOME/.claude/skills/noted"

if [ "$SCRIPT_DIR" != "$TARGET_DIR" ]; then
  mkdir -p "$TARGET_DIR/scripts"
  cp "$SCRIPT_DIR/SKILL.md" "$TARGET_DIR/SKILL.md"
  cp "$SCRIPT_DIR/scripts/log_session.py" "$TARGET_DIR/scripts/log_session.py"
fi
chmod +x "$TARGET_DIR/scripts/log_session.py"

python3 - << 'PYEOF'
import json
from pathlib import Path

settings_path = Path.home() / ".claude" / "settings.json"
settings_path.parent.mkdir(parents=True, exist_ok=True)

if settings_path.exists():
    raw = settings_path.read_text(encoding="utf-8").strip()
    data = json.loads(raw) if raw else {}
else:
    data = {}

hook_cmd = "python3 ~/.claude/skills/noted/scripts/log_session.py"
hooks = data.setdefault("hooks", {})
session_end = hooks.setdefault("SessionEnd", [])

already_exists = any(
    h.get("command") == hook_cmd
    for entry in session_end
    if isinstance(entry, dict)
    for h in entry.get("hooks", [])
    if isinstance(h, dict)
)

if not already_exists:
    session_end.append(
        {
            "hooks": [
                {
                    "type": "command",
                    "command": hook_cmd,
                }
            ]
        }
    )
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("Registered SessionEnd hook in ~/.claude/settings.json")
else:
    print("SessionEnd hook already registered in ~/.claude/settings.json")
PYEOF

CLAUDE_MD="$HOME/.claude/CLAUDE.md"
RULE='- Whenever I ask about something from a past chat, earlier decision, or personal preference, use the `noted` skill (Index -> Summary -> Transcript) before guessing.'
touch "$CLAUDE_MD"
if ! grep -Fq 'use the `noted` skill' "$CLAUDE_MD"; then
  printf '\n%s\n' "$RULE" >> "$CLAUDE_MD"
  echo "Added auto-recall rule to ~/.claude/CLAUDE.md"
fi

echo "Noted installed to $TARGET_DIR"
