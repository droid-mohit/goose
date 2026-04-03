import asyncio
import json
from unittest.mock import AsyncMock, patch, MagicMock

from server.handler import handle_connection


class AsyncIterFromList:
    """Wrap a list into an async iterator for mocking websocket."""
    def __init__(self, items):
        self._items = iter(items)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._items)
        except StopIteration:
            raise StopAsyncIteration


@patch("server.handler.Session")
def test_handle_start_message_calls_session_start(MockSession):
    mock_session = AsyncMock()
    MockSession.return_value = mock_session

    ws = AsyncIterFromList([json.dumps({"type": "start", "tabId": 123})])

    asyncio.run(handle_connection(ws))

    mock_session.start.assert_called_once()


@patch("server.handler.Session")
def test_handle_audio_message_calls_send_audio(MockSession):
    mock_session = AsyncMock()
    MockSession.return_value = mock_session

    ws = AsyncIterFromList([
        json.dumps({"type": "audio", "source": "tab", "data": "AQID"}),
    ])

    asyncio.run(handle_connection(ws))

    mock_session.send_audio.assert_called_once_with("tab", "AQID")


@patch("server.handler.Session")
def test_handle_stop_message_calls_session_stop(MockSession):
    mock_session = AsyncMock()
    MockSession.return_value = mock_session

    ws = AsyncIterFromList([json.dumps({"type": "stop"})])

    asyncio.run(handle_connection(ws))

    mock_session.stop.assert_called_once()
