from typing import Callable, Awaitable

from server.streams.base import BaseElevenLabsStream
from server.streams.config import MIC_AUDIO_OPTIONS


class MicStream(BaseElevenLabsStream):
    """ElevenLabs STT stream for mic (user) audio.
    Uses conservative VAD to avoid false commits."""

    def __init__(
        self,
        on_transcription: Callable[[str, str, bool], Awaitable[None]],
        api_key: str,
    ):
        super().__init__(
            source="mic",
            on_transcription=on_transcription,
            api_key=api_key,
            audio_options=MIC_AUDIO_OPTIONS,
        )
