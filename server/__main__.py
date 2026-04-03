import asyncio
import logging
import sys

import websockets

from server.config import WS_HOST, WS_PORT, USER_SPEAKER, INDUSTRY
from server.handler import handle_connection

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")


def _validate_config():
    missing = []
    if not USER_SPEAKER:
        missing.append("USER_SPEAKER")
    if not INDUSTRY:
        missing.append("INDUSTRY")
    if missing:
        print(f"Missing required config: {', '.join(missing)}")
        print("Run: python setup.py")
        sys.exit(1)


async def main():
    _validate_config()
    async with websockets.serve(handle_connection, WS_HOST, WS_PORT):
        print(f"Goose server listening on ws://{WS_HOST}:{WS_PORT}")
        await asyncio.Future()  # run forever


if __name__ == "__main__":
    asyncio.run(main())
