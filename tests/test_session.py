import asyncio
import base64
from unittest.mock import AsyncMock, patch, MagicMock

from server.session import Session


def test_session_init():
    ws = AsyncMock()
    session = Session(ws)
    assert session.websocket is ws
    assert session.tab_stream is None
    assert session.mic_stream is None
    assert session.collector is not None
    assert hasattr(session, 'event_bus')


@patch("server.session.Severus")
@patch("server.session.MicStream")
@patch("server.session.TabStream")
def test_session_start_creates_two_streams(MockTabStream, MockMicStream, MockWhisperer):
    ws = AsyncMock()
    mock_tab = AsyncMock()
    mock_mic = AsyncMock()
    MockTabStream.return_value = mock_tab
    MockMicStream.return_value = mock_mic
    mock_agent = AsyncMock()
    MockWhisperer.return_value = mock_agent

    session = Session(ws)
    asyncio.run(session.start())

    MockTabStream.assert_called_once()
    MockMicStream.assert_called_once()
    mock_tab.connect.assert_called_once()
    mock_mic.connect.assert_called_once()


@patch("server.session.Severus")
@patch("server.session.MicStream")
@patch("server.session.TabStream")
def test_session_send_audio_routes_tab_to_tab_stream(MockTabStream, MockMicStream, MockWhisperer):
    ws = AsyncMock()
    session = Session(ws)

    tab_stream = AsyncMock()
    mic_stream = AsyncMock()

    session.tab_stream = tab_stream
    session.mic_stream = mic_stream

    pcm_b64 = base64.b64encode(b"\x00\x01" * 100).decode()
    asyncio.run(session.send_audio("tab", pcm_b64))

    tab_stream.send_audio.assert_called_once()
    mic_stream.send_audio.assert_not_called()


@patch("server.session.Severus")
@patch("server.session.MicStream")
@patch("server.session.TabStream")
def test_session_send_audio_routes_mic_to_mic_stream(MockTabStream, MockMicStream, MockWhisperer):
    ws = AsyncMock()
    session = Session(ws)

    tab_stream = AsyncMock()
    mic_stream = AsyncMock()

    session.tab_stream = tab_stream
    session.mic_stream = mic_stream

    pcm_b64 = base64.b64encode(b"\x00\x01" * 100).decode()
    asyncio.run(session.send_audio("mic", pcm_b64))

    mic_stream.send_audio.assert_called_once()
    tab_stream.send_audio.assert_not_called()


@patch("server.session.Severus")
@patch("server.session.MicStream")
@patch("server.session.TabStream")
def test_session_stop_closes_streams(MockTabStream, MockMicStream, MockWhisperer):
    ws = AsyncMock()
    session = Session(ws)

    tab_stream = AsyncMock()
    mic_stream = AsyncMock()
    session.tab_stream = tab_stream
    session.mic_stream = mic_stream

    asyncio.run(session.stop())

    tab_stream.close.assert_called_once()
    mic_stream.close.assert_called_once()


@patch("server.session.Severus")
@patch("server.session.MicStream")
@patch("server.session.TabStream")
def test_session_start_creates_whisperer(MockTabStream, MockMicStream, MockWhisperer):
    ws = AsyncMock()
    MockTabStream.return_value = AsyncMock()
    MockMicStream.return_value = AsyncMock()
    mock_agent = AsyncMock()
    MockWhisperer.return_value = mock_agent

    session = Session(ws)
    asyncio.run(session.start())

    MockWhisperer.assert_called_once()
    assert session.whisperer_task is not None


@patch("server.session.Severus")
@patch("server.session.MicStream")
@patch("server.session.TabStream")
def test_session_stop_cancels_whisperer(MockTabStream, MockMicStream, MockWhisperer):
    ws = AsyncMock()
    MockTabStream.return_value = AsyncMock()
    MockMicStream.return_value = AsyncMock()
    mock_agent = AsyncMock()
    MockWhisperer.return_value = mock_agent

    session = Session(ws)
    asyncio.run(session.start())

    async def _run_stop_test():
        async def _hang():
            await asyncio.sleep(999)

        real_task = asyncio.create_task(_hang())
        session.whisperer_task = real_task

        await session.stop()

        assert real_task.cancelled()

    asyncio.run(_run_stop_test())


@patch("server.session.LongMonologueDetector")
@patch("server.session.MinervaAgent")
@patch("server.session.Severus")
@patch("server.session.MicStream")
@patch("server.session.TabStream")
def test_session_start_creates_minerva(MockTabStream, MockMicStream, MockWhisperer, MockMinerva, MockDetector):
    ws = AsyncMock()
    MockTabStream.return_value = AsyncMock()
    MockMicStream.return_value = AsyncMock()
    MockWhisperer.return_value = AsyncMock()
    MockMinerva.return_value = AsyncMock()
    MockDetector.return_value = MagicMock()

    session = Session(ws)
    asyncio.run(session.start())

    MockDetector.assert_called_once()
    MockMinerva.assert_called_once()
    call_kwargs = MockMinerva.call_args[1]
    assert call_kwargs["websocket"] is ws
    assert call_kwargs["collector"] is session.collector
    assert isinstance(call_kwargs["detectors"], list)
    assert len(call_kwargs["detectors"]) == 1
    assert session.minerva_task is not None


def test_collector_receives_stream_references():
    ws = AsyncMock()
    session = Session(ws)
    assert session.collector.tab_stream is session.tab_stream
    assert session.collector.mic_stream is session.mic_stream
