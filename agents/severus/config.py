import os

SEVERUS_MODEL = "claude-haiku-4-5-20251001"
SILENCE_CEILING_S = 3.0
MAX_TOKENS = 150
_DEFAULT_KB = os.path.join(os.path.dirname(__file__), "..", "..", "nudges.md")
KNOWLEDGE_BANK_PATH = os.environ.get("SEVERUS_KNOWLEDGE_BANK", _DEFAULT_KB)
