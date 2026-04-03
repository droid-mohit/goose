# Goose Extension

Goose — Chrome extension (Manifest V3) for real-time dual-stream audio capture, transcription display, and conversation coaching.

## Architecture

Three-layer design following Chrome MV3 constraints:

- `background.js` — Service worker. Opens popup window with `tabId` param, brokers `start-capture`/`stop-capture` messages, manages offscreen document lifecycle, obtains `tabCapture` stream IDs.
- `offscreen.js` — Offscreen document for tab audio capture. Receives stream ID from background, captures tab audio via `getUserMedia` with `chromeMediaSource: "tab"`, downsamples to 16 kHz PCM via `AudioWorkletNode`, sends PCM chunks over `BroadcastChannel("goose-audio")`. Also pipes tab audio to a playback `AudioContext` so the user still hears it.
- `popup.js` — UI + mic capture + WebSocket client. Captures mic via `getUserMedia`, downsamples to 16 kHz PCM, receives tab PCM from `BroadcastChannel`, sends both streams as base64 JSON over WebSocket to `ws://localhost:8765`. Renders live transcript and streaming suggestion toasts.
- `pcm-processor.js` — `AudioWorkletProcessor` that downsamples from input sample rate to 16 kHz and emits batches of 1600 samples (100 ms) as `Int16Array` PCM buffers.
- `popup.html` / `popup.css` — Warm earth-tone UI with transcript area, status indicator, start/stop controls, and suggestion toast overlay.
- `offscreen.html` — Minimal shell that loads `offscreen.js`.

## Data flow

```
Tab audio ──▸ background (streamId) ──▸ offscreen (PCM) ──BroadcastChannel──▸ popup ──WebSocket──▸ server
Mic audio ──▸ popup (PCM) ──────────────────────────────────────────────────▸ popup ──WebSocket──▸ server
Server ──WebSocket──▸ popup (transcript + suggestion messages)
```

## Key conventions

- Audio format: 16 kHz mono PCM16 (Int16Array), base64-encoded in JSON `{ type: "audio", source: "mic"|"tab", data: "<b64>" }`
- WebSocket messages: `start`, `stop`, `audio`, `transcript`, `suggestion`, `error`
- Suggestion entries: stream via `suggestion_start` (with `action`) → `suggestion_token` → `suggestion_done` protocol
- Suggestion CSS: `.suggestion-entry` with `[data-action]` attribute selectors for color-coding (SPEAK=green, ASK=yellow, WAIT=red)
- Typing indicators: shown on partial transcripts, cleared on final or after 3 s timeout
- Popup window: 480x300px (wide/short), opened via `chrome.windows.create()` in background.js
- Transcript labels: mic source → "YOU", tab source → "PROSPECT" (CSS classes: `.you`, `.prospect`)
- Design system: muted earth-tone palette (warm brown bg, copper/gold accents, cream text). Green used for SPEAK suggestions only. See `extension/docs/` for specs.
- WebSocket: exponential backoff reconnection (3s→15s cap, max 8 attempts). Only `onclose` drives reconnection.
- Keyboard: Space/Enter toggles start/stop, Escape closes window

## Gotchas

- Offscreen documents cannot show permission prompts — mic capture must happen in popup.js (a visible page)
- `tabCapture.getMediaStreamId` requires the `tabCapture` permission and must be called from the background service worker
- The popup is opened as a standalone window (not browser action popup) so it persists while recording
- `BroadcastChannel` is used instead of `chrome.runtime.sendMessage` for audio data because message passing has overhead and size limits
- PCM processor runs at `AudioWorklet` thread — `postMessage` transfers the buffer (zero-copy via Transferable)
- WebSocket `onerror` always fires before `onclose` in browsers — only use `onclose` to trigger reconnection, never both
- Removing DOM elements referenced in JS (e.g., `.eye` div) must be done atomically with JS cleanup to avoid null-reference crashes
- `stopSession(closeWindow)` is the single stop path — both `btnStop` and error handlers use it. Do not add inline stop logic.