import asyncio
import base64
from unittest.mock import AsyncMock

from elevenlabs import RealtimeAudioOptions, AudioFormat, CommitStrategy

from server.streams.base import BaseElevenLabsStream


def _make_stream(source="tab"):
    """Helper to create a BaseElevenLabsStream with test defaults."""
    audio_options = RealtimeAudioOptions(
        model_id="scribe_v2_realtime",
        audio_format=AudioFormat.PCM_16000,
        commit_strategy=CommitStrategy.VAD,
        vad_silence_threshold_secs=1.0,
        language_code="en",
    )
    return BaseElevenLabsStream(
        source=source,
        on_transcription=AsyncMock(),
        api_key="test-key",
        audio_options=audio_options,
    )


def test_base_stream_init():
    stream = _make_stream(source="tab")
    assert stream.source == "tab"
    assert stream.api_key == "test-key"
    assert stream._connection is None


def test_base_stream_send_audio_encodes_and_sends():
    stream = _make_stream(source="mic")
    stream._connection = AsyncMock()

    raw_pcm = b"\x00\x01" * 1600
    asyncio.run(stream.send_audio(raw_pcm))

    stream._connection.send.assert_called_once()
    sent = stream._connection.send.call_args[0][0]
    assert sent["sample_rate"] == 16000
    decoded = base64.b64decode(sent["audio_base_64"])
    assert decoded == raw_pcm


def test_base_stream_send_audio_noop_when_not_connected():
    stream = _make_stream()
    assert stream._connection is None
    # Should not raise
    asyncio.run(stream.send_audio(b"\x00\x01" * 100))


def test_on_committed_calls_transcription_callback():
    stream = _make_stream(source="tab")

    async def run():
        stream._on_committed({"text": "hello world"})
        await asyncio.sleep(0)  # let the created task run

    asyncio.run(run())
    stream.on_transcription.assert_called_once_with("tab", "hello world", True)


def test_on_partial_calls_transcription_callback():
    stream = _make_stream(source="mic")

    async def run():
        stream._on_partial({"text": "hel"})
        await asyncio.sleep(0)

    asyncio.run(run())
    stream.on_transcription.assert_called_once_with("mic", "hel", False)


def test_on_partial_deduplicates():
    stream = _make_stream()

    async def run():
        stream._on_partial({"text": "hello"})
        stream._on_partial({"text": "hello"})
        await asyncio.sleep(0)

    asyncio.run(run())
    assert stream.on_transcription.call_count == 1


def test_on_partial_ignores_empty_text():
    stream = _make_stream()

    async def run():
        stream._on_partial({"text": ""})
        await asyncio.sleep(0)

    asyncio.run(run())
    stream.on_transcription.assert_not_called()


def test_on_committed_resets_partial_text():
    stream = _make_stream()
    stream._last_partial_text = "hello wor"

    async def run():
        stream._on_committed({"text": "hello world"})
        await asyncio.sleep(0)

    asyncio.run(run())
    assert stream._last_partial_text == ""


def test_is_speaking_initially_false():
    stream = _make_stream()
    assert stream.is_speaking is False


def test_is_speaking_true_after_partial():
    stream = _make_stream()

    async def run():
        stream._on_partial({"text": "hello"})
        await asyncio.sleep(0)

    asyncio.run(run())
    assert stream.is_speaking is True


def test_is_speaking_false_after_committed():
    stream = _make_stream()
    stream.is_speaking = True

    async def run():
        stream._on_committed({"text": "hello world"})
        await asyncio.sleep(0)

    asyncio.run(run())
    assert stream.is_speaking is False
