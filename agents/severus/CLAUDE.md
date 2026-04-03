# CLAUDE.md

This file provides details about the Severus agent to Claude Code (claude.ai/code) when working with Goose.

## Project

Severus — Real-time AI SDR coach for sales calls.

## Architecture

Single event-driven Haiku agent with streaming suggestions:

- `severus.py` — `Severus` orchestrator: consumes EventBus transcript events, maintains conversation history as Anthropic messages, streams responses token-by-token via WebSocket
- `prompts.py` — System prompt template with `{user_speaker}`, `{industry}`, `{knowledge_bank_content}` placeholders + knowledge bank file loader
- `tools.py` — `INTENT_VALUES` list (16 intent enum values, referenced by prompt and tests)
- `config.py` — `SEVERUS_MODEL` (Haiku), `SILENCE_CEILING_S`, `MAX_TOKENS` (150), `KNOWLEDGE_BANK_PATH` (defaults to `nudges.md`)

### Trigger logic (source-aware, no polling)
- Tab commit → cancel in-flight, trigger Haiku immediately
- Mic commit → cancel in-flight, append to history only, start 3s ceiling timer
- Ceiling timer → trigger Haiku (coach user to fill silence)

### Response format (line-based, designed for streaming)
```
ACTION: <WAIT|ASK|SPEAK>
SPEECH: <exact words to say, max 30 words>
REASONING: <internal note, not shown to user>
INTENT: <prospect intent> (<confidence 0.0-1.0>)
```

### Conversation history
- Messages alternate user/assistant per Anthropic API constraint
- Multiple transcripts between responses merged into single user message
- Severus's own outputs visible in history — prevents repeat suggestions
- Partials injected as transient `[LIVE: ...]` suffix in system prompt, not in history

### Intent detection
- Parsed from INTENT line in text response (no tool_use)
- Intent and confidence extracted after stream completes, sent as `{"type": "intent"}` WS message

### Server integration
- Server owns transport: WebSocket, ElevenLabs STT, collector, event bus, session
- `server/session.py` imports `Severus` from `agents.severus.severus`
- Collector exposes `prospect_speaking` / `user_speaking` via stream `is_speaking` state

### Knowledge bank
- `nudges.md` loaded by default as few-shot examples in ACTION/SPEECH/REASONING/INTENT format
- Override with `SEVERUS_KNOWLEDGE_BANK` env var

## Environment

- Python 3.11 virtualenv at `venv/`
- Activate: `source venv/bin/activate`
- Install dependencies: `pip install -r requirements.txt`

## Gotchas

- Anthropic SDK reads `ANTHROPIC_API_KEY` env var automatically — don't pass it manually
- Claude model ID: Haiku → `claude-haiku-4-5-20251001` (switched from Sonnet for latency)
- The `system` param in `client.messages.stream()` takes a string, not a list
- Messages must strictly alternate user/assistant — consecutive same-role messages cause 400 error
- Avoid tool_use for structured output — model can respond with ONLY tool_use and no text block, breaking streaming text parsers
- ElevenLabs SDK callbacks are synchronous — bridge to async with `asyncio.get_running_loop().create_task(coro)`
- Stream cancellation: must call `stream.close()` before task cancel to prevent dirty HTTP state
- `stream.get_final_message()` is async — must `await` it or you get a coroutine object, not the message
- Extension hides mic transcripts from display (`popup.js` filters `source === "mic"`)

## Instructions
-  Never commit any changes to git, it will always be done by a human.
