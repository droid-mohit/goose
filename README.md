# Goose

A real-time AI wingman for sales and negotiation calls.

Goose listens to both sides of a call — your microphone and the other party via tab audio — and streams live coaching suggestions as you speak. It tells you when to talk, what to say, and flags when you're monologuing.

## Prerequisites

- Python 3.11+
- Google Chrome
- [Anthropic API key](https://console.anthropic.com/)
- [ElevenLabs API key](https://elevenlabs.io/)

## Quickstart

```bash
# 1. Clone and install
git clone https://github.com/your-org/goose.git
cd goose
python3.11 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 2. Configure
python setup.py

# 3. Start the server
python -m server

# 4. Load the Chrome extension
# Open chrome://extensions → Enable Developer mode → Load unpacked → select extension/
```

Open the extension popup, click Start, and join your call.

## Docs

- [Architecture](docs/architecture.md)
- [Extension Setup](docs/extension-setup.md)
- [Configuration](docs/configuration.md)
- [Contributing](CONTRIBUTING.md)

## License

MIT — see [LICENSE](LICENSE).
