import asyncio
import pytest
from server.event_bus import EventBus


def test_subscribe_returns_queue():
    bus = EventBus()
    q = bus.subscribe()
    assert isinstance(q, asyncio.Queue)


def test_publish_delivers_to_all_subscribers():
    bus = EventBus()
    q1 = bus.subscribe()
    q2 = bus.subscribe()
    bus.publish({"source": "mic", "text": "hello"})
    assert q1.get_nowait() == {"source": "mic", "text": "hello"}
    assert q2.get_nowait() == {"source": "mic", "text": "hello"}


def test_publish_drops_event_on_full_queue(caplog):
    bus = EventBus()
    q = bus.subscribe(maxsize=1)
    bus.publish({"source": "mic", "text": "first"})
    bus.publish({"source": "mic", "text": "second"})  # should be dropped
    assert q.qsize() == 1
    assert "full" in caplog.text.lower()


def test_independent_queues():
    """One subscriber's full queue doesn't block others."""
    bus = EventBus()
    q_small = bus.subscribe(maxsize=1)
    q_large = bus.subscribe(maxsize=10)
    bus.publish({"source": "tab", "text": "a"})
    bus.publish({"source": "tab", "text": "b"})  # q_small drops this
    assert q_large.qsize() == 2
    assert q_small.qsize() == 1
