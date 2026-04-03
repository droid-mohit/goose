import asyncio
import json
import time
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from agents.minerva.issues import Issue, TriggerType, IssueDetector, DetectionContext
from agents.minerva.tools import format_transcript
from agents.minerva.detectors.long_monologue import LongMonologueDetector


# ── Enum / base class tests ──────────────────────────────────────────

def test_issue_enum_values():
    assert Issue.LONG_MONOLOGUE.value == "Long Monologue"


def test_trigger_type_enum():
    assert TriggerType.WHILE_SPEAKING.value == "while_speaking"
    assert TriggerType.AFTER_SPEAKING.value == "after_speaking"


def test_detection_context_creation():
    ctx = DetectionContext(
        transcript_log=[{"source": "mic", "text": "hi", "timestamp": 1.0}],
        user_speaker="TestUser",
        industry="TestIndustry",
    )
    assert ctx.user_speaker == "TestUser"
    assert len(ctx.transcript_log) == 1


def test_issue_detector_is_abstract():
    """Cannot instantiate IssueDetector directly."""
    with pytest.raises(TypeError):
        IssueDetector()


# ── format_transcript tests ──────────────────────────────────────────

def test_format_transcript_mic_to_you():
    log = [{"source": "mic", "text": "Hello", "timestamp": 1.0}]
    assert format_transcript(log, "TestUser") == "TestUser (YOU): Hello"


def test_format_transcript_tab_to_prospect():
    log = [{"source": "tab", "text": "Tell me more", "timestamp": 1.0}]
    assert format_transcript(log, "TestUser") == "PROSPECT: Tell me more"


def test_format_transcript_mixed():
    log = [
        {"source": "tab", "text": "What do you offer?", "timestamp": 1.0},
        {"source": "mic", "text": "We provide end-to-end RCM", "timestamp": 2.0},
    ]
    result = format_transcript(log, "TestUser")
    assert result == "PROSPECT: What do you offer?\nTestUser (YOU): We provide end-to-end RCM"


# ── Helpers ──────────────────────────────────────────────────────────

def _make_context(log=None):
    return DetectionContext(
        transcript_log=log or [],
        user_speaker="TestUser",
        industry="TestIndustry",
    )


def _make_detector(threshold=30.0):
    """Create a detector with signal callback wired up."""
    d = LongMonologueDetector(model="claude-haiku-4-5-20251001", threshold=threshold)
    d._signal_results = []  # collect signals for assertions
    async def _capture_signal(issue):
        d._signal_results.append(issue)
    d.set_callbacks(
        signal_callback=_capture_signal,
        context_callback=lambda: _make_context(),
    )
    return d


# ── State machine tests ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_tab_from_idle_stays_idle():
    """Tab event while IDLE is a no-op."""
    d = _make_detector()
    assert d.state == "IDLE"
    result = await d.on_event({"source": "tab", "text": "hello there friend"}, _make_context())
    assert d.state == "IDLE"
    assert result is None


@pytest.mark.asyncio
async def test_idle_to_tracking_on_mic():
    d = _make_detector()
    assert d.state == "IDLE"
    result = await d.on_event({"source": "mic", "text": "let me explain that"}, _make_context())
    assert d.state == "TRACKING"
    assert result is None
    d.reset()  # clean up timer


@pytest.mark.asyncio
async def test_tracking_to_idle_on_substantive_tab():
    d = _make_detector()
    await d.on_event({"source": "mic", "text": "let me explain that"}, _make_context())
    assert d.state == "TRACKING"
    # Substantive = 8+ words — a real conversational turn change
    result = await d.on_event({"source": "tab", "text": "That makes a lot of sense and I really appreciate it"}, _make_context())
    assert d.state == "IDLE"
    assert result is None


@pytest.mark.asyncio
async def test_timer_fires_at_threshold():
    """Timer fires proactively at threshold, sends signal via callback."""
    d = _make_detector(threshold=0.1)  # 100ms for fast test
    with patch.object(d, "_judge_monologue", new=AsyncMock(return_value=False)):
        await d.on_event({"source": "mic", "text": "let me start talking now"}, _make_context())
        assert d.state == "TRACKING"
        await asyncio.sleep(0.3)  # wait for timer to fire
    assert d.state == "FIRED"
    assert len(d._signal_results) == 1
    assert d._signal_results[0] == Issue.LONG_MONOLOGUE


@pytest.mark.asyncio
async def test_timer_suppressed_when_warranted():
    """Timer fires but LLM says YES (warranted) → no signal."""
    d = _make_detector(threshold=0.1)
    with patch.object(d, "_judge_monologue", new=AsyncMock(return_value=True)):
        await d.on_event({"source": "mic", "text": "let me start talking now"}, _make_context())
        await asyncio.sleep(0.3)
    assert d.state == "FIRED"
    assert len(d._signal_results) == 0  # suppressed


@pytest.mark.asyncio
async def test_timer_cancelled_on_tab_reset():
    """Tab segment cancels the timer before it fires."""
    d = _make_detector(threshold=0.5)  # long enough that tab arrives first
    with patch.object(d, "_judge_monologue", new=AsyncMock(return_value=False)):
        await d.on_event({"source": "mic", "text": "let me start here"}, _make_context())
        assert d.state == "TRACKING"
        await asyncio.sleep(0.1)
        await d.on_event({"source": "tab", "text": "That is a really good point and I appreciate the explanation"}, _make_context())
        assert d.state == "IDLE"
        await asyncio.sleep(0.6)  # wait past original threshold
    assert d.state == "IDLE"  # still idle, timer was cancelled
    assert len(d._signal_results) == 0


@pytest.mark.asyncio
async def test_fired_to_idle_on_tab():
    d = _make_detector(threshold=0.05)
    with patch.object(d, "_judge_monologue", new=AsyncMock(return_value=False)):
        await d.on_event({"source": "mic", "text": "let me explain that"}, _make_context())
        await asyncio.sleep(0.2)
    assert d.state == "FIRED"
    await d.on_event({"source": "tab", "text": "ok let me respond to that and share my thoughts on it"}, _make_context())
    assert d.state == "IDLE"


@pytest.mark.asyncio
async def test_suppression_after_fired():
    """Once FIRED, further mic events don't re-trigger."""
    d = _make_detector(threshold=0.05)
    with patch.object(d, "_judge_monologue", new=AsyncMock(return_value=False)):
        await d.on_event({"source": "mic", "text": "let me start here"}, _make_context())
        await asyncio.sleep(0.2)
    assert d.state == "FIRED"
    assert len(d._signal_results) == 1
    # Further mic events should return None (suppressed)
    r = await d.on_event({"source": "mic", "text": "and even more stuff"}, _make_context())
    assert r is None
    assert d.state == "FIRED"
    assert len(d._signal_results) == 1  # no new signal


@pytest.mark.asyncio
async def test_reset():
    d = _make_detector(threshold=0.05)
    with patch.object(d, "_judge_monologue", new=AsyncMock(return_value=False)):
        await d.on_event({"source": "mic", "text": "let me explain that"}, _make_context())
        await asyncio.sleep(0.2)
    assert d.state == "FIRED"
    d.reset()
    assert d.state == "IDLE"


# ── Backchannel tests ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_backchannel_does_not_reset_tracking():
    """Short prospect utterances like 'uh' shouldn't reset monologue tracking."""
    d = _make_detector(threshold=30.0)
    await d.on_event({"source": "mic", "text": "let me start talking now"}, _make_context())
    assert d.state == "TRACKING"
    await d.on_event({"source": "tab", "text": "uh"}, _make_context())
    assert d.state == "TRACKING"
    await d.on_event({"source": "tab", "text": "mm-hmm"}, _make_context())
    assert d.state == "TRACKING"
    await d.on_event({"source": "tab", "text": "yeah ok"}, _make_context())
    assert d.state == "TRACKING"
    d.reset()


@pytest.mark.asyncio
async def test_substantive_tab_resets_tracking():
    """A substantive prospect response (>= 8 words) should reset monologue tracking."""
    d = _make_detector(threshold=30.0)
    await d.on_event({"source": "mic", "text": "let me start talking now"}, _make_context())
    assert d.state == "TRACKING"
    await d.on_event({"source": "tab", "text": "That is a great point actually and I agree completely"}, _make_context())
    assert d.state == "IDLE"


@pytest.mark.asyncio
async def test_short_tab_response_does_not_reset_tracking():
    """Short reactive answers (3-7 words) should NOT reset monologue tracking."""
    d = _make_detector(threshold=30.0)
    await d.on_event({"source": "mic", "text": "let me start talking now"}, _make_context())
    assert d.state == "TRACKING"
    await d.on_event({"source": "tab", "text": "We outsource the billing."}, _make_context())
    assert d.state == "TRACKING"  # short answer doesn't break monologue
    await d.on_event({"source": "tab", "text": "It's a billing company."}, _make_context())
    assert d.state == "TRACKING"  # still tracking
    d.reset()


@pytest.mark.asyncio
async def test_backchannel_ignored_only_while_tracking():
    """Backchannels from IDLE or FIRED should still be handled normally."""
    d = _make_detector(threshold=30.0)
    await d.on_event({"source": "tab", "text": "uh"}, _make_context())
    assert d.state == "IDLE"
    # From FIRED — backchannel should reset to IDLE
    d2 = _make_detector(threshold=0.05)
    with patch.object(d2, "_judge_monologue", new=AsyncMock(return_value=False)):
        await d2.on_event({"source": "mic", "text": "let me start here"}, _make_context())
        await asyncio.sleep(0.2)
    assert d2.state == "FIRED"
    await d2.on_event({"source": "tab", "text": "uh"}, _make_context())
    assert d2.state == "IDLE"


# ── Mic noise filter tests ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_short_mic_segment_ignored():
    """Short mic segments (< 4 words) should not start tracking — likely noise."""
    d = _make_detector()
    assert d.state == "IDLE"
    await d.on_event({"source": "mic", "text": "Sure."}, _make_context())
    assert d.state == "IDLE"  # not tracking
    await d.on_event({"source": "mic", "text": "got it"}, _make_context())
    assert d.state == "IDLE"  # still not tracking


@pytest.mark.asyncio
async def test_substantive_mic_segment_starts_tracking():
    """Mic segments with >= 4 words should start tracking normally."""
    d = _make_detector()
    assert d.state == "IDLE"
    await d.on_event({"source": "mic", "text": "let me explain our product"}, _make_context())
    assert d.state == "TRACKING"
    d.reset()


# ── MinervaAgent tests ───────────────────────────────────────────────

from agents.minerva.minerva import MinervaAgent


@pytest.mark.asyncio
async def test_minerva_dispatches_to_detector():
    """Events are fanned out to all registered detectors."""
    ws = AsyncMock()
    collector = MagicMock()
    collector.transcript_log = []

    mock_detector = AsyncMock(spec=LongMonologueDetector)
    mock_detector.on_event.return_value = None

    agent = MinervaAgent(
        queue=asyncio.Queue(),
        websocket=ws,
        collector=collector,
        detectors=[mock_detector],
        model="claude-haiku-4-5-20251001",
        user_speaker="TestUser",
        industry="TestIndustry",
    )

    agent.queue.put_nowait({"source": "mic", "text": "hello there how are you"})

    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0.05)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    mock_detector.on_event.assert_called_once()


@pytest.mark.asyncio
async def test_minerva_sends_signal_on_detection():
    """When detector returns an Issue, MinervaAgent sends WebSocket signal."""
    ws = AsyncMock()
    collector = MagicMock()
    collector.transcript_log = []

    mock_detector = AsyncMock(spec=LongMonologueDetector)
    mock_detector.on_event.return_value = Issue.LONG_MONOLOGUE

    agent = MinervaAgent(
        queue=asyncio.Queue(),
        websocket=ws,
        collector=collector,
        detectors=[mock_detector],
        model="claude-haiku-4-5-20251001",
        user_speaker="TestUser",
        industry="TestIndustry",
    )

    agent.queue.put_nowait({"source": "mic", "text": "I keep on rambling here"})

    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0.05)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    ws.send.assert_called_once()
    msg = json.loads(ws.send.call_args[0][0])
    assert msg["type"] == "issue"
    assert msg["code"] == "LONG_MONOLOGUE"
    assert msg["label"] == "Long Monologue"


@pytest.mark.asyncio
async def test_minerva_no_signal_when_none():
    """When detector returns None, no WebSocket message sent."""
    ws = AsyncMock()
    collector = MagicMock()
    collector.transcript_log = []

    mock_detector = AsyncMock(spec=LongMonologueDetector)
    mock_detector.on_event.return_value = None

    agent = MinervaAgent(
        queue=asyncio.Queue(),
        websocket=ws,
        collector=collector,
        detectors=[mock_detector],
        model="claude-haiku-4-5-20251001",
        user_speaker="TestUser",
        industry="TestIndustry",
    )

    agent.queue.put_nowait({"source": "mic", "text": "hello there how are you"})

    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0.05)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    ws.send.assert_not_called()


# ── Integration test ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_event_bus_to_minerva_timer_integration():
    """End-to-end: EventBus → MinervaAgent → LongMonologueDetector timer
    fires and sends signal via callback."""
    from server.event_bus import EventBus

    bus = EventBus()
    minerva_queue = bus.subscribe()
    ws = AsyncMock()
    collector = MagicMock()
    collector.transcript_log = [
        {"source": "tab", "text": "Tell me everything about your product", "timestamp": 1.0},
    ]
    collector.partial_tab_text = ""  # prospect is NOT speaking when timer fires

    detector = LongMonologueDetector(
        model="claude-haiku-4-5-20251001",
        threshold=0.1,  # 100ms for fast test
    )

    agent = MinervaAgent(
        queue=minerva_queue,
        websocket=ws,
        collector=collector,
        detectors=[detector],
        model="claude-haiku-4-5-20251001",
        user_speaker="TestUser",
        industry="TestIndustry",
    )

    with patch.object(detector, "_judge_monologue", new=AsyncMock(return_value=False)):
        bus.publish({"source": "mic", "text": "So our product does this thing"})

        task = asyncio.create_task(agent.run())
        await asyncio.sleep(0.4)  # wait for timer to fire
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    # Signal sent via timer callback → _send_signal → websocket
    assert ws.send.call_count == 1
    msg = json.loads(ws.send.call_args[0][0])
    assert msg["type"] == "issue"
    assert msg["code"] == "LONG_MONOLOGUE"


@pytest.mark.asyncio
async def test_timer_suppressed_when_prospect_speaking():
    """If prospect is mid-speech when timer fires, suppress and reset to IDLE."""
    d = _make_detector(threshold=0.1)
    # Simulate prospect speaking via context callback
    def context_with_prospect_speaking():
        return DetectionContext([], "TestUser", "TestIndustry", prospect_speaking=True)
    d.set_callbacks(
        signal_callback=AsyncMock(),
        context_callback=context_with_prospect_speaking,
    )

    with patch.object(d, "_judge_monologue", new=AsyncMock(return_value=False)):
        await d.on_event({"source": "mic", "text": "let me start talking now"}, _make_context())
        assert d.state == "TRACKING"
        await asyncio.sleep(0.3)

    # Should have been suppressed and reset to IDLE (not FIRED)
    assert d.state == "IDLE"


# ── Speaking-state event tests ──────────────────────────────────────

@pytest.mark.asyncio
async def test_speaking_start_triggers_tracking():
    """Mic speaking_start event moves IDLE → TRACKING."""
    d = _make_detector(threshold=30.0)
    assert d.state == "IDLE"
    result = await d.on_event({"type": "speaking_start", "source": "mic"}, _make_context())
    assert d.state == "TRACKING"
    assert result is None
    d.reset()


@pytest.mark.asyncio
async def test_speaking_start_timer_fires():
    """Timer fires at threshold after speaking_start triggers TRACKING."""
    d = _make_detector(threshold=0.1)
    with patch.object(d, "_judge_monologue", new=AsyncMock(return_value=False)):
        await d.on_event({"type": "speaking_start", "source": "mic"}, _make_context())
        assert d.state == "TRACKING"
        await asyncio.sleep(0.3)
    assert d.state == "FIRED"
    assert len(d._signal_results) == 1
    assert d._signal_results[0] == Issue.LONG_MONOLOGUE


@pytest.mark.asyncio
async def test_short_mic_final_resets_after_speaking_start():
    """Short mic FINAL after speaking_start resets TRACKING → IDLE (VAD noise)."""
    d = _make_detector(threshold=30.0)
    await d.on_event({"type": "speaking_start", "source": "mic"}, _make_context())
    assert d.state == "TRACKING"
    result = await d.on_event({"source": "mic", "text": "Sure."}, _make_context())
    assert d.state == "IDLE"
    assert result is None


@pytest.mark.asyncio
async def test_speaking_start_noop_when_tracking():
    """If already TRACKING, another speaking_start is a no-op."""
    d = _make_detector(threshold=30.0)
    await d.on_event({"source": "mic", "text": "let me explain our product"}, _make_context())
    assert d.state == "TRACKING"
    start_time = d._monologue_start
    result = await d.on_event({"type": "speaking_start", "source": "mic"}, _make_context())
    assert d.state == "TRACKING"
    assert d._monologue_start == start_time  # timer not restarted
    assert result is None
    d.reset()


@pytest.mark.asyncio
async def test_tab_speaking_start_noop():
    """Tab speaking_start does nothing — only mic speaking_start triggers tracking."""
    d = _make_detector(threshold=30.0)
    assert d.state == "IDLE"
    result = await d.on_event({"type": "speaking_start", "source": "tab"}, _make_context())
    assert d.state == "IDLE"
    assert result is None


@pytest.mark.asyncio
async def test_mic_final_fallback():
    """Without a prior speaking_start, mic FINAL still triggers IDLE → TRACKING."""
    d = _make_detector(threshold=30.0)
    assert d.state == "IDLE"
    result = await d.on_event({"source": "mic", "text": "let me explain our product"}, _make_context())
    assert d.state == "TRACKING"
    assert result is None
    d.reset()
