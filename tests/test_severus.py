import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

from agents.severus.severus import Severus


def _make_severus():
    """Create Severus with test mocks."""
    queue = asyncio.Queue()
    ws = AsyncMock()
    collector = MagicMock()
    collector.partial_tab_text = ""
    collector.prospect_speaking = False
    collector.user_speaking = False
    return Severus(
        queue=queue,
        websocket=ws,
        collector=collector,
        user_speaker="TestUser",
        industry="TestIndustry",
    )


def test_severus_init():
    s = _make_severus()
    assert s.conversation_history == []
    assert s._pending_content == []
    assert s._generation_task is None
    assert s._ceiling_timer is None
    assert s._active_stream is None


def test_append_transcript_tab():
    s = _make_severus()
    s._append_transcript("tab", "Hello there")
    assert len(s._pending_content) == 1
    assert s._pending_content[0] == {"type": "text", "text": "[PROSPECT] Hello there"}


def test_append_transcript_mic():
    s = _make_severus()
    s._append_transcript("mic", "Thanks for calling")
    assert s._pending_content[0] == {"type": "text", "text": "[YOU] Thanks for calling"}


def test_flush_pending_creates_user_message():
    s = _make_severus()
    s._append_transcript("tab", "Hello")
    s._append_transcript("mic", "Hi")
    s._flush_pending_to_history()
    assert len(s.conversation_history) == 1
    assert s.conversation_history[0]["role"] == "user"
    content = s.conversation_history[0]["content"]
    assert len(content) == 2
    assert content[0]["text"] == "[PROSPECT] Hello"
    assert content[1]["text"] == "[YOU] Hi"
    assert s._pending_content == []


def test_flush_pending_merges_into_existing_user_message():
    """Pending content after an assistant message creates a new user message."""
    s = _make_severus()
    # Simulate: user message, then assistant reply, then new transcript
    s._append_transcript("tab", "First thing")
    s._flush_pending_to_history()
    s.conversation_history.append({"role": "assistant", "content": "ACTION: WAIT"})
    s._append_transcript("tab", "Next thing")
    s._flush_pending_to_history()
    assert len(s.conversation_history) == 3
    assert s.conversation_history[2]["content"] == "[PROSPECT] Next thing"


def test_flush_pending_single_text_uses_string():
    s = _make_severus()
    s._append_transcript("tab", "Hello")
    s._flush_pending_to_history()
    assert s.conversation_history[0]["content"] == "[PROSPECT] Hello"


def test_flush_pending_noop_when_empty():
    s = _make_severus()
    s._flush_pending_to_history()
    assert s.conversation_history == []


def test_flush_pending_merges_into_existing_user_message_when_consecutive():
    """Two rapid tab commits should not create consecutive user messages."""
    s = _make_severus()
    s._append_transcript("tab", "First")
    s._flush_pending_to_history()
    s._append_transcript("tab", "Second")
    s._flush_pending_to_history()
    assert len(s.conversation_history) == 1
    content = s.conversation_history[0]["content"]
    assert isinstance(content, list)
    assert len(content) == 2
    assert content[0]["text"] == "[PROSPECT] First"
    assert content[1]["text"] == "[PROSPECT] Second"


def test_tab_event_triggers_generation():
    s = _make_severus()
    s._trigger_generation = AsyncMock()
    s._cancel_generation_async = AsyncMock()

    async def run():
        await s._handle_event({"source": "tab", "text": "Hello"})

    asyncio.run(run())
    s._cancel_generation_async.assert_called_once()
    assert len(s.conversation_history) > 0


def test_mic_event_does_not_trigger_generation():
    s = _make_severus()
    s._trigger_generation = AsyncMock()
    s._cancel_generation_async = AsyncMock()

    async def run():
        await s._handle_event({"source": "mic", "text": "I see"})

    asyncio.run(run())
    s._cancel_generation_async.assert_called_once()
    s._trigger_generation.assert_not_called()


def test_mic_event_starts_ceiling_timer():
    s = _make_severus()
    s._trigger_generation = AsyncMock()
    s._cancel_generation_async = AsyncMock()

    async def run():
        await s._handle_event({"source": "mic", "text": "Got it"})
        assert s._ceiling_timer is not None
        s._ceiling_timer.cancel()

    asyncio.run(run())


def test_tab_after_mic_cancels_ceiling_timer():
    s = _make_severus()
    s._trigger_generation = AsyncMock()
    s._cancel_generation_async = AsyncMock()

    async def run():
        await s._handle_event({"source": "mic", "text": "Okay"})
        timer = s._ceiling_timer
        assert timer is not None
        await s._handle_event({"source": "tab", "text": "So about pricing"})
        assert s._ceiling_timer is None or s._ceiling_timer != timer

    asyncio.run(run())


def test_ceiling_timer_triggers_generation():
    s = _make_severus()
    s._trigger_generation = AsyncMock()
    s._cancel_generation_async = AsyncMock()

    async def run():
        import agents.severus.config as cfg
        import agents.severus.severus as severus_mod
        original_cfg = cfg.SILENCE_CEILING_S
        original_mod = severus_mod.SILENCE_CEILING_S
        cfg.SILENCE_CEILING_S = 0.1
        severus_mod.SILENCE_CEILING_S = 0.1
        try:
            await s._handle_event({"source": "mic", "text": "Okay"})
            await asyncio.sleep(0.2)
            assert s._generation_task is not None or s._trigger_generation.called
        finally:
            cfg.SILENCE_CEILING_S = original_cfg
            severus_mod.SILENCE_CEILING_S = original_mod

    asyncio.run(run())


def test_cancel_generation_sends_suggestion_cancel():
    s = _make_severus()

    async def run():
        s._generation_task = asyncio.create_task(asyncio.sleep(10))
        await s._cancel_generation_async()
        s.websocket.send.assert_called()
        sent = json.loads(s.websocket.send.call_args[0][0])
        assert sent["type"] == "suggestion_cancel"

    asyncio.run(run())


def test_parse_action_line():
    s = _make_severus()
    action = s._parse_action_line("ACTION: SPEAK\n")
    assert action == "SPEAK"


def test_parse_action_line_wait():
    s = _make_severus()
    action = s._parse_action_line("ACTION: WAIT\n")
    assert action == "WAIT"


def test_parse_action_line_returns_none_for_incomplete():
    s = _make_severus()
    action = s._parse_action_line("ACTION: SU")
    assert action is None


def test_speaking_state_event_skipped():
    """Events without 'text' key (speaking-state) should be ignored."""
    s = _make_severus()
    s._trigger_generation = AsyncMock()
    s._cancel_generation_async = AsyncMock()

    async def run():
        await s._handle_event({"source": "tab", "speaking": True})
        # No cancellation, no transcript, no generation
        s._cancel_generation_async.assert_not_called()
        assert s._pending_content == []
        assert s.conversation_history == []

    asyncio.run(run())
