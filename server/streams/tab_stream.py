from typing import Callable, Awaitable

from server.streams.base import BaseElevenLabsStream
from server.streams.config import TAB_AUDIO_OPTIONS


class TabStream(BaseElevenLabsStream):
    """ElevenLabs STT stream for tab (prospect) audio.
    Uses aggressive VAD for fast commits."""

    def __init__(
        self,
        on_transcription: Callable[[str, str, bool], Awaitable[None]],
        api_key: str,
    ):
        super().__init__(
            source="tab",
            on_transcription=on_transcription,
            api_key=api_key,
            audio_options=TAB_AUDIO_OPTIONS,
        )
