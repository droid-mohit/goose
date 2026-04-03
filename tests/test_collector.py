import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from server.collector import Collector
from server.event_bus import EventBus


def test_collector_init():
    ws = AsyncMock()
    collector = Collector(ws)
    assert collector.transcript_log == []


def test_collector_labels_mic_as_you():
    ws = AsyncMock()
    collector = Collector(ws)
    asyncio.run(collector.on_transcription("mic", "hello there", is_final=True))
    ws.send.assert_called_once()
    msg = json.loads(ws.send.call_args[0][0])
    assert msg["type"] == "transcript"
    assert msg["source"] == "mic"
    assert msg["text"] == "hello there"
    assert msg["is_final"] is True


def test_collector_labels_tab_as_other():
    ws = AsyncMock()
    collector = Collector(ws)
    asyncio.run(collector.on_transcription("tab", "pricing details", is_final=True))
    msg = json.loads(ws.send.call_args[0][0])
    assert msg["source"] == "tab"
    assert msg["text"] == "pricing details"
    assert msg["is_final"] is True


def test_collector_appends_final_to_transcript_log():
    ws = AsyncMock()
    collector = Collector(ws)
    asyncio.run(collector.on_transcription("mic", "first", is_final=True))
    asyncio.run(collector.on_transcription("tab", "second", is_final=True))
    assert len(collector.transcript_log) == 2
    assert collector.transcript_log[0]["source"] == "mic"
    assert collector.transcript_log[1]["source"] == "tab"


def test_collector_does_not_log_interim():
    ws = AsyncMock()
    collector = Collector(ws)
    asyncio.run(collector.on_transcription("mic", "partial...", is_final=False))
    assert len(collector.transcript_log) == 0
    ws.send.assert_called_once()


def test_collector_forwards_interim_as_typing_indicator():
    ws = AsyncMock()
    collector = Collector(ws)
    asyncio.run(collector.on_transcription("tab", "partial...", is_final=False))
    msg = json.loads(ws.send.call_args[0][0])
    assert msg["is_final"] is False
    assert msg["text"] == "partial..."


def test_collector_pushes_final_to_event_bus():
    ws = AsyncMock()
    bus = EventBus()
    q = bus.subscribe()
    collector = Collector(ws, event_bus=bus)
    asyncio.run(collector.on_transcription("tab", "hello", is_final=True))
    assert not q.empty()
    event = q.get_nowait()
    assert event == {"source": "tab", "text": "hello"}


def test_collector_does_not_push_interim_to_event_bus():
    ws = AsyncMock()
    bus = EventBus()
    q = bus.subscribe()
    collector = Collector(ws, event_bus=bus)
    asyncio.run(collector.on_transcription("tab", "partial...", is_final=False))
    assert q.empty()


def test_collector_works_without_event_bus():
    ws = AsyncMock()
    collector = Collector(ws)
    # Should not raise even without an event bus
    asyncio.run(collector.on_transcription("mic", "hello", is_final=True))
    assert len(collector.transcript_log) == 1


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


def test_prospect_speaking_reads_tab_stream():
    ws = AsyncMock()
    collector = Collector(ws)
    mock_tab = MagicMock()
    mock_tab.is_speaking = True
    collector.tab_stream = mock_tab
    assert collector.prospect_speaking is True


def test_user_speaking_reads_mic_stream():
    ws = AsyncMock()
    collector = Collector(ws)
    mock_mic = MagicMock()
    mock_mic.is_speaking = False
    collector.mic_stream = mock_mic
    assert collector.user_speaking is False


def test_speaking_defaults_false_without_streams():
    ws = AsyncMock()
    collector = Collector(ws)
    assert collector.prospect_speaking is False
    assert collector.user_speaking is False
