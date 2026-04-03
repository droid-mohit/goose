from unittest.mock import AsyncMock

from elevenlabs import CommitStrategy

from server.streams.tab_stream import TabStream
from server.streams.config import TAB_AUDIO_OPTIONS


def test_tab_stream_source_is_tab():
    stream = TabStream(on_transcription=AsyncMock(), api_key="test-key")
    assert stream.source == "tab"


def test_tab_stream_uses_tab_audio_options():
    stream = TabStream(on_transcription=AsyncMock(), api_key="test-key")
    assert stream.audio_options is TAB_AUDIO_OPTIONS


def test_tab_stream_has_aggressive_vad():
    stream = TabStream(on_transcription=AsyncMock(), api_key="test-key")
    assert stream.audio_options["vad_silence_threshold_secs"] == 0.5
    assert stream.audio_options["vad_threshold"] == 0.4
    assert stream.audio_options["commit_strategy"] == CommitStrategy.VAD
