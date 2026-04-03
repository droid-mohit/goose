from unittest.mock import AsyncMock

from elevenlabs import CommitStrategy

from server.streams.mic_stream import MicStream
from server.streams.config import MIC_AUDIO_OPTIONS


def test_mic_stream_source_is_mic():
    stream = MicStream(on_transcription=AsyncMock(), api_key="test-key")
    assert stream.source == "mic"


def test_mic_stream_uses_mic_audio_options():
    stream = MicStream(on_transcription=AsyncMock(), api_key="test-key")
    assert stream.audio_options is MIC_AUDIO_OPTIONS


def test_mic_stream_has_conservative_vad():
    stream = MicStream(on_transcription=AsyncMock(), api_key="test-key")
    assert stream.audio_options["vad_silence_threshold_secs"] == 1.0
    assert stream.audio_options["vad_threshold"] == 0.55
    assert stream.audio_options["commit_strategy"] == CommitStrategy.VAD
