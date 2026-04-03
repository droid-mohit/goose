#!/usr/bin/env python3
"""Interactive first-run setup: prompts for required config and writes .env"""
import os
import sys


ENV_FILE = os.path.join(os.path.dirname(__file__), ".env")

FIELDS = [
    {
        "key": "USER_SPEAKER",
        "prompt": "Your name (used to label your voice in transcripts)",
        "required": True,
        "default": None,
    },
    {
        "key": "INDUSTRY",
        "prompt": "Your industry (e.g. SaaS, Healthcare, FinTech)",
        "required": True,
        "default": None,
    },
    {
        "key": "ANTHROPIC_API_KEY",
        "prompt": "Anthropic API key",
        "required": True,
        "default": None,
    },
    {
        "key": "ELEVENLABS_API_KEY",
        "prompt": "ElevenLabs API key",
        "required": True,
        "default": None,
    },
    {
        "key": "WS_HOST",
        "prompt": "WebSocket host",
        "required": False,
        "default": "localhost",
    },
    {
        "key": "WS_PORT",
        "prompt": "WebSocket port",
        "required": False,
        "default": "8765",
    },
    {
        "key": "SEVERUS_KNOWLEDGE_BANK",
        "prompt": "Path to knowledge bank file",
        "required": False,
        "default": "nudges.md",
    },
]


def _prompt(field: dict) -> str:
    label = field["prompt"]
    default = field["default"]
    if default:
        label = f"{label} [{default}]"
    while True:
        value = input(f"{label}: ").strip()
        if not value and default is not None:
            return default
        if value:
            return value
        if field["required"]:
            print("  This field is required.")


def main():
    if os.path.exists(ENV_FILE):
        answer = input(".env already exists. Reconfigure? [y/N] ").strip().lower()
        if answer != "y":
            print("Setup skipped.")
            sys.exit(0)

    print("\nGoose Setup\n" + "-" * 40)
    values = {}
    for field in FIELDS:
        values[field["key"]] = _prompt(field)

    with open(ENV_FILE, "w") as f:
        for key, value in values.items():
            f.write(f"{key}={value}\n")

    print(f"\n.env written to {ENV_FILE}")
    print("Next step: python -m server")


if __name__ == "__main__":
    main()
