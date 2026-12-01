#!/usr/bin/env python3
"""Noted session archiver and 3-tier conversation indexer."""

from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

NOTED_DIR = Path.home() / ".claude" / "noted"
SUMMARIES_DIR = NOTED_DIR / "summaries"
TRANSCRIPTS_DIR = NOTED_DIR / "transcripts"
INDEX_FILE = NOTED_DIR / "INDEX.md"
LOCK_FILE = NOTED_DIR / ".index.lock"
MAX_CONVO_CHARS = 20000
CONVO_SLICE_CHARS = 10000
MIN_USER_CHARS = 15

INDEX_HEADER = """# Noted — Conversation Index

| Date | Session | Header | Tags | Summary |
| --- | --- | --- | --- | --- |
"""

SYSTEM_TAG_RE = re.compile(
    r"<(?:system-reminder|local-command-caveat|command-name|command-message|command-args)[^>]*>"
    r".*?</(?:system-reminder|local-command-caveat|command-name|command-message|command-args)>",
    re.DOTALL,
)

logger = logging.getLogger("noted")


def get_noted_root(noted_dir: Path | None = None) -> Path:
    """Resolve the Noted memory root directory."""
    if noted_dir is not None:
        return noted_dir.expanduser()
    env_dir = os.environ.get("NOTED_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    return NOTED_DIR


def extract_text(content: Any) -> str:
    """Extract plain user/assistant message text and strip internal Claude system tags."""
    if isinstance(content, str):
        return SYSTEM_TAG_RE.sub("", content).strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                cleaned = SYSTEM_TAG_RE.sub("", str(block.get("text", ""))).strip()
                if cleaned:
                    parts.append(cleaned)
        return "\n".join(parts).strip()
    return ""


def parse_transcript(jsonl_path: Path) -> list[tuple[str, str]]:
    """Parse a Claude Code JSONL transcript into merged (Role, text) turns."""
    turns: list[tuple[str, str]] = []
    with jsonl_path.open("r", encoding="utf-8", errors="ignore") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            if not isinstance(entry, dict) or entry.get("isSidechain"):
                continue

            entry_type = entry.get("type")
            if entry_type not in ("user", "assistant"):
                continue

            msg = entry.get("message")
            if not isinstance(msg, dict):
                continue

            text = extract_text(msg.get("content"))
            if not text:
                continue

            role = "User" if entry_type == "user" else "Assistant"
            if turns and turns[-1][0] == role:
                turns[-1] = (role, f"{turns[-1][1]}\n\n{text}")
            else:
                turns.append((role, text))
    return turns


def build_transcript_md(turns: list[tuple[str, str]], meta: dict[str, str]) -> str:
    """Format parsed turns into a clean Markdown Tier 3 transcript document."""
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


def _fallback_summary(turns: list[tuple[str, str]], cwd: str) -> dict[str, Any]:
    first_user = next((text for role, text in turns if role == "User"), "Untitled session")
    fallback_header = first_user.splitlines()[0][:70].strip() if first_user.splitlines() else ""
    return {
        "header": fallback_header or "Untitled session",
        "tags": [Path(cwd).name.lower() if cwd else "general"],
        "bullets": [f"Auto-summary unavailable; first prompt: {fallback_header or 'Untitled'}"],
    }


def summarize_with_claude(
    turns: list[tuple[str, str]], cwd: str, *, use_llm: bool = True
) -> dict[str, Any]:
    """Summarize turns using Claude Haiku or return a deterministic local fallback."""
    if not use_llm:
        return _fallback_summary(turns, cwd)

    convo = "\n\n".join(f"{role}: {text}" for role, text in turns)
    if len(convo) > MAX_CONVO_CHARS:
        convo = (
            convo[:CONVO_SLICE_CHARS]
            + "\n\n[...middle truncated...]\n\n"
            + convo[-CONVO_SLICE_CHARS:]
        )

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
            check=False,
            text=True,
            timeout=60,
            env=env,
        )
        raw = res.stdout.strip()
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if res.returncode == 0 and match:
            data = json.loads(match.group(0))
            if (
                isinstance(data, dict)
                and isinstance(data.get("header"), str)
                and data["header"].strip()
                and isinstance(data.get("bullets"), list)
            ):
                return {
                    "header": data["header"].strip(),
                    "tags": [str(tag) for tag in data.get("tags", []) if str(tag).strip()],
                    "bullets": [str(bullet) for bullet in data["bullets"] if str(bullet).strip()],
                }
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        logger.debug("Falling back after claude summary failure: %s", exc)

    return _fallback_summary(turns, cwd)


def sanitize_cell(text: str) -> str:
    """Escape Markdown table delimiters and line breaks inside INDEX.md cells."""
    return text.replace("|", "/").replace("\n", " ").strip()


def update_index(
    entry: dict[str, Any],
    *,
    noted_dir: Path | None = None,
) -> Path:
    """Update INDEX.md under an exclusive file lock, deduplicating resumed sessions."""
    root = get_noted_root(noted_dir)
    index_file = root / "INDEX.md"
    lock_file = root / ".index.lock"
    root.mkdir(parents=True, exist_ok=True)
    short_id = str(entry["short_id"])
    tags = [str(tag) for tag in entry.get("tags", [])]

    with lock_file.open("w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            existing_rows: list[str] = []
            if index_file.exists():
                for line in index_file.read_text(encoding="utf-8").splitlines():
                    if line.startswith("| 20") and f"| `{short_id}` |" not in line:
                        existing_rows.append(line)

            tag_str = ", ".join(sanitize_cell(tag) for tag in tags[:6])
            new_row = (
                f"| {entry['date']} | `{short_id}` | {sanitize_cell(str(entry['header']))} "
                f"| {tag_str} | `{entry['summary_rel']}` |"
            )
            content = INDEX_HEADER + "\n".join([new_row, *existing_rows]) + "\n"
            index_file.write_text(content, encoding="utf-8")
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
    return index_file


def process_session(
    payload: dict[str, Any],
    *,
    noted_dir: Path | None = None,
    use_llm: bool = True,
    dry_run: bool = False,
) -> dict[str, Any] | None:
    """Archive a session transcript, build its Tier 2 summary, and index it."""
    transcript_raw = str(payload.get("transcript_path", ""))
    session_id = str(payload.get("session_id", ""))
    cwd = str(payload.get("cwd", ""))

    if not transcript_raw or not session_id:
        return None

    jsonl_path = Path(transcript_raw).expanduser()
    if not jsonl_path.exists():
        return None

    turns = parse_transcript(jsonl_path)
    user_turns = [text for role, text in turns if role == "User"]
    if len(user_turns) < 1 or sum(len(text) for text in user_turns) < MIN_USER_CHARS:
        return None

    root = get_noted_root(noted_dir)
    summaries_dir = root / "summaries"
    transcripts_dir = root / "transcripts"

    short_id = session_id[:8]
    existing = list(summaries_dir.glob(f"*_{short_id}.md")) if summaries_dir.exists() else []
    if existing:
        stem = existing[0].stem
        date_str = stem.split("_", maxsplit=1)[0]
    else:
        date_str = datetime.now().strftime("%Y-%m-%d")
        stem = f"{date_str}_{short_id}"

    transcript_file = transcripts_dir / f"{stem}.md"
    summary_file = summaries_dir / f"{stem}.md"

    summary = summarize_with_claude(turns, cwd, use_llm=use_llm)
    header = str(summary["header"])
    tags = [str(tag) for tag in summary.get("tags", [])]
    bullets = [str(bullet) for bullet in summary.get("bullets", [])]

    result: dict[str, Any] = {
        "session_id": short_id,
        "turns": len(turns),
        "header": header,
        "tags": tags,
        "transcript_file": str(transcript_file),
        "summary_file": str(summary_file),
        "index_file": str(root / "INDEX.md"),
        "dry_run": dry_run,
    }
    if dry_run:
        return result

    summaries_dir.mkdir(parents=True, exist_ok=True)
    transcripts_dir.mkdir(parents=True, exist_ok=True)

    meta = {
        "date": date_str,
        "session_id": session_id,
        "short_id": short_id,
        "cwd": cwd,
        "jsonl_path": str(jsonl_path),
    }
    transcript_file.write_text(build_transcript_md(turns, meta), encoding="utf-8")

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
            *[f"- {bullet}" for bullet in bullets],
            "",
        ]
    )
    summary_file.write_text(summary_md, encoding="utf-8")
    update_index(
        {
            "date": date_str,
            "short_id": short_id,
            "header": header,
            "tags": tags,
            "summary_rel": f"summaries/{stem}.md",
        },
        noted_dir=root,
    )
    return result


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for hook and manual invocation."""
    parser = argparse.ArgumentParser(
        description="Archive Claude Code JSONL transcripts and maintain ~/.claude/noted/INDEX.md."
    )
    parser.add_argument("--worker", help="Internal JSON payload passed by detached hook worker")
    parser.add_argument("--input", type=Path, help="Path to a session JSONL file for manual archival")
    parser.add_argument("--session-id", default="manual-session", help="Session ID when using --input")
    parser.add_argument("--cwd", default=".", help="Working directory label when using --input")
    parser.add_argument("--output-dir", type=Path, help="Override memory root (default: ~/.claude/noted)")
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Skip calling `claude` CLI and generate deterministic local summary metadata",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and summarize without writing files to disk",
    )
    return parser


def _run_hook_stdin() -> int:
    raw = sys.stdin.read().strip()
    if raw:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return 0
        if isinstance(parsed, dict):
            subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), "--worker", raw],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
    return 0


def _run_cli_input(args: argparse.Namespace) -> int:
    payload = {
        "transcript_path": str(args.input),
        "session_id": args.session_id,
        "cwd": args.cwd,
    }
    res = process_session(
        payload,
        noted_dir=args.output_dir,
        use_llm=not args.no_llm,
        dry_run=args.dry_run,
    )
    if res is None:
        print("Skipped: transcript not found or too short (< 15 user chars).", file=sys.stderr)
        return 1
    print(json.dumps(res, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for Claude Code SessionEnd hook and standalone CLI runs."""
    if os.environ.get("NOTED_HOOK_RUNNING") == "1":
        return 0

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.worker:
        try:
            payload = json.loads(args.worker)
        except json.JSONDecodeError:
            return 1
        if isinstance(payload, dict):
            process_session(payload, noted_dir=args.output_dir)
        return 0

    if args.input:
        return _run_cli_input(args)

    if sys.stdin.isatty():
        parser.print_help()
        return 0

    return _run_hook_stdin()


if __name__ == "__main__":
    raise SystemExit(main())
