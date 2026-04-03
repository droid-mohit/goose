import importlib

from server.config import WS_HOST, WS_PORT, ELEVENLABS_API_KEY
from server.config import ANTHROPIC_MODEL
from agents.severus.config import SEVERUS_MODEL, SILENCE_CEILING_S, MAX_TOKENS, KNOWLEDGE_BANK_PATH
from agents.minerva.config import MINERVA_MODEL, MONOLOGUE_THRESHOLD


def test_server_config_defaults():
    assert WS_HOST == "localhost"
    assert WS_PORT == 8765
    assert isinstance(ELEVENLABS_API_KEY, str)


def test_server_agent_config_from_env(speaker_env):
    # speaker_env fixture (conftest.py) sets USER_SPEAKER=TestUser, INDUSTRY=TestIndustry
    import server.config as cfg
    importlib.reload(cfg)
    assert cfg.USER_SPEAKER == "TestUser"
    assert cfg.INDUSTRY == "TestIndustry"


def test_server_agent_config_empty_without_env(monkeypatch):
    monkeypatch.delenv("USER_SPEAKER", raising=False)
    monkeypatch.delenv("INDUSTRY", raising=False)
    import server.config as cfg
    importlib.reload(cfg)
    assert cfg.USER_SPEAKER == ""
    assert cfg.INDUSTRY == ""


def test_severus_config_defaults():
    assert SEVERUS_MODEL == "claude-haiku-4-5-20251001"
    assert SILENCE_CEILING_S == 3.0
    assert MAX_TOKENS == 150
    assert KNOWLEDGE_BANK_PATH.endswith("nudges.md")


def test_minerva_config_defaults():
    assert MINERVA_MODEL == "claude-haiku-4-5-20251001"
    assert MONOLOGUE_THRESHOLD == 20.0
