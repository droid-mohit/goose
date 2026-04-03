import asyncio
import base64
import logging
from typing import Callable, Awaitable, Optional

from elevenlabs import ElevenLabs, RealtimeAudioOptions, RealtimeEvents
from elevenlabs.realtime.connection import RealtimeConnection

logger = logging.getLogger(__name__)


class BaseElevenLabsStream:
    """Shared ElevenLabs SDK logic for streaming STT."""

    def __init__(
        self,
        source: str,
        on_transcription: Callable[[str, str, bool], Awaitable[None]],
        api_key: str,
        audio_options: RealtimeAudioOptions,
    ):
        self.source = source
        self.on_transcription = on_transcription
        self.api_key = api_key
        self.audio_options = audio_options
        self._connection: Optional[RealtimeConnection] = None
        self._last_partial_text = ""
        self.is_speaking = False

    async def connect(self):
        """Open connection to ElevenLabs STT via SDK.
        Raises ConnectionError if connection fails."""
        try:
            client = ElevenLabs(api_key=self.api_key)
            self._connection = await client.speech_to_text.realtime.connect(
                self.audio_options
            )
            self._connection.on(
                RealtimeEvents.PARTIAL_TRANSCRIPT, self._on_partial
            )
            self._connection.on(
                RealtimeEvents.COMMITTED_TRANSCRIPT, self._on_committed
            )
            self._connection.on(
                RealtimeEvents.COMMITTED_TRANSCRIPT_WITH_TIMESTAMPS,
                self._on_committed,
            )
        except Exception as e:
            raise ConnectionError(
                f"ElevenLabs STT connection failed for {self.source}: {e}"
            )
        logger.info(f"ElevenLabs STT connected for source={self.source}")

    def _on_partial(self, data: dict):
        """Handle partial transcript from SDK (sync callback)."""
        self.is_speaking = True
        text = data.get("text", "")
        if text and text != self._last_partial_text:
            self._last_partial_text = text
            logger.info(f"[{self.source}] partial: {text}")
            asyncio.get_running_loop().create_task(
                self.on_transcription(self.source, text, False)
            )

    def _on_committed(self, data: dict):
        """Handle committed transcript from SDK (sync callback)."""
        self.is_speaking = False
        text = data.get("text", "")
        if text:
            logger.info(f"[{self.source}] FINAL: {text}")
            self._last_partial_text = ""
            asyncio.get_running_loop().create_task(
                self.on_transcription(self.source, text, True)
            )

    async def send_audio(self, pcm_data: bytes):
        """Send a PCM audio chunk to ElevenLabs."""
        if self._connection is None:
            return
        await self._connection.send({
            "audio_base_64": base64.b64encode(pcm_data).decode(),
            "sample_rate": 16000,
        })

    async def close(self):
        """Close the ElevenLabs connection."""
        if self._connection:
            await self._connection.close()
            self._connection = None
        logger.info(f"ElevenLabs STT closed for source={self.source}")
