# SpeakEasy Extension — Robustness & UX Improvements (Phase 2)

**Date:** 2026-03-17
**Status:** Approved
**Scope:** WebSocket reconnection with backoff, connection race fix, mic/tab stream failure handling, reconnection UI, keyboard shortcuts. No new features.

## Context

Phase 1 delivered the visual revamp (Sauron → SpeakEasy, earth-tone palette). Phase 2 hardens the extension against real-world failure scenarios and adds basic UX conveniences. The popup is a 480x300 Chrome MV3 window running vanilla JS with no build step.

## Design Decisions

### 1. WebSocket Reconnection with Exponential Backoff

**Current:** On `ws.onclose` while recording, retries after fixed 3s. `onerror` only shows an error, no retry.

**New:**
- Track `reconnectAttempts` counter (starts at 0)
- **Only `onclose` drives reconnection** — in browsers, `onerror` always fires immediately before `onclose`. To avoid double-firing (two timers, double-incremented counter), `onerror` should only log/display the error. `onclose` is the single reconnection trigger.
- On `onclose` while recording: calculate delay as `min(3000 * 2^attempts, 15000)`, schedule reconnect, increment counter
- On successful `onopen`: reset `reconnectAttempts` to 0, clear RECONNECTING state, restore LIVE UI
- **Give-up:** After 8 attempts (~96s of retries: 3+6+12+15+15+15+15+15), stop retrying
- On give-up: call `stopSession(false)` (see Section 4 refactor), show system message `[Connection lost — server unreachable]`
- On `onclose` while NOT recording: no reconnect (clean shutdown)

**UI during reconnection:**
- Status changes to RECONNECTING (new CSS class with faster-pulsing amber dot)
- System message in transcript: `[Connection lost — reconnecting...]`
- On recovery: status back to LIVE, system message: `[Connection restored]`
- On give-up: status to OFFLINE, system message: `[Connection lost — server unreachable]`

### 2. Fix WebSocket Connection Race + Dual-Mode Connect

**Current:** After `connectWebSocket()`, the start handler polls with `setInterval` every 100ms for up to 5s to check `ws.readyState === OPEN`.

**New:** `connectWebSocket()` has two modes controlled by a parameter:

- **Initial connect** (`connectWebSocket(false)` or default): returns a Promise that resolves on `onopen`, rejects on `onerror`/5s timeout. `btnStart` handler `await`s it directly — no polling loop. On failure, the Promise rejects and the caller shows an error. No automatic reconnection.
- **Reconnect** (`connectWebSocket(true)`): does NOT return a Promise. Sets up the WebSocket with `onclose` wired to the backoff reconnection logic from Section 1. `onopen` restores LIVE state.

The `isReconnect` flag determines which `onclose`/`onopen` behavior is attached. Initial connect attaches the reconnection-aware handlers after success (so subsequent drops trigger backoff). Reconnect calls wire them immediately.

### 3. Handle Mic Stream Ending Mid-Session

**Current:** If mic stream ends unexpectedly (permission revoked, device disconnect), worklet silently stops. No feedback.

**New:**
- Listen for `ended` event on mic stream's audio track: `micStream.getAudioTracks()[0].onended`
- When fired: show system message `[Mic disconnected — tab-only mode]`
- Clean up: call `micContext.close()` (this implicitly stops all connected AudioWorklet nodes — no need to disconnect manually), then null both `micContext` and `micStream`
- Session continues with tab audio only — no full stop

### 4. Handle Target Tab Closing Mid-Session

**Current:** If captured tab closes, offscreen stream ends silently. Popup keeps running with no tab audio.

**New in `offscreen.js`:**
- Listen for `ended` event on tab stream's audio track: `tabStream.getAudioTracks()[0].onended`
- When fired: send `{ type: "error", message: "tab-closed" }` over BroadcastChannel

**New in `popup.js`:**
- Handle `"tab-closed"` error from BroadcastChannel
- Show system message `[Target tab closed — recording stopped]`
- Call `stopSession(false)` — does NOT close the window, lets user read transcript

**Refactor: Extract `stopSession(closeWindow = true)`**

The current `btnStop` click handler contains inline stop logic ending with `window.close()`. Refactor this into a reusable `stopSession(closeWindow)` function:
- Sends `{ type: "stop" }` over WebSocket
- Sends `stop-capture` to background
- Cleans up mic stream and context
- Sets `isRecording = false`, closes WebSocket
- Calls `setIdleUI()`
- If `closeWindow` is true, calls `window.close()`

`btnStop` click handler calls `stopSession(true)`. Tab-closed handler and give-up handler call `stopSession(false)`.

**Give-up UI state:** After `stopSession(false)` runs, `setIdleUI()` shows the START button and hides STOP. This is correct — the session is over, and the user can start a new one or close with Escape.

### 5. Keyboard Shortcuts

- **Space / Enter** — toggle start/stop. If idle → start. If recording → stop.
- **Escape** — close the popup window (`window.close()`)
- Attached via `document.addEventListener("keydown", ...)` in `popup.js`
- Guard: `if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return` — future-proofing
- Space handler must call `e.preventDefault()` to prevent scroll behavior

### 6. CSS: Reconnecting State & System Messages

**`.status.reconnecting`:**
- Same flex layout as `.status.live` — uses the same `::before` pseudo-element for the dot + `textContent` for the label (set via `statusEl.className = "status reconnecting"; statusEl.textContent = "RECONNECTING"` in a new `setReconnectingUI()` function)
- Dot color: `rgba(210, 170, 100, 0.5)` (slightly more orange than LIVE)
- Faster pulse: 1s cycle via a separate `reconnect-glow` keyframe (vs LIVE's 2s `glow`) — feels urgent
- Text: "RECONNECTING"
- Buttons remain unchanged during RECONNECTING (STOP still visible — user can stop during reconnection)

**`.system-msg`:**
- Centered text, no timestamp, no label
- Color: `rgba(245, 235, 220, 0.3)` — faint cream
- Font: `font-size: 11px`, `font-style: italic`
- Visually distinct from transcript entries and error messages

## Files Changed

| File | Type of change |
|------|---------------|
| `popup.js` | Refactor stop logic into `stopSession(closeWindow)`, reconnection with backoff, dual-mode `connectWebSocket(isReconnect)`, mic `ended` handler, tab-closed handler, keyboard shortcuts, `showSystemMessage()` helper, `setReconnectingUI()` function |
| `popup.css` | Add `.status.reconnecting` styles, `.system-msg` styles, `reconnect-glow` keyframe |
| `offscreen.js` | Add tab stream `ended` listener, send `tab-closed` error over BroadcastChannel |

## What's NOT Changing

- Audio capture pipeline (mic + tab PCM processing)
- Suggestion toast streaming protocol
- `pcm-processor.js` — untouched
- `background.js` — untouched
- `popup.html` — untouched (system messages are created dynamically in JS)
- `manifest.json` — untouched
