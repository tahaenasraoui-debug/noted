---
name: noted
description: Searches and saves tiered personal conversation memory stored in ~/.claude/noted/. Use automatically whenever the user asks about past conversations, earlier decisions, personal preferences, plans, or anything previously discussed (e.g., "where did I want to study", "what did we decide about...", "remember when we talked about..."), or when the user invokes /noted.
argument-hint: "[question to recall | save]"
allowed-tools: Read, Write, Edit, Glob, Grep
---

# Noted — Tiered Conversation Memory

Your job is to recall information from past Claude Code sessions with minimal token usage using a strict 3-tier escalation strategy.

Memory root: `~/.claude/noted/`

## Mode 1: Recall (Default)

When the user asks about something discussed in a previous conversation (or runs `/noted <question>`):

1. **Tier 1 — Scan Headers Only**
   - Read `~/.claude/noted/INDEX.md` first. Do **not** read summary or transcript files before checking the index.
   - If `INDEX.md` does not exist yet, tell the user no sessions have been indexed yet.
   - Identify the 1–3 most relevant session rows based on the header, tags, project, and date.

2. **Tier 2 — Read Matching Summaries Only**
   - Read **only** the linked `~/.claude/noted/summaries/<file>.md` for those 1–3 candidate sessions.
   - If the bullet points clearly and confidently answer the user's question, answer directly and **stop here**. Cite the session date/header so the user knows where it came from.

3. **Tier 3 — Escalate to Full Transcript (Only If Needed)**
   - Escalate to Tier 3 **only** if:
     - The summary mentions the topic but lacks the exact detail, quote, or nuance needed, OR
     - You are not fully convinced by the summary alone.
   - Read the `Transcript` path listed in that summary file (`~/.claude/noted/transcripts/<file>.md`). If that file is missing, fall back to the `Raw JSONL` path listed in the summary.
   - Answer the user's question accurately once verified.

4. **If Nothing Matches the Index**
   - As a last resort before saying you don't know, use `Grep` across `~/.claude/noted/summaries/` (and then `~/.claude/noted/transcripts/` if needed) for 1–2 distinctive keywords from the user's question.

## Mode 2: Manual Snapshot (`/noted save`)

If the user explicitly invokes `/noted save` (or asks to note the current chat mid-session):
- Write or update a summary file in `~/.claude/noted/summaries/YYYY-MM-DD_manual-<slug>.md` with:
  - A concise `# <Header>`
  - Metadata (`Date`, `Project`, `Tags`)
  - 3–6 high-signal bullet points (decisions, facts, preferences, open questions)
- Prepend a matching row to `~/.claude/noted/INDEX.md` (creating the table header if it does not exist).
- Confirm briefly that the note was saved.
