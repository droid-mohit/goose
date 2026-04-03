import json
import logging

from server.session import Session

logger = logging.getLogger(__name__)


async def handle_connection(websocket):
    """Handle a single WebSocket connection from the extension."""
    session = Session(websocket)
    logger.info("Extension connected")
    stopped = False

    try:
        async for message in websocket:
            msg = json.loads(message)
            msg_type = msg.get("type")

            if msg_type == "start":
                await session.start()
            elif msg_type == "audio":
                await session.send_audio(msg["source"], msg["data"])
            elif msg_type == "stop":
                await session.stop()
                stopped = True
    except Exception as e:
        logger.error(f"Connection error: {e}")
    finally:
        if not stopped:
            await session.stop()
        logger.info("Extension disconnected")
