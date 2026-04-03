import json
import logging
import time


logger = logging.getLogger(__name__)


class Collector:
    """Collects transcription events from both ElevenLabs streams,
    labels them, and forwards to the extension WebSocket."""

    def __init__(self, websocket, event_bus=None):
        self.websocket = websocket
        self.transcript_log = []
        self.event_bus = event_bus
        self.partial_tab_text: str = ""
        self.tab_word_count: int = 0
        self.tab_stream = None
        self.mic_stream = None
        self._prev_mic_speaking = False
        self._prev_tab_speaking = False

    @property
    def prospect_speaking(self) -> bool:
        return self.tab_stream.is_speaking if self.tab_stream else False

    @property
    def user_speaking(self) -> bool:
        return self.mic_stream.is_speaking if self.mic_stream else False

    async def on_transcription(self, source: str, text: str, is_final: bool):
        """Handle a transcription event from an ElevenLabs stream."""
        msg = {
            "type": "transcript",
            "source": source,
            "text": text,
            "is_final": is_final,
        }

        # Track partial tab text for Listener
        if source == "tab":
            if is_final:
                self.partial_tab_text = ""
                self.tab_word_count += len(text.split())
            else:
                self.partial_tab_text = text

        if is_final:
            self.transcript_log.append({
                "source": source,
                "text": text,
                "timestamp": time.time(),
            })

            if self.event_bus is not None:
                self.event_bus.publish({"source": source, "text": text})

        self._check_speaking_transition(source)

        await self.websocket.send(json.dumps(msg))

    def _check_speaking_transition(self, source: str):
        """Publish speaking_start/speaking_stop events on VAD state changes."""
        if self.event_bus is None:
            return

        if source == "mic" and self.mic_stream:
            current = self.mic_stream.is_speaking
            if current != self._prev_mic_speaking:
                event_type = "speaking_start" if current else "speaking_stop"
                self.event_bus.publish({"type": event_type, "source": "mic"})
                self._prev_mic_speaking = current
        elif source == "tab" and self.tab_stream:
            current = self.tab_stream.is_speaking
            if current != self._prev_tab_speaking:
                event_type = "speaking_start" if current else "speaking_stop"
                self.event_bus.publish({"type": event_type, "source": "tab"})
                self._prev_tab_speaking = current
