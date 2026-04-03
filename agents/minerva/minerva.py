import asyncio
import json
import logging

from agents.minerva.issues import DetectionContext, Issue

logger = logging.getLogger(__name__)


class MinervaAgent:
    """Async watchdog agent that dispatches transcript events to
    registered IssueDetector instances and sends signals to the extension."""

    def __init__(self, queue, websocket, collector, detectors,
                 model, user_speaker, industry):
        self.queue = queue
        self.websocket = websocket
        self.collector = collector
        self.detectors = detectors
        self.model = model
        self.user_speaker = user_speaker
        self.industry = industry

        # Wire callbacks for detectors that support proactive signaling
        for detector in self.detectors:
            if hasattr(detector, "set_callbacks"):
                detector.set_callbacks(
                    signal_callback=self._send_signal,
                    context_callback=self._build_context,
                )

    async def run(self):
        logger.info("Minerva agent started")
        try:
            while True:
                event = await self.queue.get()
                event_type = event.get("type")
                if event_type in ("speaking_start", "speaking_stop"):
                    logger.info(f"Minerva speaking event: {event_type} source={event['source']}")
                    for detector in self.detectors:
                        await detector.on_event(event, self._build_context())
                    continue
                logger.info(f"Minerva event: source={event['source']}, text={event['text'][:50]}")
                for detector in self.detectors:
                    result = await detector.on_event(event, self._build_context())
                    if result is not None:
                        logger.info(f"Minerva detected issue: {result.name}")
                        await self._send_signal(result)
        except asyncio.CancelledError:
            logger.info("Minerva agent cancelled")
            raise

    def _build_context(self) -> DetectionContext:
        return DetectionContext(
            transcript_log=self.collector.transcript_log,
            user_speaker=self.user_speaker,
            industry=self.industry,
            prospect_speaking=bool(self.collector.partial_tab_text),
            user_speaking=self.collector.user_speaking,
        )

    async def _send_signal(self, issue: Issue):
        msg = {
            "type": "issue",
            "code": issue.name,
            "label": issue.value,
        }
        await self.websocket.send(json.dumps(msg))
        logger.info(f"Issue signal sent: {issue.name}")
