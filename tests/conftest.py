import pytest


@pytest.fixture
def speaker_env(monkeypatch):
    monkeypatch.setenv("USER_SPEAKER", "TestUser")
    monkeypatch.setenv("INDUSTRY", "TestIndustry")
