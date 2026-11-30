#!/usr/bin/env python3
import fcntl
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

NOTED_DIR = Path.home() / ".claude" / "noted"
SUMMARIES_DIR = NOTED_DIR / "summaries"
TRANSCRIPTS_DIR = NOTED_DIR / "transcripts"
INDEX_FILE = NOTED_DIR / "INDEX.md"
LOCK_FILE = NOTED_DIR / ".index.lock"

INDEX_HEADER = """# Noted — Conversation Index

| Date | Session | Header | Tags | Summary |
| --- | --- | --- | --- | --- |
"""

SYSTEM_TAG_RE = re.compile(
    r"<(?:system-reminder|local-command-caveat|command-name|command-message|command-args)[^>]*>.*?</(?:system-reminder|local-command-caveat|command-name|command-message|command-args)>",
    re.DOTALL,
)


def extract_text(content) -> str:
    if isinstance(content, str):
        return SYSTEM_TAG_RE.sub("", content).strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                cleaned = SYSTEM_TAG_RE.sub("", block.get("text", "")).strip()
                if cleaned:
                    parts.append(cleaned)
        return "\n".join(parts).strip()
    return ""


def parse_transcript(jsonl_path: Path) -> list[tuple[str, str]]:
    turns: list[tuple[str, str]] = []
    with jsonl_path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            if entry.get("isSidechain"):
                continue

            entry_type = entry.get("type")
            if entry_type not in ("user", "assistant"):
                continue

            msg = entry.get("message", {})
            text = extract_text(msg.get("content"))
            if not text:
                continue

            role = "User" if entry_type == "user" else "Assistant"
            if turns and turns[-1][0] == role:
                turns[-1] = (role, f"{turns[-1][1]}\n\n{text}")
            else:
                turns.append((role, text))
    return turns


def build_transcript_md(turns: list[tuple[str, str]], meta: dict) -> str:
    lines = [
        f"# Full Transcript — {meta['short_id']}",
        "",
        f"- **Date:** {meta['date']}",
        f"- **Session ID:** `{meta['session_id']}`",
        f"- **Project:** `{meta['cwd']}`",
        f"- **Raw JSONL:** `{meta['jsonl_path']}`",
        "",
        "---",
        "",
    ]
    for role, text in turns:
        lines.append(f"## {role}\n\n{text}\n")
    return "\n".join(lines)


def summarize_with_claude(turns: list[tuple[str, str]], cwd: str) -> dict:
    convo = "\n\n".join(f"{r}: {t}" for r, t in turns)
    if len(convo) > 20000:
        convo = convo[:10000] + "\n\n[...middle truncated...]\n\n" + convo[-10000:]

    prompt = (
        "Summarize this Claude Code conversation for a personal searchable memory index.\n"
        "Return ONLY valid JSON with these exact keys:\n"
        '{"header": "5-10 word specific title naming concrete topics/places/projects", '
        '"tags": ["3-6 lowercase search keywords"], '
        '"bullets": ["3-6 concise bullet points capturing concrete facts, user preferences, decisions, plans, and conclusions"]}\n\n'
        f"Working directory: {cwd}\n\n"
        f"Conversation:\n{convo}"
    )

    env = os.environ.copy()
    env["NOTED_HOOK_RUNNING"] = "1"

    try:
        res = subprocess.run(
            [
                "claude",
                "-p",
                "--bare",
                "--no-session-persistence",
                "--tools",
                "",
                "--model",
                "haiku",
                "--output-format",
                "text",
                prompt,
            ],
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
        raw = res.stdout.strip()
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if res.returncode == 0 and match:
            data = json.loads(match.group(0))
            if data.get("header") and isinstance(data.get("bullets"), list):
                return data
    except Exception:
        pass

    first_user = next((t for r, t in turns if r == "User"), "Untitled session")
    fallback_header = first_user.splitlines()[0][:70].strip()
    return {
        "header": fallback_header or "Untitled session",
        "tags": [Path(cwd).name.lower() if cwd else "general"],
        "bullets": [f"Auto-summary unavailable; first prompt: {fallback_header}"],
    }


def sanitize_cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ").strip()


def update_index(date_str: str, short_id: str, header: str, tags: list[str], summary_rel: str) -> None:
    NOTED_DIR.mkdir(parents=True, exist_ok=True)
    with LOCK_FILE.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        existing_rows = []
        if INDEX_FILE.exists():
            for line in INDEX_FILE.read_text(encoding="utf-8").splitlines():
                if line.startswith("| 20"):
                    if f"| `{short_id}` |" not in line:
                        existing_rows.append(line)

        tag_str = ", ".join(sanitize_cell(t) for t in tags[:6])
        new_row = (
            f"| {date_str} | `{short_id}` | {sanitize_cell(header)} "
            f"| {tag_str} | `{summary_rel}` |"
        )
        content = INDEX_HEADER + "\n".join([new_row, *existing_rows]) + "\n"
        INDEX_FILE.write_text(content, encoding="utf-8")
        fcntl.flock(lock, fcntl.LOCK_UN)


def process_session(payload: dict) -> None:
    transcript_raw = payload.get("transcript_path", "")
    session_id = payload.get("session_id", "")
    cwd = payload.get("cwd", "")

    if not transcript_raw or not session_id:
        return

    jsonl_path = Path(transcript_raw).expanduser()
    if not jsonl_path.exists():
        return

    turns = parse_transcript(jsonl_path)
    user_turns = [t for r, t in turns if r == "User"]
    if len(user_turns) < 1 or sum(len(t) for t in user_turns) < 15:
        return

    SUMMARIES_DIR.mkdir(parents=True, exist_ok=True)
    TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)

    short_id = session_id[:8]
    existing = list(SUMMARIES_DIR.glob(f"*_{short_id}.md"))
    if existing:
        stem = existing[0].stem
        date_str = stem.split("_")[0]
    else:
        date_str = datetime.now().strftime("%Y-%m-%d")
        stem = f"{date_str}_{short_id}"

    transcript_file = TRANSCRIPTS_DIR / f"{stem}.md"
    summary_file = SUMMARIES_DIR / f"{stem}.md"

    meta = {
        "date": date_str,
        "session_id": session_id,
        "short_id": short_id,
        "cwd": cwd,
        "jsonl_path": str(jsonl_path),
    }

    transcript_file.write_text(build_transcript_md(turns, meta), encoding="utf-8")

    summary = summarize_with_claude(turns, cwd)
    header = summary["header"]
    tags = summary.get("tags", [])
    bullets = summary.get("bullets", [])

    summary_md = "\n".join(
        [
            f"# {header}",
            "",
            f"- **Date:** {date_str}",
            f"- **Session:** `{short_id}` (`{session_id}`)",
            f"- **Project:** `{cwd}`",
            f"- **Tags:** {', '.join(tags)}",
            f"- **Transcript:** `{transcript_file}`",
            f"- **Raw JSONL:** `{jsonl_path}`",
            "",
            "## Summary",
            "",
            *[f"- {b}" for b in bullets],
            "",
        ]
    )
    summary_file.write_text(summary_md, encoding="utf-8")

    update_index(date_str, short_id, header, tags, f"summaries/{stem}.md")


def main() -> None:
    if os.environ.get("NOTED_HOOK_RUNNING") == "1":
        return

    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        payload = json.loads(sys.argv[2])
        process_session(payload)
        return

    raw = sys.stdin.read().strip()
    if not raw:
        return
    try:
        json.loads(raw)
    except json.JSONDecodeError:
        return

    subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--worker", raw],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


if __name__ == "__main__":
    main()
