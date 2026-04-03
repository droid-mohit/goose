import asyncio
import base64
import json
import logging
from typing import Optional

from server.collector import Collector
from server.event_bus import EventBus
from server.config import (
    ELEVENLABS_API_KEY,
    INDUSTRY,
    USER_SPEAKER,
)
from agents.severus.config import KNOWLEDGE_BANK_PATH
from server.streams import TabStream, MicStream
from agents.severus.severus import Severus
from agents.minerva.minerva import MinervaAgent
from agents.minerva.config import MINERVA_MODEL, MONOLOGUE_THRESHOLD
from agents.minerva.detectors.long_monologue import LongMonologueDetector

logger = logging.getLogger(__name__)


class Session:
    """Manages one active transcription session."""

    def __init__(self, websocket):
        self.websocket = websocket
        self.event_bus = EventBus()
        self.collector = Collector(websocket, event_bus=self.event_bus)
        self.tab_stream: Optional[TabStream] = None
        self.mic_stream: Optional[MicStream] = None
        self.whisperer: Optional[Severus] = None
        self.whisperer_task: Optional[asyncio.Task] = None
        self.minerva: Optional[MinervaAgent] = None
        self.minerva_task: Optional[asyncio.Task] = None

    async def start(self):
        """Open ElevenLabs connections and start the whisperer agents."""
        self.tab_stream = TabStream(
            on_transcription=self.collector.on_transcription,
            api_key=ELEVENLABS_API_KEY,
        )
        self.mic_stream = MicStream(
            on_transcription=self.collector.on_transcription,
            api_key=ELEVENLABS_API_KEY,
        )
        self.collector.tab_stream = self.tab_stream
        self.collector.mic_stream = self.mic_stream
        try:
            await self.tab_stream.connect()
            await self.mic_stream.connect()
        except ConnectionError as e:
            logger.error(f"ElevenLabs connection failed: {e}")
            await self.websocket.send(json.dumps({
                "type": "error",
                "message": "Transcription service unavailable",
            }))
            return

        whisperer_queue = self.event_bus.subscribe()
        self.whisperer = Severus(
            queue=whisperer_queue,
            websocket=self.websocket,
            collector=self.collector,
            user_speaker=USER_SPEAKER,
            industry=INDUSTRY,
            knowledge_bank_path=KNOWLEDGE_BANK_PATH,
        )
        self.whisperer_task = asyncio.create_task(self.whisperer.run())

        minerva_queue = self.event_bus.subscribe()
        detector = LongMonologueDetector(
            model=MINERVA_MODEL,
            threshold=MONOLOGUE_THRESHOLD,
        )
        self.minerva = MinervaAgent(
            queue=minerva_queue,
            websocket=self.websocket,
            collector=self.collector,
            detectors=[detector],
            model=MINERVA_MODEL,
            user_speaker=USER_SPEAKER,
            industry=INDUSTRY,
        )
        self.minerva_task = asyncio.create_task(self.minerva.run())

        logger.info("Session started with tab + mic streams + whisperer + minerva")

    async def send_audio(self, source: str, data_b64: str):
        """Demux audio by source and forward to the correct stream."""
        pcm_data = base64.b64decode(data_b64)
        if source == "tab" and self.tab_stream:
            await self.tab_stream.send_audio(pcm_data)
        elif source == "mic" and self.mic_stream:
            await self.mic_stream.send_audio(pcm_data)

    async def stop(self):
        """Cancel minerva and whisperer, then close both ElevenLabs streams."""
        if self.minerva_task and not self.minerva_task.done():
            self.minerva_task.cancel()
            try:
                await self.minerva_task
            except asyncio.CancelledError:
                pass
        if self.whisperer_task and not self.whisperer_task.done():
            self.whisperer_task.cancel()
            try:
                await self.whisperer_task
            except asyncio.CancelledError:
                pass
        if self.tab_stream:
            await self.tab_stream.close()
        if self.mic_stream:
            await self.mic_stream.close()
        logger.info("Session stopped")
