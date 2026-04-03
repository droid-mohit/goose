# Predictive Severus Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the reactive debounce-then-generate pipeline in WhispererAgent with a two-phase Listener (Haiku) + Composer (Sonnet) architecture that pre-generates suggestions while the prospect is still talking, achieving ~210ms time-to-first-token on buffer hit.

**Architecture:** Phase 1 (Listener) runs Haiku continuously on TabAudio partials to produce structured memos. Phase 2 (Composer) speculatively generates suggestions from those memos into a buffer. On prospect pause, the buffer is checked for freshness and displayed instantly (hit) or with a short refinement delay (partial miss). The extension toast UI gains freshness-aware styling (dimmed/replacing states).

**Tech Stack:** Python 3.11, anthropic SDK (async), asyncio, pytest, Chrome Extension (MV3), WebSocket (JSON protocol)

**Spec:** `agents/severus/docs/specs/2026-03-17-predictive-severus-design.md`

---

## File Structure

### New files
- `server/listener.py` — Listener class: trigger logic, Haiku API call, memo dataclass
- `server/composer.py` — Composer class: speculative generation, SuggestionBuffer dataclass, freshness check
- `tests/test_listener.py` — Tests for Listener trigger logic and memo parsing
- `tests/test_composer.py` — Tests for Composer buffer management and freshness check

### Modified files
- `server/config.py` — Add `LISTENER_MODEL`, `LISTENER_WORD_DELTA`, `LISTENER_TIME_FLOOR`, `LISTENER_TIME_CEILING`
- `server/collector.py` — Expose partial transcript state for Listener consumption
- `server/whisperer.py` — Orchestrate Listener + Composer loops, repurpose debounce to freshness check
- `extension/popup.js` — Handle `freshness` field, `suggestion_dim`, and `replacing` crossfade
- `extension/popup.css` — Add `.toast.dimmed` and `.toast.replacing` styles
- `tests/test_whisperer.py` — Update tests for new orchestration flow

---

## Chunk 1: Shared Data Structures and Config

### Task 1: Add config constants for Listener

**Files:**
- Modify: `server/config.py`

- [ ] **Step 1: Add Listener config constants**

```python
# Add after existing constants in server/config.py
LISTENER_MODEL = "claude-haiku-4-5-20251001"
LISTENER_WORD_DELTA = 8          # min new words before Listener fires
LISTENER_TIME_FLOOR = 2.0        # min seconds between Listener calls
LISTENER_TIME_CEILING = 5.0      # max seconds before forced Listener call
```

- [ ] **Step 2: Commit**

```bash
git add server/config.py
git commit -m "feat: add Listener config constants for predictive pipeline"
```

### Task 2: Create Memo and SuggestionBuffer dataclasses

**Files:**
- Create: `server/models.py`
- Create: `tests/test_models.py`

- [ ] **Step 1: Write failing tests for Memo and SuggestionBuffer**

```python
# tests/test_models.py
import time
from server.models import Memo, SuggestionBuffer


def test_memo_creation():
    memo = Memo(
        intent="asking about pricing",
        objection="concerned about timeline",
        key_facts=["500-seat deployment"],
        direction="building toward pricing objection",
        confidence=0.8,
    )
    assert memo.intent == "asking about pricing"
    assert memo.confidence == 0.8
    assert len(memo.key_facts) == 1


def test_memo_differs_from_detects_direction_change():
    memo_a = Memo(
        intent="asking about pricing",
        objection="",
        key_facts=[],
        direction="pricing objection",
        confidence=0.8,
    )
    memo_b = Memo(
        intent="asking about integrations",
        objection="",
        key_facts=[],
        direction="technical deep-dive",
        confidence=0.7,
    )
    assert memo_a.differs_from(memo_b) is True


def test_memo_differs_from_same_direction():
    memo_a = Memo(
        intent="asking about pricing",
        objection="",
        key_facts=[],
        direction="pricing objection",
        confidence=0.8,
    )
    memo_b = Memo(
        intent="asking about pricing",
        objection="",
        key_facts=["mentioned 500 seats"],
        direction="pricing objection",
        confidence=0.85,
    )
    assert memo_a.differs_from(memo_b) is False


def test_suggestion_buffer_creation():
    memo = Memo(
        intent="pricing",
        objection="",
        key_facts=[],
        direction="pricing",
        confidence=0.8,
    )
    buf = SuggestionBuffer(
        text="We offer flexible pricing tiers.",
        memo_snapshot=memo,
        generated_at=time.time(),
        transcript_hash="abc123",
    )
    assert buf.text == "We offer flexible pricing tiers."
    assert buf.transcript_hash == "abc123"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv/bin/python -m pytest tests/test_models.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'server.models'`

- [ ] **Step 3: Implement Memo and SuggestionBuffer**

```python
# server/models.py
import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Memo:
    """Structured analysis from the Listener phase."""
    intent: str
    objection: str
    key_facts: list[str]
    direction: str
    confidence: float

    def differs_from(self, other: Optional["Memo"]) -> bool:
        """True if intent or direction have changed substantially."""
        if other is None:
            return True
        return self.intent != other.intent or self.direction != other.direction


@dataclass
class SuggestionBuffer:
    """Holds the latest pre-generated suggestion."""
    text: str
    memo_snapshot: Memo
    generated_at: float
    transcript_hash: str
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `venv/bin/python -m pytest tests/test_models.py -v`
Expected: All 4 tests PASS

- [ ] **Step 5: Commit**

```bash
git add server/models.py tests/test_models.py
git commit -m "feat: add Memo and SuggestionBuffer dataclasses"
```

---

## Chunk 2: The Listener

### Task 3: Implement Listener trigger logic

**Files:**
- Create: `server/listener.py`
- Create: `tests/test_listener.py`

The Listener has two responsibilities: (a) deciding when to fire based on word-count delta and time cadence, and (b) calling Haiku to produce a Memo. We test them separately.

- [ ] **Step 1: Write failing tests for trigger logic**

```python
# tests/test_listener.py
import asyncio
import json
import time
from unittest.mock import AsyncMock, patch, MagicMock

import pytest

from server.listener import Listener
from server.models import Memo


def _make_listener(**overrides):
    defaults = dict(
        model="claude-haiku-4-5-20251001",
        industry="RCM Healthcare",
        word_delta=8,
        time_floor=2.0,
        time_ceiling=5.0,
    )
    defaults.update(overrides)
    return Listener(**defaults)


def test_should_fire_true_when_enough_new_words():
    listener = _make_listener(word_delta=8)
    listener._last_fire_time = time.time() - 3.0  # past time_floor
    listener._last_word_count = 0
    assert listener.should_fire(word_count=10) is True


def test_should_fire_false_below_word_delta():
    listener = _make_listener(word_delta=8)
    listener._last_fire_time = time.time() - 3.0
    listener._last_word_count = 5
    assert listener.should_fire(word_count=10) is False  # only 5 new words


def test_should_fire_false_within_time_floor():
    listener = _make_listener(word_delta=8, time_floor=2.0)
    listener._last_fire_time = time.time() - 0.5  # within floor
    listener._last_word_count = 0
    assert listener.should_fire(word_count=20) is False


def test_should_fire_true_at_time_ceiling():
    listener = _make_listener(word_delta=8, time_ceiling=5.0)
    listener._last_fire_time = time.time() - 6.0  # past ceiling
    listener._last_word_count = 10
    # Only 2 new words (below delta), but ceiling forces fire
    assert listener.should_fire(word_count=12) is True


def test_should_fire_false_at_ceiling_with_no_new_words():
    listener = _make_listener(word_delta=8, time_ceiling=5.0)
    listener._last_fire_time = time.time() - 6.0
    listener._last_word_count = 10
    assert listener.should_fire(word_count=10) is False  # zero new words
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv/bin/python -m pytest tests/test_listener.py -v -k "should_fire"`
Expected: FAIL — `ModuleNotFoundError: No module named 'server.listener'`

- [ ] **Step 3: Implement Listener class with trigger logic**

```python
# server/listener.py
import hashlib
import json
import logging
import time
from typing import Optional

import anthropic

from server.models import Memo

logger = logging.getLogger(__name__)

LISTENER_SYSTEM_PROMPT = """You are a conversation analyst for a live sales call in the {industry} industry.
Analyze the PROSPECT person's speech and produce a structured JSON memo.

Respond with ONLY valid JSON in this exact format:
{{"intent": "...", "objection": "...", "key_facts": ["..."], "direction": "...", "confidence": 0.0}}

- intent: what the prospect is asking about or trying to accomplish
- objection: any concern or pushback they're raising (empty string if none)
- key_facts: specific numbers, names, or details they mentioned (empty list if none)
- direction: where this conversation is heading (1 short phrase)
- confidence: 0.0-1.0 how confident you are in this analysis"""


class Listener:
    """Phase 1: Continuously analyzes conversation + partial TabAudio
    to produce structured Memos for the Composer."""

    def __init__(
        self,
        model: str,
        industry: str,
        word_delta: int,
        time_floor: float,
        time_ceiling: float,
    ):
        self.model = model
        self.industry = industry
        self.word_delta = word_delta
        self.time_floor = time_floor
        self.time_ceiling = time_ceiling
        self.client = anthropic.AsyncAnthropic()  # reads ANTHROPIC_API_KEY from env
        self._last_fire_time: float = 0.0
        self._last_word_count: int = 0
        self.latest_memo: Optional[Memo] = None

    def should_fire(self, word_count: int) -> bool:
        """Determine if the Listener should fire based on trigger conditions."""
        now = time.time()
        elapsed = now - self._last_fire_time
        new_words = word_count - self._last_word_count

        if new_words <= 0:
            return False

        # Time floor: don't fire too frequently
        if elapsed < self.time_floor:
            return False

        # Word delta met: fire
        if new_words >= self.word_delta:
            return True

        # Time ceiling: force fire if any new words and enough time passed
        if elapsed >= self.time_ceiling:
            return True

        return False

    def mark_fired(self, word_count: int) -> None:
        """Snapshot the word count after should_fire() returned True.
        Called by the orchestrator so _last_word_count stays in sync
        with collector.tab_word_count."""
        self._last_word_count = word_count

    async def analyze(self, transcript_text: str, partial_tab_text: str) -> Optional[Memo]:
        """Call Haiku to produce a structured Memo from the conversation state."""
        system = LISTENER_SYSTEM_PROMPT.format(industry=self.industry)
        user_content = f"FULL CONVERSATION SO FAR:\n{transcript_text}"
        if partial_tab_text:
            user_content += f"\n\nPARTIAL (PROSPECT person, still speaking):\n{partial_tab_text}"

        try:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=200,
                system=system,
                messages=[{"role": "user", "content": user_content}],
            )
            text = response.content[0].text
            data = json.loads(text)
            memo = Memo(
                intent=data.get("intent", ""),
                objection=data.get("objection", ""),
                key_facts=data.get("key_facts", []),
                direction=data.get("direction", ""),
                confidence=data.get("confidence", 0.0),
            )
            self._last_fire_time = time.time()
            # Note: _last_word_count is updated by mark_fired(), called from
            # the orchestrator after should_fire() returns True.
            self.latest_memo = memo
            return memo

        except (json.JSONDecodeError, KeyError, IndexError) as e:
            logger.warning(f"Listener memo parse error: {e}")
            return self.latest_memo
        except anthropic.RateLimitError:
            logger.warning("Listener rate limited, skipping")
            return self.latest_memo
        except anthropic.APIError as e:
            logger.warning(f"Listener API error: {e}")
            return self.latest_memo

    @staticmethod
    def transcript_hash(text: str) -> str:
        """Compute MD5 hash of transcript text for freshness comparison."""
        return hashlib.md5(text.encode()).hexdigest()
```

- [ ] **Step 4: Run trigger logic tests to verify they pass**

Run: `venv/bin/python -m pytest tests/test_listener.py -v -k "should_fire"`
Expected: All 5 tests PASS

- [ ] **Step 5: Commit**

```bash
git add server/listener.py tests/test_listener.py
git commit -m "feat: add Listener with trigger logic and Haiku analysis"
```

### Task 4: Test Listener.analyze() with mocked API

**Files:**
- Modify: `tests/test_listener.py`

- [ ] **Step 1: Add tests for analyze()**

Append to `tests/test_listener.py`:

```python
@pytest.mark.asyncio
async def test_analyze_returns_memo_from_haiku():
    listener = _make_listener()
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text=json.dumps({
        "intent": "asking about pricing",
        "objection": "timeline concern",
        "key_facts": ["500 seats"],
        "direction": "pricing objection",
        "confidence": 0.85,
    }))]

    with patch.object(listener.client.messages, "create", new_callable=AsyncMock, return_value=mock_response):
        memo = await listener.analyze("YOU: Hi\nOTHER: What's the price?", "for the enterprise")

    assert memo is not None
    assert memo.intent == "asking about pricing"
    assert memo.confidence == 0.85
    assert listener.latest_memo is memo


@pytest.mark.asyncio
async def test_analyze_returns_last_memo_on_parse_error():
    listener = _make_listener()
    existing_memo = Memo(
        intent="old", objection="", key_facts=[], direction="old", confidence=0.5
    )
    listener.latest_memo = existing_memo

    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="not valid json")]

    with patch.object(listener.client.messages, "create", new_callable=AsyncMock, return_value=mock_response):
        memo = await listener.analyze("transcript", "partial")

    assert memo is existing_memo


@pytest.mark.asyncio
async def test_analyze_returns_last_memo_on_rate_limit():
    listener = _make_listener()
    existing_memo = Memo(
        intent="old", objection="", key_facts=[], direction="old", confidence=0.5
    )
    listener.latest_memo = existing_memo

    with patch.object(
        listener.client.messages, "create",
        new_callable=AsyncMock,
        side_effect=anthropic.RateLimitError(
            message="rate limited",
            response=MagicMock(status_code=429, headers={}, request=MagicMock()),
            body=None,
        ),
    ):
        memo = await listener.analyze("transcript", "partial")

    assert memo is existing_memo


def test_transcript_hash():
    h1 = Listener.transcript_hash("hello world")
    h2 = Listener.transcript_hash("hello world")
    h3 = Listener.transcript_hash("hello world!")
    assert h1 == h2
    assert h1 != h3
```

- [ ] **Step 2: Run tests**

Run: `venv/bin/python -m pytest tests/test_listener.py -v`
Expected: All 9 tests PASS

- [ ] **Step 3: Commit**

```bash
git add tests/test_listener.py
git commit -m "test: add Listener.analyze() tests with mocked Haiku API"
```

---

## Chunk 3: The Composer

### Task 5: Implement Composer with buffer management

**Files:**
- Create: `server/composer.py`
- Create: `tests/test_composer.py`

- [ ] **Step 1: Write failing tests for Composer**

```python
# tests/test_composer.py
import asyncio
import json
import time
from unittest.mock import AsyncMock, patch, MagicMock

import anthropic
import pytest

from server.composer import Composer
from server.models import Memo, SuggestionBuffer


def _make_memo(**overrides):
    defaults = dict(
        intent="asking about pricing",
        objection="",
        key_facts=[],
        direction="pricing objection",
        confidence=0.8,
    )
    defaults.update(overrides)
    return Memo(**defaults)


def _make_composer(**overrides):
    defaults = dict(
        model="claude-sonnet-4-20250514",
        user_speaker="Mohit",
        industry="RCM Healthcare",
    )
    defaults.update(overrides)
    return Composer(**defaults)


@pytest.mark.asyncio
async def test_generate_stores_in_buffer():
    composer = _make_composer()
    memo = _make_memo()

    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="We offer flexible tiers.")]

    with patch.object(composer.client.messages, "create", new_callable=AsyncMock, return_value=mock_response):
        await composer.generate(memo, "YOU: Hi\nOTHER: Price?", "abc123")

    assert composer.buffer is not None
    assert composer.buffer.text == "We offer flexible tiers."
    assert composer.buffer.transcript_hash == "abc123"
    assert composer.buffer.memo_snapshot is memo


@pytest.mark.asyncio
async def test_generate_clears_buffer_on_api_error():
    composer = _make_composer()
    memo = _make_memo()
    # Pre-populate buffer
    composer.buffer = SuggestionBuffer(
        text="old", memo_snapshot=memo, generated_at=time.time(), transcript_hash="old"
    )

    with patch.object(
        composer.client.messages, "create",
        new_callable=AsyncMock,
        side_effect=anthropic.APIError(
            message="error",
            request=MagicMock(),
            body=None,
        ),
    ):
        await composer.generate(memo, "transcript", "hash")

    # Buffer should retain old value (don't clear on error)
    assert composer.buffer.text == "old"


def test_check_freshness_fresh_when_hash_matches():
    composer = _make_composer()
    memo = _make_memo()
    composer.buffer = SuggestionBuffer(
        text="suggestion",
        memo_snapshot=memo,
        generated_at=time.time(),
        transcript_hash="abc123",
    )
    result = composer.check_freshness("abc123")
    assert result == "fresh"


def test_check_freshness_returns_none_when_buffer_empty():
    composer = _make_composer()
    result = composer.check_freshness("abc123")
    assert result is None


def test_check_freshness_partial_when_hash_differs_direction_same():
    composer = _make_composer()
    memo = _make_memo(direction="pricing objection")
    composer.buffer = SuggestionBuffer(
        text="suggestion",
        memo_snapshot=memo,
        generated_at=time.time(),
        transcript_hash="abc123",
    )
    # Different hash but we pass latest_memo with same direction
    composer._latest_listener_memo = _make_memo(direction="pricing objection")
    result = composer.check_freshness("different_hash")
    assert result == "partial"


def test_check_freshness_stale_when_direction_changed():
    composer = _make_composer()
    memo = _make_memo(direction="pricing objection")
    composer.buffer = SuggestionBuffer(
        text="suggestion",
        memo_snapshot=memo,
        generated_at=time.time(),
        transcript_hash="abc123",
    )
    composer._latest_listener_memo = _make_memo(direction="technical deep-dive")
    result = composer.check_freshness("different_hash")
    assert result == "stale"


def test_clear_buffer():
    composer = _make_composer()
    memo = _make_memo()
    composer.buffer = SuggestionBuffer(
        text="suggestion", memo_snapshot=memo, generated_at=time.time(), transcript_hash="x"
    )
    composer.clear_buffer()
    assert composer.buffer is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv/bin/python -m pytest tests/test_composer.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'server.composer'`

- [ ] **Step 3: Implement Composer**

```python
# server/composer.py
import logging
import time
from typing import Optional

import anthropic

from server.models import Memo, SuggestionBuffer

logger = logging.getLogger(__name__)

COMPOSER_SYSTEM_PROMPT = """You are a teleprompter for {user_speaker} during a live sales call in the {industry} industry.

CONVERSATION ANALYSIS (current state):
- Intent: {intent}
- Objection: {objection}
- Key facts: {key_facts}
- Direction: {direction}

Output exactly what {user_speaker} should say next.
1-2 sentences max. Short, punchy. No meta-commentary."""


class Composer:
    """Phase 2: Speculatively generates suggestions from Listener memos
    and manages the SuggestionBuffer."""

    def __init__(
        self,
        model: str,
        user_speaker: str,
        industry: str,
    ):
        self.model = model
        self.user_speaker = user_speaker
        self.industry = industry
        self.client = anthropic.AsyncAnthropic()  # reads ANTHROPIC_API_KEY from env
        self.buffer: Optional[SuggestionBuffer] = None
        self._latest_listener_memo: Optional[Memo] = None

    async def generate(self, memo: Memo, transcript_text: str, transcript_hash: str) -> None:
        """Generate a suggestion from a Listener memo and store in buffer."""
        system = COMPOSER_SYSTEM_PROMPT.format(
            user_speaker=self.user_speaker,
            industry=self.industry,
            intent=memo.intent,
            objection=memo.objection,
            key_facts=", ".join(memo.key_facts) if memo.key_facts else "none",
            direction=memo.direction,
        )

        try:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=150,
                system=system,
                messages=[{"role": "user", "content": transcript_text}],
            )
            text = response.content[0].text
            self.buffer = SuggestionBuffer(
                text=text,
                memo_snapshot=memo,
                generated_at=time.time(),
                transcript_hash=transcript_hash,
            )
            logger.info(f"Composer buffered: {text[:60]}...")

        except anthropic.RateLimitError:
            logger.warning("Composer rate limited")
        except anthropic.APIError as e:
            logger.warning(f"Composer API error: {e}")
        except Exception as e:
            logger.error(f"Composer generation failed: {e}")

    def update_listener_memo(self, memo: Memo) -> None:
        """Track the latest Listener memo for freshness comparison."""
        self._latest_listener_memo = memo

    def check_freshness(self, current_transcript_hash: str) -> Optional[str]:
        """Check buffer freshness against current transcript state.
        Returns 'fresh', 'partial', 'stale', or None if buffer is empty.

        Note: The spec calls for a Haiku confirmation call when hashes differ.
        This implementation uses local Memo.differs_from() as a v1 simplification.
        TODO: Add Haiku confirmation call for ambiguous cases in a follow-up task."""
        if self.buffer is None:
            return None

        # Exact hash match — nothing changed since generation
        if self.buffer.transcript_hash == current_transcript_hash:
            return "fresh"

        # Hash differs — check if direction changed via latest Listener memo
        if self._latest_listener_memo is not None:
            if self.buffer.memo_snapshot.differs_from(self._latest_listener_memo):
                return "stale"

        # Hash differs but direction is the same — partially stale
        return "partial"

    def clear_buffer(self) -> None:
        """Clear the suggestion buffer (e.g., when user starts talking)."""
        self.buffer = None
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `venv/bin/python -m pytest tests/test_composer.py -v`
Expected: All 7 tests PASS

- [ ] **Step 5: Commit**

```bash
git add server/composer.py tests/test_composer.py
git commit -m "feat: add Composer with buffer management and freshness check"
```

---

## Chunk 4: Collector Partial Transcript Support

### Task 6: Expose partial transcript state from Collector

**Files:**
- Modify: `server/collector.py`
- Modify (or create): `tests/test_collector.py`

The Listener needs access to partial (non-final) TabAudio text. Currently the Collector only stores finals in `transcript_log`. We add a `partial_tab_text` field that tracks the latest non-final tab transcription.

- [ ] **Step 1: Write failing test**

```python
# tests/test_collector.py
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from server.collector import Collector


@pytest.mark.asyncio
async def test_partial_tab_text_updated_on_non_final():
    ws = AsyncMock()
    collector = Collector(ws)
    await collector.on_transcription("tab", "hello wor", is_final=False)
    assert collector.partial_tab_text == "hello wor"


@pytest.mark.asyncio
async def test_partial_tab_text_cleared_on_final():
    ws = AsyncMock()
    collector = Collector(ws)
    collector.partial_tab_text = "hello wor"
    await collector.on_transcription("tab", "hello world", is_final=True)
    assert collector.partial_tab_text == ""


@pytest.mark.asyncio
async def test_partial_tab_text_ignores_mic():
    ws = AsyncMock()
    collector = Collector(ws)
    await collector.on_transcription("mic", "my voice", is_final=False)
    assert collector.partial_tab_text == ""


@pytest.mark.asyncio
async def test_tab_word_count_increments_on_final():
    ws = AsyncMock()
    collector = Collector(ws)
    await collector.on_transcription("tab", "hello world how are you", is_final=True)
    assert collector.tab_word_count == 5


@pytest.mark.asyncio
async def test_tab_word_count_accumulates():
    ws = AsyncMock()
    collector = Collector(ws)
    await collector.on_transcription("tab", "hello world", is_final=True)
    await collector.on_transcription("tab", "how are you doing today", is_final=True)
    assert collector.tab_word_count == 7
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv/bin/python -m pytest tests/test_collector.py -v`
Expected: FAIL — `AttributeError: 'Collector' object has no attribute 'partial_tab_text'`

- [ ] **Step 3: Modify Collector to track partial tab text and word count**

In `server/collector.py`, add to `__init__`:

```python
self.partial_tab_text: str = ""
self.tab_word_count: int = 0
```

In `on_transcription`, add before the existing `if is_final:` block:

```python
# Track partial tab text for Listener
if source == "tab":
    if is_final:
        self.partial_tab_text = ""
        self.tab_word_count += len(text.split())
    else:
        self.partial_tab_text = text
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `venv/bin/python -m pytest tests/test_collector.py -v`
Expected: All 5 tests PASS

- [ ] **Step 5: Commit**

```bash
git add server/collector.py tests/test_collector.py
git commit -m "feat: expose partial tab text and word count from Collector"
```

---

## Chunk 5: WhispererAgent Orchestration

### Task 7: Refactor WhispererAgent to orchestrate Listener + Composer

**Files:**
- Modify: `server/whisperer.py`
- Modify: `tests/test_whisperer.py`

This is the largest task. The WhispererAgent's `run()` method gains two new async tasks (Listener loop and Composer loop). The existing debounce is repurposed to trigger freshness check + buffer display instead of generation.

- [ ] **Step 1: Write failing tests for new orchestration**

Add to `tests/test_whisperer.py`:

```python
from server.models import Memo, SuggestionBuffer


def _make_predictive_agent(debounce_interval=0.1):
    """Helper to create a WhispererAgent with Listener + Composer for testing."""
    queue = asyncio.Queue()
    ws = AsyncMock()
    collector = MagicMock()
    collector.transcript_log = []
    collector.partial_tab_text = ""
    collector.tab_word_count = 0
    return WhispererAgent(
        queue=queue,
        websocket=ws,
        collector=collector,
        api_key="test-key",
        model="claude-sonnet-4-20250514",
        debounce_interval=debounce_interval,
        user_speaker="Mohit",
        industry="RCM Healthcare",
    ), queue, ws, collector


@pytest.mark.asyncio
async def test_debounce_displays_buffer_when_fresh():
    """When buffer is fresh and debounce fires, display immediately."""
    agent, queue, ws, collector = _make_predictive_agent()
    collector.transcript_log = [
        {"source": "tab", "text": "What's the pricing?", "timestamp": 1.0},
    ]

    # Pre-populate composer buffer. Hash must match what format_transcript
    # produces from collector.transcript_log so the freshness check returns "fresh".
    transcript_text = format_transcript(collector.transcript_log, "Mohit")
    memo = Memo(
        intent="pricing", objection="", key_facts=[], direction="pricing", confidence=0.8
    )
    agent.composer.buffer = SuggestionBuffer(
        text="Our enterprise tier starts at $50k.",
        memo_snapshot=memo,
        generated_at=time.time(),
        transcript_hash=agent.listener.transcript_hash(transcript_text),
    )

    task = asyncio.create_task(agent.run())
    await queue.put({"source": "tab", "text": "What's the pricing?"})
    await asyncio.sleep(0.3)

    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    # Should have sent a suggestion with freshness field
    sent_msgs = [json.loads(call[0][0]) for call in ws.send.call_args_list]
    suggestion_msgs = [m for m in sent_msgs if m.get("type") == "suggestion" and m.get("is_final")]
    assert len(suggestion_msgs) >= 1
    assert suggestion_msgs[0]["freshness"] in ("fresh", "partial")


@pytest.mark.asyncio
async def test_mic_clears_composer_buffer():
    """When user speaks, composer buffer should be cleared."""
    agent, queue, ws, collector = _make_predictive_agent()
    memo = Memo(
        intent="pricing", objection="", key_facts=[], direction="pricing", confidence=0.8
    )
    agent.composer.buffer = SuggestionBuffer(
        text="old suggestion", memo_snapshot=memo, generated_at=time.time(), transcript_hash="x"
    )

    task = asyncio.create_task(agent.run())
    await queue.put({"source": "mic", "text": "let me respond"})
    await asyncio.sleep(0.1)

    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    assert agent.composer.buffer is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv/bin/python -m pytest tests/test_whisperer.py::test_debounce_displays_buffer_when_fresh tests/test_whisperer.py::test_mic_clears_composer_buffer -v`
Expected: FAIL — `AttributeError: 'WhispererAgent' object has no attribute 'composer'`

- [ ] **Step 3: Refactor WhispererAgent**

Replace the content of `server/whisperer.py` with the new orchestration logic. Key changes:

1. `__init__` creates `Listener` and `Composer` instances
2. `run()` spawns a `_listener_loop` async task alongside the existing queue consumer
3. `_on_debounce_fire()` now does freshness check + buffer display instead of calling `_generate_suggestion()`
4. `_generate_suggestion()` becomes the fallback for empty-buffer case
5. `mic` events clear the composer buffer
6. New `_listener_loop()` watches `collector.tab_word_count` and fires Listener on cadence
7. New `_send_buffered_suggestion()` sends buffer contents with freshness field
8. `suggestion_dim` message sent when new tab event arrives while a suggestion is displayed

```python
# server/severus.py
import asyncio
import json
import logging
import time
from typing import Optional

import anthropic

from server.composer import Composer
from server.config import (
    LISTENER_MODEL,
    LISTENER_TIME_CEILING,
    LISTENER_TIME_FLOOR,
    LISTENER_WORD_DELTA,
)
from server.listener import Listener
from server.models import Memo

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a teleprompter for {user_speaker} during a live sales call in the {industry} industry.

Output exactly what {user_speaker} should say next — the exact words, ready to speak aloud.
Keep it to 1-2 sentences max. Short, punchy, high-impact. No filler, no rambling. Every word must earn its place.

Use terminology, objection handling, and value props natural to the {industry} industry.
Speak the language the buyer expects.

No meta-commentary, no instructions, no "you should say". Just the response itself.

If the conversation just started, output a natural greeting or opener.
"""


def format_transcript(transcript_log: list, user_speaker: str) -> str:
    """Convert collector transcript_log entries to labeled text for Claude.
    mic source -> '{user_speaker} (YOU)', tab source -> 'OTHER'."""
    lines = []
    for entry in transcript_log:
        if entry["source"] == "mic":
            label = f"{user_speaker} (YOU)"
        else:
            label = "OTHER"
        lines.append(f"{label}: {entry['text']}")
    return "\n".join(lines)


class WhispererAgent:
    """Async agent that orchestrates Listener + Composer phases and manages
    debounce-to-display pipeline for coaching suggestions."""

    def __init__(
        self,
        queue: asyncio.Queue,
        websocket,
        collector,
        api_key: str,
        model: str,
        debounce_interval: float,
        user_speaker: str,
        industry: str,
    ):
        self.queue = queue
        self.websocket = websocket
        self.collector = collector
        self.model = model
        self.debounce_interval = debounce_interval
        self.user_speaker = user_speaker
        self.industry = industry
        self.client = anthropic.AsyncAnthropic()  # reads ANTHROPIC_API_KEY from env
        self._debounce_handle: Optional[asyncio.TimerHandle] = None
        self._generation_task: Optional[asyncio.Task] = None
        self._composer_task: Optional[asyncio.Task] = None
        self._listener_task: Optional[asyncio.Task] = None
        self._in_flight_memo: Optional[Memo] = None  # memo that started current Composer task
        self._cooldown = 0.0
        self._suggestion_visible = False

        # Phase 1 & 2
        self.listener = Listener(
            model=LISTENER_MODEL,
            industry=industry,
            word_delta=LISTENER_WORD_DELTA,
            time_floor=LISTENER_TIME_FLOOR,
            time_ceiling=LISTENER_TIME_CEILING,
        )
        self.composer = Composer(
            model=model,
            user_speaker=user_speaker,
            industry=industry,
        )

    async def run(self):
        """Main loop: consume queue events, run Listener loop, manage debounce."""
        self._listener_task = asyncio.create_task(self._listener_loop())
        try:
            while True:
                event = await self.queue.get()
                source = event["source"]

                if source == "tab":
                    # PROSPECT spoke — dim any visible suggestion, start/reset debounce
                    if self._suggestion_visible:
                        await self._send_dim()
                    self._cancel_debounce()
                    loop = asyncio.get_running_loop()
                    self._debounce_handle = loop.call_later(
                        self.debounce_interval,
                        lambda: asyncio.ensure_future(self._on_debounce_fire()),
                    )
                elif source == "mic":
                    # YOU spoke — cancel everything, clear buffer
                    self._cancel_debounce()
                    self._cancel_composer()
                    self.composer.clear_buffer()
                    self._suggestion_visible = False

        except asyncio.CancelledError:
            self._cancel_debounce()
            self._cancel_composer()
            if self._listener_task and not self._listener_task.done():
                self._listener_task.cancel()
                try:
                    await self._listener_task
                except asyncio.CancelledError:
                    pass
            if self._generation_task and not self._generation_task.done():
                self._generation_task.cancel()
                try:
                    await self._generation_task
                except asyncio.CancelledError:
                    pass
            raise

    async def _listener_loop(self):
        """Continuously check if Listener should fire based on Collector state."""
        try:
            while True:
                word_count = self.collector.tab_word_count
                if self.listener.should_fire(word_count):
                    self.listener.mark_fired(word_count)
                    transcript_text = format_transcript(
                        self.collector.transcript_log, self.user_speaker
                    )
                    partial = self.collector.partial_tab_text
                    memo = await self.listener.analyze(transcript_text, partial)
                    if memo is not None:
                        self.composer.update_listener_memo(memo)
                        self._trigger_composer(transcript_text)
                await asyncio.sleep(0.5)  # check cadence
        except asyncio.CancelledError:
            raise

    def _trigger_composer(self, transcript_text: str):
        """Trigger speculative Composer generation from latest memo."""
        memo = self.listener.latest_memo
        if memo is None:
            return

        transcript_hash = Listener.transcript_hash(transcript_text)

        # If in-flight Composer is working on a similar memo, let it finish
        if self._composer_task and not self._composer_task.done():
            if self._in_flight_memo and not self._in_flight_memo.differs_from(memo):
                return  # direction/intent unchanged, let current generation complete
            self._cancel_composer()

        self._in_flight_memo = memo
        self._composer_task = asyncio.create_task(
            self.composer.generate(memo, transcript_text, transcript_hash)
        )

    def _cancel_composer(self):
        """Cancel any in-flight Composer task."""
        if self._composer_task and not self._composer_task.done():
            self._composer_task.cancel()

    def _cancel_debounce(self):
        """Cancel any pending debounce timer."""
        if self._debounce_handle is not None:
            self._debounce_handle.cancel()
            self._debounce_handle = None

    async def _on_debounce_fire(self):
        """Called when debounce timer fires. Check buffer freshness and display."""
        transcript_text = format_transcript(
            self.collector.transcript_log, self.user_speaker
        )
        if not transcript_text:
            return

        current_hash = Listener.transcript_hash(transcript_text)
        freshness = self.composer.check_freshness(current_hash)

        if freshness in ("fresh", "partial"):
            await self._send_buffered_suggestion(freshness)
        else:
            # Buffer miss (stale or empty) — fall back to direct generation
            if self._generation_task and not self._generation_task.done():
                self._generation_task.cancel()
                try:
                    await self._generation_task
                except asyncio.CancelledError:
                    pass
            self._generation_task = asyncio.create_task(
                self._generate_suggestion_direct()
            )

    async def _send_buffered_suggestion(self, freshness: str):
        """Send the pre-generated buffer content to the extension."""
        buf = self.composer.buffer
        if buf is None:
            return

        await self.websocket.send(json.dumps({
            "type": "suggestion",
            "text": buf.text,
            "is_final": True,
            "freshness": freshness,
        }))
        self._suggestion_visible = True
        logger.info(f"Buffered suggestion sent ({freshness}): {buf.text[:60]}...")

    async def _send_dim(self):
        """Tell extension to dim the currently visible suggestion."""
        await self.websocket.send(json.dumps({"type": "suggestion_dim"}))
        self._suggestion_visible = False

    async def _generate_suggestion_direct(self):
        """Fallback: direct Sonnet generation (no memo). Same as legacy path."""
        transcript_text = format_transcript(
            self.collector.transcript_log, self.user_speaker
        )
        if not transcript_text:
            return

        if self._cooldown > 0:
            await asyncio.sleep(self._cooldown)

        await self.websocket.send(json.dumps({
            "type": "suggestion",
            "is_start": True,
        }))

        system = SYSTEM_PROMPT.format(
            user_speaker=self.user_speaker, industry=self.industry
        )

        try:
            full_response = ""
            async with self.client.messages.stream(
                model=self.model,
                max_tokens=1024,
                system=system,
                messages=[{"role": "user", "content": transcript_text}],
            ) as stream:
                async for text in stream.text_stream:
                    full_response += text
                    await self.websocket.send(json.dumps({
                        "type": "suggestion",
                        "text": text,
                        "is_final": False,
                    }))

            await self.websocket.send(json.dumps({
                "type": "suggestion",
                "text": full_response,
                "is_final": True,
                "freshness": "fresh",
            }))
            self._suggestion_visible = True
            self._cooldown = 0.0
            logger.info(f"Direct suggestion sent: {full_response[:80]}...")

        except anthropic.RateLimitError:
            self._cooldown = min(max(self._cooldown * 2, 2.0), 30.0)
            logger.warning(f"Rate limited. Cooldown now {self._cooldown}s")
        except anthropic.APIError as e:
            logger.warning(f"Claude API error: {e}")
        except Exception as e:
            logger.error(f"Suggestion generation failed: {e}")
```

- [ ] **Step 4: Run new tests**

Run: `venv/bin/python -m pytest tests/test_whisperer.py::test_debounce_displays_buffer_when_fresh tests/test_whisperer.py::test_mic_clears_composer_buffer -v`
Expected: PASS

- [ ] **Step 5: Run ALL whisperer tests (old + new) to check for regressions**

Run: `venv/bin/python -m pytest tests/test_whisperer.py -v`
Expected: All tests PASS. If old tests fail due to changed interface (e.g., `_generate_suggestion` renamed), update them:
- `test_generate_suggestion_sends_partial_and_final` → test `_generate_suggestion_direct` instead
- `test_generate_suggestion_skips_empty_transcript` → test `_generate_suggestion_direct` instead
- Factory helper `_make_agent` → MUST update to add `collector.partial_tab_text = ""` and `collector.tab_word_count = 0` (required by `_listener_loop`)

- [ ] **Step 6: Fix any failing old tests and run full suite**

Run: `venv/bin/python -m pytest tests/test_whisperer.py -v`
Expected: All tests PASS

- [ ] **Step 7: Commit**

```bash
git add server/severus.py tests/test_whisperer.py
git commit -m "feat: refactor WhispererAgent to orchestrate Listener + Composer pipeline"
```

---

## Chunk 6: Extension Toast Freshness UI

### Task 8: Add dimmed/replacing CSS styles

**Files:**
- Modify: `extension/popup.css`

- [ ] **Step 1: Add toast freshness CSS classes**

Append to `extension/popup.css`:

```css
/* --- Toast freshness states --- */
.toast.dimmed {
  opacity: 0.5;
  transition: opacity 0.3s ease;
}

.toast.dimmed .toast-text {
  color: rgba(235, 200, 150, 0.4);
}

.toast.replacing {
  animation: crossfadeOut 0.3s ease forwards;
}

@keyframes crossfadeOut {
  from { opacity: 0.5; transform: translateY(0); }
  to { opacity: 0; transform: translateY(4px); }
}
```

- [ ] **Step 2: Commit**

```bash
git add extension/popup.css
git commit -m "feat: add toast dimmed and replacing CSS states"
```

### Task 9: Handle freshness and dim messages in popup.js

**Files:**
- Modify: `extension/popup.js`

- [ ] **Step 1: Update WebSocket message handler**

In the `ws.onmessage` handler, add a case for `suggestion_dim`:

```javascript
if (msg.type === "suggestion_dim") {
  handleSuggestionDim();
}
```

- [ ] **Step 2: Update handleSuggestion to use freshness field**

Replace the `showToast` calls in `handleSuggestion` to pass freshness:

```javascript
function handleSuggestion(msg) {
  if (msg.is_start) {
    resetToast();
    return;
  }
  if (!msg.is_final) {
    toastAccumulatedText += msg.text;
    showToast(toastAccumulatedText, false, null);
  } else {
    toastAccumulatedText = msg.text;
    const freshness = msg.freshness || "fresh";
    if (msg.replacing) {
      replaceToast(toastAccumulatedText, freshness);
    } else {
      showToast(toastAccumulatedText, true, freshness);
    }
  }
}
```

- [ ] **Step 3: Update showToast to apply freshness CSS class**

In `showToast`, after `toastEl.classList.add("visible")`, add freshness handling:

```javascript
function showToast(text, isFinal, freshness) {
  if (!toastEl) {
    toastEl = document.createElement("div");
    toastEl.className = "toast";
    toastEl.addEventListener("click", () => {
      toastPinned = true;
      toastEl.classList.add("pinned");
      if (toastDismissTimeout) {
        clearTimeout(toastDismissTimeout);
        toastDismissTimeout = null;
      }
    });

    toastTextEl = document.createElement("div");
    toastTextEl.className = "toast-text";
    toastEl.appendChild(toastTextEl);

    document.getElementById("app").appendChild(toastEl);
    requestAnimationFrame(() => toastEl.classList.add("visible"));
  }

  toastTextEl.textContent = text;

  // Apply freshness state
  toastEl.classList.remove("dimmed");
  if (freshness === "partial") {
    toastEl.classList.add("dimmed");
  }

  if (toastDismissTimeout) {
    clearTimeout(toastDismissTimeout);
    toastDismissTimeout = null;
  }

  if (isFinal && !toastPinned) {
    toastDismissTimeout = setTimeout(() => {
      dismissToast();
    }, 10000);
  }
}
```

- [ ] **Step 4: Add handleSuggestionDim function**

```javascript
function handleSuggestionDim() {
  if (toastEl) {
    toastEl.classList.add("dimmed");
  }
}
```

- [ ] **Step 5: Add replaceToast function for crossfade**

```javascript
function replaceToast(text, freshness) {
  if (toastEl) {
    toastEl.classList.add("replacing");
    toastEl.addEventListener("animationend", () => {
      if (toastEl) {
        toastEl.remove();
        toastEl = null;
        toastTextEl = null;
      }
      toastPinned = false;
      toastAccumulatedText = text;
      showToast(text, true, freshness);
    }, { once: true });
  } else {
    showToast(text, true, freshness);
  }
}
```

- [ ] **Step 6: Commit**

```bash
git add extension/popup.js
git commit -m "feat: handle suggestion freshness, dim, and replace in extension UI"
```

---

## Chunk 7: Integration Test and Session Wiring

### Task 10: Wire Listener + Composer into Session startup

**Files:**
- Modify: `server/session.py` (no changes needed — WhispererAgent already receives all required params and creates Listener/Composer internally)
- Verify: `tests/test_session.py`

- [ ] **Step 1: Run existing session tests to confirm no breakage**

Run: `venv/bin/python -m pytest tests/test_session.py -v`
Expected: PASS

- [ ] **Step 2: Run full test suite**

Run: `venv/bin/python -m pytest tests/ -v`
Expected: All tests PASS

- [ ] **Step 3: Commit (if any fixes were needed)**

```bash
git add -u
git commit -m "fix: update session and remaining tests for predictive pipeline"
```

### Task 11: Manual smoke test

- [ ] **Step 1: Start the server**

```bash
source venv/bin/activate
ANTHROPIC_API_KEY=<key> python -m server
```

- [ ] **Step 2: Open extension, start a session, verify:**

1. Listener logs appear in server console every ~3-5s during prospect speech
2. Composer logs appear showing buffered suggestions
3. On prospect pause, suggestion appears quickly (vs old delay)
4. Suggestion dims when prospect speaks again
5. Mic speech clears the suggestion

- [ ] **Step 3: Document any issues found and fix them**

---

## Chunk 8: Severus CLI Agent Adaptation

> The spec requires the CLI agent (`agents/severus/severus.py`) to gain the same two-phase architecture, adapted for file-based I/O.

### Task 12: Adapt Severus CLI to use Listener + Composer

**Files:**
- Modify: `agents/severus/severus.py`
- Modify: `agents/severus/config.py`
- Modify: `tests/test_agent.py`

- [ ] **Step 1: Add Listener config to CLI config**

In `agents/severus/config.py`, add:

```python
LISTENER_MODEL = "claude-haiku-4-5-20251001"
LISTENER_WORD_DELTA = 8
LISTENER_TIME_FLOOR = 2.0
LISTENER_TIME_CEILING = 5.0
```

- [ ] **Step 2: Write failing test for predictive CLI cycle**

Add to `tests/test_agent.py`:

```python
from server.models import Memo, SuggestionBuffer


def test_agent_has_listener_and_composer():
    """Severus CLI agent should initialize Listener and Composer."""
    agent = Severus(
        transcript_path="transcript.txt",
        suggestions_path="suggestions.txt",
        poll_interval=2,
        model="claude-sonnet-4-20250514",
        user_speaker="Mohit",
        industry="RCM Healthcare",
    )
    assert hasattr(agent, "listener")
    assert hasattr(agent, "composer")
```

- [ ] **Step 3: Run test to verify it fails**

Run: `venv/bin/python -m pytest tests/test_agent.py::test_agent_has_listener_and_composer -v`
Expected: FAIL — `AttributeError: 'Severus' object has no attribute 'listener'`

- [ ] **Step 4: Refactor Severus class to use Listener + Composer**

Replace `agents/severus/severus.py` with the two-phase architecture adapted for file-based I/O. Key changes:

1. `__init__` creates `Listener` and `Composer` instances (sync wrappers using `anthropic.Anthropic()`)
2. `run_cycle` becomes two sub-steps:
   - Check if Listener should fire based on transcript word count changes → if so, call `analyze()` and trigger `Composer.generate()`
   - If transcript changed and buffer has a suggestion, run freshness check and output
3. Stale suggestions get a `[STALE]` prefix in terminal output
4. The `run()` loop stays synchronous (file polling), matching the existing pattern

```python
# agents/severus/severus.py
import hashlib
import json
import signal
import time

import anthropic

from tools import publish_to_terminal, read_from_file, write_to_file

LISTENER_SYSTEM_PROMPT = """You are a conversation analyst for a live sales call in the {industry} industry.
Analyze the PROSPECT person's speech and produce a structured JSON memo.

Respond with ONLY valid JSON in this exact format:
{{"intent": "...", "objection": "...", "key_facts": ["..."], "direction": "...", "confidence": 0.0}}"""

COMPOSER_SYSTEM_PROMPT = """You are a teleprompter for {user_speaker} during a live sales call in the {industry} industry.

CONVERSATION ANALYSIS (current state):
- Intent: {intent}
- Objection: {objection}
- Key facts: {key_facts}
- Direction: {direction}

Output exactly what {user_speaker} should say next.
1-2 sentences max. Short, punchy. No meta-commentary."""

FALLBACK_SYSTEM_PROMPT = """You are a teleprompter for {user_speaker} during a live sales call in the {industry} industry.

Output exactly what {user_speaker} should say next — the exact words, ready to speak aloud. Keep sentences short and punchy. No filler, no rambling. Every word must earn its place.

No meta-commentary, no instructions, no "you should say". Just the response itself.

If the conversation just started, output a natural greeting or opener."""


class Severus:
    def __init__(
        self,
        transcript_path: str,
        suggestions_path: str,
        poll_interval: int,
        model: str,
        user_speaker: str,
        industry: str,
        listener_model: str = "claude-haiku-4-5-20251001",
        word_delta: int = 8,
    ):
        self.transcript_path = transcript_path
        self.suggestions_path = suggestions_path
        self.poll_interval = poll_interval
        self.model = model
        self.user_speaker = user_speaker
        self.industry = industry
        self.listener_model = listener_model
        self.word_delta = word_delta
        self.previous_transcript = ""
        self.running = False
        self.client = anthropic.Anthropic()

        # Listener state
        self.latest_memo = None
        self._last_word_count = 0

        # Composer buffer
        self.buffer_text = None
        self.buffer_hash = None
        self.buffer_memo_direction = None

    def _transcript_hash(self, text: str) -> str:
        return hashlib.md5(text.encode()).hexdigest()

    def _run_listener(self, transcript: str) -> None:
        """Run Listener analysis if enough new words."""
        word_count = len(transcript.split())
        if word_count - self._last_word_count < self.word_delta:
            return

        self._last_word_count = word_count
        system = LISTENER_SYSTEM_PROMPT.format(industry=self.industry)

        try:
            response = self.client.messages.create(
                model=self.listener_model,
                max_tokens=200,
                system=system,
                messages=[{"role": "user", "content": transcript}],
            )
            self.latest_memo = json.loads(response.content[0].text)
        except (json.JSONDecodeError, anthropic.APIError) as e:
            pass  # keep last memo

    def _run_composer(self, transcript: str) -> None:
        """Speculatively generate suggestion from latest memo."""
        if self.latest_memo is None:
            return

        system = COMPOSER_SYSTEM_PROMPT.format(
            user_speaker=self.user_speaker,
            industry=self.industry,
            intent=self.latest_memo.get("intent", ""),
            objection=self.latest_memo.get("objection", ""),
            key_facts=", ".join(self.latest_memo.get("key_facts", [])) or "none",
            direction=self.latest_memo.get("direction", ""),
        )

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=150,
                system=system,
                messages=[{"role": "user", "content": transcript}],
            )
            self.buffer_text = response.content[0].text
            self.buffer_hash = self._transcript_hash(transcript)
            self.buffer_memo_direction = self.latest_memo.get("direction", "")
        except anthropic.APIError:
            pass

    def run_cycle(self):
        """Execute a single poll-analyze-suggest cycle."""
        transcript = read_from_file(self.transcript_path)

        if not transcript or transcript == self.previous_transcript:
            return

        # Phase 1: Listener
        self._run_listener(transcript)

        # Phase 2: Composer (speculative)
        self._run_composer(transcript)

        # Freshness check and output
        current_hash = self._transcript_hash(transcript)
        if self.buffer_text:
            if self.buffer_hash == current_hash:
                publish_to_terminal(self.buffer_text)
            else:
                publish_to_terminal(f"[STALE] {self.buffer_text}")
            write_to_file(self.suggestions_path, self.buffer_text)
        else:
            # Fallback: direct generation (no memo available)
            system = FALLBACK_SYSTEM_PROMPT.format(
                user_speaker=self.user_speaker, industry=self.industry
            )
            with self.client.messages.stream(
                model=self.model, max_tokens=1024, system=system,
                messages=[{"role": "user", "content": transcript}],
            ) as stream:
                full_response = ""
                for text in stream.text_stream:
                    publish_to_terminal(text, streaming=True)
                    full_response += text
            print(f"\n{'─' * 50}\n")
            write_to_file(self.suggestions_path, full_response)

        self.previous_transcript = transcript

    def run(self):
        """Run the agent loop until Ctrl+C."""
        self.running = True

        def handle_signal(sig, frame):
            self.running = False
            print("\n\nSeverus signing off. Good luck with the deal!")

        signal.signal(signal.SIGINT, handle_signal)

        print("Severus is watching... (Ctrl+C to stop)")
        print(f"   Transcript: {self.transcript_path}")
        print(f"   Suggestions log: {self.suggestions_path}")
        print(f"   Poll interval: {self.poll_interval}s\n")

        current_interval = self.poll_interval

        while self.running:
            try:
                self.run_cycle()
                current_interval = self.poll_interval
            except anthropic.RateLimitError:
                current_interval = min(current_interval * 2, 60)
                print(f"\n  Rate limited. Backing off to {current_interval}s...")
            except anthropic.APIError as e:
                print(f"\n  API error: {e}. Retrying next cycle...")
            time.sleep(current_interval)
```

- [ ] **Step 5: Update existing tests and run**

Update `tests/test_agent.py` imports and patch paths to match the new `agents.severus.severus` module. The test for `test_agent_single_cycle_calls_claude_on_new_content` needs updating since `run_cycle` now calls Listener + Composer before fallback.

Run: `venv/bin/python -m pytest tests/test_agent.py -v`
Expected: All tests PASS

- [ ] **Step 6: Commit**

```bash
git add agents/severus/severus.py agents/severus/config.py tests/test_agent.py
git commit -m "feat: adapt Severus CLI agent to use Listener + Composer pipeline"
```
