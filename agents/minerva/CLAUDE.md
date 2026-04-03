# CLAUDE.md

This file provides details about the Minerva agent to Claude Code (claude.ai/code) when working with Goose.

## Project

Minerva — Real-time conversation watchdog for sales/negotiation calls.

## Architecture

- `minerva.py` — `MinervaAgent` class: event loop dispatcher that fans out transcript events to registered `IssueDetector` instances
- `issues.py` — `Issue` enum, `TriggerType` enum, `IssueDetector` ABC, `DetectionContext` dataclass
- `detectors/long_monologue.py` — `LongMonologueDetector`: state machine (IDLE → TRACKING → FIRED) with Haiku LLM judgment at 45s threshold
- `tools.py` — `format_transcript` with PROSPECT label (separate from Whisperer's)
- `knowledge/issues.md` — documented issue definitions and detection criteria

### Server-side integration
- Minerva subscribes to `EventBus` alongside Whisperer in `server/session.py`
- Config (`MINERVA_MODEL`, `MONOLOGUE_THRESHOLD`) lives in `agents/minerva/config.py`
- Sends `{ type: "issue", code: "...", label: "..." }` messages via WebSocket

## Environment

- Python 3.11 virtualenv at `venv/`
- Activate: `source venv/bin/activate`
- Install dependencies: `pip install -r requirements.txt`
- Run tests: `venv/bin/python -m pytest tests/test_minerva.py -v`

## Gotchas

- Anthropic SDK reads `ANTHROPIC_API_KEY` env var automatically — don't pass it manually to the client
- Claude model IDs: Sonnet → `claude-sonnet-4-20250514`, Haiku → `claude-haiku-4-5-20251001`
- The `system` param in `client.messages.create()` takes a string, not a list
- LLM judgment: YES = warranted = suppress signal. NO = not warranted = fire signal. Branch on `if response == "NO": send_signal()`
- Detectors must inherit from `IssueDetector` (ABC) — missing `on_event` or `reset` fails at class definition time
- `DetectionContext.prospect_speaking` — set from `collector.partial_tab_text`; timer suppresses if prospect is mid-speech
- `MIC_MIN_WORDS = 4` — mic segments below 4 words are ignored as noise/crosstalk
- `BACKCHANNEL_MAX_WORDS = 2` — tab segments at or below 2 words don't break monologue tracking
- `SUBSTANTIVE_TAB_MIN_WORDS = 8` — only tab segments with 8+ words reset monologue tracking; shorter responses (3-7 words) are treated as reactive answers that don't break a monologue

## Instructions
- Never commit any changes to git, it will always be done by a human.
