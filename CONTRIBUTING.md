# Contributing to Goose

## Development Setup

```bash
git clone https://github.com/your-org/goose.git
cd goose
python3.11 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python setup.py
```

## Running Tests

```bash
# All tests
venv/bin/python -m pytest tests/ -v

# Single file
venv/bin/python -m pytest tests/test_severus.py -v

# Single test
venv/bin/python -m pytest tests/test_severus.py::test_name -v
```

Tests must pass before submitting a PR. Tests that require live API keys are skipped in CI.

## Code Conventions

**Python:**
- Async-first: all I/O is `async`/`await`
- ElevenLabs SDK callbacks are synchronous — bridge to async with `asyncio.get_running_loop().create_task(coro)`
- Anthropic messages must strictly alternate `user`/`assistant` roles
- Do not use `tool_use` for structured output in streaming agents — use line-based text format instead
- Config is read from environment via `server/config.py`; don't read `os.environ` directly in agent code

**JavaScript (extension):**
- Vanilla JS, no build step
- WebSocket reconnection: only `onclose` drives reconnect; never use both `onerror` and `onclose`
- `stopSession(closeWindow)` is the single stop path — don't add inline stop logic elsewhere

## Pull Request Process

1. Fork the repo and create a branch from `main`
2. Make your changes with tests
3. Run the full test suite: `venv/bin/python -m pytest tests/ -v`
4. Open a PR with a clear description of what and why

## Reporting Issues

Open an issue with:
- What you expected to happen
- What actually happened
- Steps to reproduce
- Python version and OS
