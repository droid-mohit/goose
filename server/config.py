import os

from dotenv import load_dotenv

load_dotenv()

WS_HOST = os.environ.get("WS_HOST", "localhost")
WS_PORT = int(os.environ.get("WS_PORT", "8765"))
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY", "")
ANTHROPIC_MODEL = "claude-sonnet-4-20250514"
USER_SPEAKER = os.environ.get("USER_SPEAKER", "")
INDUSTRY = os.environ.get("INDUSTRY", "")
