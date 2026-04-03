# Predictive Severus — Comprehend-then-Compose Architecture

**Date:** 2026-03-17
**Status:** Draft
**Author:** Mohit + Claude

## Problem

Severus currently generates suggestions *after* the other person stops talking. This reactive pipeline introduces 2-4s of latency (debounce + TTFT + generation), causing two issues:

1. **Verbose suggestions** — the model re-derives context from the full transcript every time, producing long responses that take too long to read during a live call
2. **Stale suggestions** — by the time a suggestion is generated and read, the conversation has moved on, making the nudge irrelevant

**Target:** ~200ms from silence to first visible token (100ms budget after ElevenLabs' ~200ms transcription latency). Only achievable if the suggestion is pre-computed before the pause.

## Design Overview

Split Severus into two continuously-running phases that operate *while the other person is still talking*:

```
TabAudio streaming in (other person talking)
       |
       v
  +-----------+     memo (~100-150 tokens)     +------------+
  |  Listener |  -----------------------------> |  Composer  |
  |  (Haiku)  |   triggers on meaningful delta  |  (Sonnet)  |
  +-----------+                                 +------------+
       |                                              |
   continuous                                   speculative
   ~300ms/call                                  buffered suggestion
       |                                              |
       v                                              v
  Structured memo                              Suggestion Buffer
  (intent, objection,                          (latest completed
   facts, direction)                            1-2 sentence nudge)
                                                      |
                        PROSPECT PERSON STOPS  <---------+
                               |
                         Freshness check (~5-10ms)
                               |
                       +-------+-------+
                       |               |
                    FRESH           PARTIALLY STALE
                       |               |
                  Display          Display buffered (dimmed)
                  instantly        + fire refinement call
                  (~0ms)           (~400-600ms to replace)
```

## Phase 1 — The Listener

### Purpose
Continuously analyze the conversation + incoming TabAudio partial text to maintain a structured understanding of what's happening. This is the "thinking" phase — cheap, fast, always running.

### Model
Claude Haiku (`claude-haiku-4-5-20251001`) — optimized for speed and cost. Defined as `LISTENER_MODEL` in `config.py`.

### Trigger Logic
The Listener fires when **meaningful new content** arrives from TabAudio, not on every partial. Trigger conditions:

- **Word-count delta:** >= 8 new words since last Listener call
- **Time-based floor:** at least 2s since last Listener call (prevents spam during rapid speech)
- **Time-based ceiling:** no more than 5s without a Listener call if any new words arrived (prevents staleness during slow speech)

### Input
```
System: You are a conversation analyst for a live sales call in the {industry} industry.
        Analyze the PROSPECT person's speech and produce a structured memo.

User:   FULL CONVERSATION SO FAR:
        {transcript_log}

        PARTIAL (PROSPECT person, still speaking):
        {partial_tab_text}
```

### Output — Structured Memo (~100-150 tokens)
```json
{
  "intent": "asking about pricing for enterprise tier",
  "objection": "concerned about implementation timeline",
  "key_facts": ["mentioned 500-seat deployment", "current vendor is Salesforce"],
  "direction": "building toward a pricing objection",
  "confidence": 0.8
}
```

The memo is stored in memory and passed to the Composer. It is NOT sent to the user.

### Cost Estimate
- ~500 input tokens + ~120 output tokens per call
- At one call per ~3-5s during active PROSPECT speech: ~12-20 calls per minute
- Haiku pricing makes this negligible (~$0.01-0.02/min)

## Phase 2 — The Composer

### Purpose
Generate the actual suggestion the user will see. Uses the Listener's memo as a head start so it doesn't need to re-derive context from scratch.

### Model
Claude Sonnet (`claude-sonnet-4-20250514`) — quality matters here since this is what the user reads.

### Trigger Logic
The Composer fires **speculatively** each time a new Listener memo arrives:

1. New Listener memo arrives
2. If a Composer call is in-flight:
   - Compare new memo's `direction` + `intent` with the memo that triggered the in-flight call
   - If substantially different: cancel in-flight, start new Composer call
   - If similar: let in-flight complete (its output is still likely valid)
3. Start new Composer call with latest memo
4. On completion: store result in the **Suggestion Buffer**

### Input
```
System: You are a teleprompter for {user_speaker} during a live sales call
        in the {industry} industry.

        CONVERSATION ANALYSIS (current state):
        - Intent: {memo.intent}
        - Objection: {memo.objection}
        - Key facts: {memo.key_facts}
        - Direction: {memo.direction}

        Output exactly what {user_speaker} should say next.
        1-2 sentences max. Short, punchy. No meta-commentary.

User:   CONVERSATION SO FAR:
        {transcript_log}
```

### Output
1-2 sentences, stored in the Suggestion Buffer. The buffer always holds only the most recent completed suggestion.

### Cost Estimate
- ~600 input tokens + ~50-80 output tokens per call
- Fires per Listener memo: ~12-20 calls per minute
- Many will be cancelled before completion (new memo invalidates)
- Effective completed calls: ~4-8 per minute
- Sonnet pricing: ~$0.05-0.10/min

## Suggestion Buffer

A simple in-memory structure:

```python
@dataclass
class SuggestionBuffer:
    text: str                    # the suggestion
    memo_snapshot: dict          # the Listener memo it was based on
    generated_at: float          # timestamp
    transcript_hash: str         # hash of transcript at generation time
```

### Freshness Check (on pause)
When the other person stops talking and ElevenLabs delivers the final chunk:

1. Compute `current_hash = hashlib.md5(transcript_text.encode()).hexdigest()`
2. Compare `buffer.transcript_hash == current_hash` (exact match = nothing new since generation)
3. If hashes differ, run a lightweight Haiku call to compare `buffer.memo_snapshot` against the new final transcript — ask: "Did the intent or direction change? Reply SAME or CHANGED."
4. Classify:
   - **FRESH** (hash matches OR Haiku says SAME with no new facts): display immediately
   - **PARTIALLY_STALE** (Haiku says SAME but new words arrived after buffer generation): display dimmed, fire refinement with the delta
   - **STALE** (Haiku says CHANGED): discard buffer, fire fresh Composer call (fallback, ~600-800ms)

### Staleness Handling for Displayed Suggestions
When a suggestion is already visible and new TabAudio arrives (the other person starts talking again):

- Dim/fade the current suggestion visually (reduce opacity, add "outdated" indicator)
- Do NOT remove it — the user may still find it useful
- The Listener + Composer pipeline is already running on the new content
- When a new suggestion is ready, replace the dimmed one

## Timing Budget

| Stage | When                              | Latency | Critical Path? |
|---|-----------------------------------|---|---|
| Listener (Haiku) | Continuous during PROSPECT speech | ~300ms/call | No |
| Composer (Sonnet) | Speculative, per memo             | ~600-800ms total | No |
| ElevenLabs final chunk | After silence                     | ~200ms | Yes |
| Freshness check | After final chunk                 | ~5-10ms | Yes |
| Display buffered suggestion | After check                       | ~0ms | Yes |
| Refinement (if needed) | After display                     | ~400-600ms | No (non-blocking) |

**Best case:** 200ms (ElevenLabs) + 10ms (freshness) = **~210ms** to first token
**Worst case (buffer miss):** 200ms + 500-800ms (cold Sonnet) = **~700-1000ms**

## Integration with Existing Architecture

### WhispererAgent Changes
The current `WhispererAgent` in `server/whisperer.py` becomes the orchestrator for both phases. Key changes:

- **Listener loop:** New async task that watches for TabAudio partials from the Collector and triggers Listener calls on the cadence described above
- **Composer loop:** New async task triggered by Listener memo updates, manages speculative generation and buffer
- **Existing debounce logic:** Repurposed — instead of triggering generation, it now triggers the freshness check + buffer display
- **Cancellation on mic (YOU) speech:** Existing behavior preserved — if YOU start talking, cancel any in-flight Composer and clear the buffer

### WebSocket Protocol Changes
New message types:

```json
{"type": "suggestion", "text": "...", "is_final": true, "freshness": "fresh"}
{"type": "suggestion", "text": "...", "is_final": true, "freshness": "partial", "replacing": true}
{"type": "suggestion_dim"}
```

### Extension (popup.js) Changes

**Toast CSS state machine:**

| State | CSS class | Opacity | Trigger |
|---|---|---|---|
| Fresh | `.toast.visible` | 1.0 | `freshness: "fresh"` message |
| Partial | `.toast.visible.dimmed` | 0.5 | `freshness: "partial"` message |
| Dimmed (stale) | `.toast.visible.dimmed` | 0.5, grey text | `suggestion_dim` message |
| Replacing | `.toast.visible.replacing` | crossfade 300ms | `replacing: true` — fade out dimmed, fade in new |

- `handleSuggestion` gains a switch on `msg.freshness` to apply the correct CSS class
- New `handleSuggestionDim` handler: adds `.dimmed` class to existing toast (CSS transition: `opacity 0.3s ease`)
- `replacing: true` triggers a crossfade: current toast gets `.fading` (300ms), new toast created with `.visible` simultaneously
- The existing `resetToast` path (on `is_start`) is preserved for the legacy/fallback flow

## Severus CLI Agent (`agents/severus/`)

The CLI agent (`severus.py`) gets the same two-phase architecture, adapted for file-based I/O:

- Listener reads `transcript.txt` on the same trigger cadence
- Composer writes to suggestion buffer in memory
- On detected new content, runs freshness check and writes to `suggestions.txt`
- Terminal output marks stale suggestions with a visual indicator

## Edge Cases

1. **Rapid topic pivots:** Other person changes direction mid-sentence. Listener detects via low confidence + changed intent, triggers Composer cancel + restart. Buffer miss — falls back to ~700ms.

2. **Long silence (>10s):** No new TabAudio. Listener stops firing. Buffer holds last suggestion. On next speech, Listener resumes.

3. **Rate limiting:** If Haiku rate-limits the Listener, increase trigger interval (degrade gracefully from 3s to 5s to 10s). Composer continues with last available memo.

4. **YOU start talking while suggestion is generating:** Cancel Composer, clear buffer. You've already decided what to say.

5. **Very short PROSPECT utterances (< 8 words):** Listener doesn't fire (below word-count delta). The debounce timer still fires, finds an empty buffer, and falls back to a **direct Composer call** — a single Sonnet generation using the full transcript (no memo). This is the same as today's behavior and is handled by a conditional in the debounce handler: `if buffer is empty: fire direct Composer call; else: freshness check`. Latency for this path: ~700-1000ms (acceptable since short utterances are low-stakes).

## Success Criteria

- **P0:** First token visible within 300ms of other person stopping (buffer hit rate > 70%)
- **P0:** Suggestions are 1-2 sentences max, never paragraphs
- **P1:** Stale suggestions are visually dimmed, not removed
- **P1:** Cost stays under $0.15/min during active conversation
- **P2:** Buffer hit rate > 85% in typical sales call patterns
