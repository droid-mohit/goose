import os
from unittest.mock import patch

from agents.severus.prompts import build_system_prompt, load_knowledge_bank


def test_build_system_prompt_contains_user_speaker():
    prompt = build_system_prompt(user_speaker="TestUser", industry="TestIndustry")
    assert "TestUser" in prompt


def test_build_system_prompt_contains_industry():
    prompt = build_system_prompt(user_speaker="TestUser", industry="TestIndustry")
    assert "TestIndustry" in prompt


def test_build_system_prompt_contains_action_format():
    prompt = build_system_prompt(user_speaker="TestUser", industry="TestIndustry")
    assert "ACTION:" in prompt
    assert "SPEECH:" in prompt
    assert "REASONING:" in prompt


def test_build_system_prompt_includes_knowledge_bank():
    prompt = build_system_prompt(
        user_speaker="TestUser", industry="TestIndustry", knowledge_bank="Handle budget: reframe as ROI"
    )
    assert "Handle budget: reframe as ROI" in prompt


def test_build_system_prompt_without_knowledge_bank():
    prompt = build_system_prompt(user_speaker="TestUser", industry="TestIndustry")
    assert "No playbook loaded" in prompt


def test_load_knowledge_bank_returns_empty_when_no_path():
    with patch.dict(os.environ, {}, clear=True):
        result = load_knowledge_bank(None)
    assert result == ""


def test_load_knowledge_bank_reads_file(tmp_path):
    kb_file = tmp_path / "kb.md"
    kb_file.write_text("# Playbook\n- Handle objections")
    result = load_knowledge_bank(str(kb_file))
    assert "Handle objections" in result


def test_load_knowledge_bank_returns_empty_for_missing_file():
    result = load_knowledge_bank("/nonexistent/path.md")
    assert result == ""
