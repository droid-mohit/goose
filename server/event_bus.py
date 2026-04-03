import asyncio
import logging

logger = logging.getLogger(__name__)


class EventBus:
    """In-memory pub/sub fanout for transcript events."""

    def __init__(self):
        self._subscribers: list[asyncio.Queue] = []

    def subscribe(self, maxsize: int = 256) -> asyncio.Queue:
        q = asyncio.Queue(maxsize=maxsize)
        self._subscribers.append(q)
        return q

    def publish(self, event: dict):
        for q in self._subscribers:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                logger.warning("Subscriber queue full, dropping event")
