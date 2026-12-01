"""Unit tests for Noted session parser, indexer, and CLI."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import log_session


def _write_jsonl(path: Path, entries: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(entry) for entry in entries) + "\n", encoding="utf-8")


def test_extract_text_strips_system_tags_and_joins_blocks() -> None:
    raw = (
        "<system-reminder>hidden prompt</system-reminder>"
        "How should we organize the Postgres migrations?"
    )
    assert log_session.extract_text(raw) == "How should we organize the Postgres migrations?"

    blocks = [
        {"type": "thinking", "text": "ignore me"},
        {"type": "text", "text": "<command-name>/plan</command-name>First part"},
        {"type": "text", "text": "Second part"},
    ]
    assert log_session.extract_text(blocks) == "First part\nSecond part"


def test_parse_transcript_merges_turns_and_skips_sidechains(tmp_path: Path) -> None:
    jsonl = tmp_path / "session.jsonl"
    _write_jsonl(
        jsonl,
        [
            {"type": "user", "message": {"content": "Hello " * 5}},
            {"type": "user", "message": {"content": "follow-up detail"}},
            {"type": "assistant", "isSidechain": True, "message": {"content": "Sidechain"}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Answer one"}]}},
        ],
    )
    turns = log_session.parse_transcript(jsonl)
    assert len(turns) == 2
    assert turns[0][0] == "User"
    assert "follow-up detail" in turns[0][1]
    assert turns[1] == ("Assistant", "Answer one")


def test_sanitize_cell_escapes_pipes_and_newlines() -> None:
    assert log_session.sanitize_cell("A | B\nLine 2") == "A / B Line 2"


def test_update_index_replaces_existing_session_row(tmp_path: Path) -> None:
    noted_root = tmp_path / "noted"
    index_path = log_session.update_index(
        {
            "date": "2026-12-01",
            "short_id": "abcd1234",
            "header": "Initial Plan",
            "tags": ["rust", "cli"],
            "summary_rel": "summaries/2026-12-01_abcd1234.md",
        },
        noted_dir=noted_root,
    )
    log_session.update_index(
        {
            "date": "2026-12-01",
            "short_id": "abcd1234",
            "header": "Updated Plan",
            "tags": ["rust", "cli", "tests"],
            "summary_rel": "summaries/2026-12-01_abcd1234.md",
        },
        noted_dir=noted_root,
    )
    rows = [line for line in index_path.read_text(encoding="utf-8").splitlines() if line.startswith("| 20")]
    assert len(rows) == 1
    assert "Updated Plan" in rows[0]


def test_process_session_creates_tiered_files_without_llm(tmp_path: Path) -> None:
    jsonl = tmp_path / "chat.jsonl"
    _write_jsonl(
        jsonl,
        [
            {"type": "user", "message": {"content": "We decided to deploy the API on Fly.io in Frankfurt."}},
            {"type": "assistant", "message": {"content": "Noted. Updating fly.toml primary_region to fra."}},
        ],
    )
    noted_root = tmp_path / "noted_store"
    res = log_session.process_session(
        {"transcript_path": str(jsonl), "session_id": "12345678abcdef", "cwd": "/work/api"},
        noted_dir=noted_root,
        use_llm=False,
    )
    assert res is not None
    assert Path(res["transcript_file"]).exists()
    assert Path(res["summary_file"]).exists()
    assert Path(res["index_file"]).exists()
    assert "deploy the API on Fly.io" in Path(res["index_file"]).read_text(encoding="utf-8")


def test_process_session_dry_run_skips_writes(tmp_path: Path) -> None:
    jsonl = tmp_path / "chat.jsonl"
    _write_jsonl(
        jsonl,
        [
            {"type": "user", "message": {"content": "Use SQLite WAL mode for local persistence."}},
        ],
    )
    noted_root = tmp_path / "noted_dry"
    res = log_session.process_session(
        {"transcript_path": str(jsonl), "session_id": "feedface99", "cwd": "/work/db"},
        noted_dir=noted_root,
        use_llm=False,
        dry_run=True,
    )
    assert res is not None
    assert res["dry_run"] is True
    assert not noted_root.exists()


def test_summarize_with_claude_parses_json_response(monkeypatch) -> None:
    fake_output = '```json\n{"header": "Fly.io FRA Migration", "tags": ["fly", "infra"], "bullets": ["Chose fra region"]}\n```'

    def fake_run(*_args, **_kwargs):
        return subprocess.CompletedProcess(args=["claude"], returncode=0, stdout=fake_output, stderr="")

    monkeypatch.setattr(log_session.subprocess, "run", fake_run)
    summary = log_session.summarize_with_claude([("User", "Deploy to Fly.io fra")], "/work/api")
    assert summary["header"] == "Fly.io FRA Migration"
    assert summary["tags"] == ["fly", "infra"]
    assert summary["bullets"] == ["Chose fra region"]


def test_main_recursion_guard_and_cli_input(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("NOTED_HOOK_RUNNING", "1")
    assert log_session.main(["--help"]) == 0

    monkeypatch.delenv("NOTED_HOOK_RUNNING")
    jsonl = tmp_path / "cli.jsonl"
    _write_jsonl(
        jsonl,
        [
            {"type": "user", "message": {"content": "Remember to always keep backups encrypted."}},
        ],
    )
    out_dir = tmp_path / "cli_noted"
    rc = log_session.main(
        [
            "--input",
            str(jsonl),
            "--session-id",
            "cafe1234",
            "--cwd",
            "/work/sec",
            "--output-dir",
            str(out_dir),
            "--no-llm",
        ]
    )
    assert rc == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["session_id"] == "cafe1234"
    assert (out_dir / "INDEX.md").exists()
