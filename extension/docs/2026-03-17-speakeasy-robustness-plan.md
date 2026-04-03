# SpeakEasy Robustness & UX (Phase 2) — Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden the Chrome extension against WebSocket drops, mic/tab stream failures, and add keyboard shortcuts — all without changing the audio pipeline or suggestion protocol.

**Architecture:** Inline improvements to `popup.js` (refactor stop logic, dual-mode WebSocket connect, backoff reconnection, stream ended handlers, keyboard listener), small CSS additions to `popup.css`, and a minor change to `offscreen.js` for tab-closed detection.

**Tech Stack:** Vanilla JS, CSS (Chrome MV3 extension — no build step)

**Spec:** `extension/docs/2026-03-17-speakeasy-robustness-design.md`

**Important:** Do NOT commit any changes. Per project CLAUDE.md, commits are always done by a human.

**Important:** This plan uses descriptive anchors (e.g., "after the `clearError()` function") rather than line numbers, because earlier tasks insert code that shifts line numbers for later tasks. Always search for the anchor text to find the correct insertion point.

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `extension/popup.css` | Modify | Add `.status.reconnecting`, `.system-msg`, `reconnect-glow` keyframe |
| `extension/popup.js` | Modify | Refactor stop, dual-mode connect, backoff, mic/tab handlers, keyboard shortcuts |
| `extension/offscreen.js` | Modify | Add tab stream `ended` listener |

---

### Task 1: Add CSS for reconnecting state and system messages

**Files:**
- Modify: `extension/popup.css`

- [ ] **Step 1: Add `.status.reconnecting` styles**

Find the closing brace of the `.status.live::before` block (the one with `animation: glow 2s`). Immediately after it, add:

```css
.status.reconnecting {
  display: flex;
  align-items: center;
  gap: 6px;
  color: rgba(210, 170, 100, 0.5);
}

.status.reconnecting::before {
  content: '';
  width: 6px;
  height: 6px;
  background: rgba(210, 170, 100, 0.5);
  border-radius: 50%;
  box-shadow: 0 0 10px rgba(210, 170, 100, 0.3);
  animation: reconnect-glow 1s ease-in-out infinite;
}
```

- [ ] **Step 2: Add `.system-msg` styles**

Find the `.error-msg` block. Immediately after its closing brace, add:

```css
.system-msg {
  color: rgba(245, 235, 220, 0.3);
  font-size: 11px;
  font-style: italic;
  text-align: center;
  padding: 6px;
}
```

- [ ] **Step 3: Add `reconnect-glow` keyframe**

Find the `@keyframes glow` block. Immediately after its closing brace, add:

```css
@keyframes reconnect-glow {
  0%, 100% { opacity: 1; box-shadow: 0 0 10px rgba(210, 170, 100, 0.3); }
  50% { opacity: 0.3; box-shadow: 0 0 4px rgba(210, 170, 100, 0.1); }
}
```

- [ ] **Step 4: Verify CSS**

Reload the extension. No visual changes yet (JS not updated), but confirm no syntax errors in the console.

---

### Task 2: Add `showSystemMessage()` helper and `setReconnectingUI()` to popup.js

**Files:**
- Modify: `extension/popup.js`

- [ ] **Step 1: Add `showSystemMessage()` helper**

Find the `clearError()` function. Immediately after it, add:

```js
function showSystemMessage(text) {
  const el = document.createElement("div");
  el.className = "system-msg";
  el.textContent = text;
  transcriptEl.appendChild(el);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}
```

- [ ] **Step 2: Add `setReconnectingUI()` function**

Find the `setIdleUI()` function. Immediately after it, add:

```js
function setReconnectingUI() {
  statusEl.className = "status reconnecting";
  statusEl.textContent = "RECONNECTING";
}
```

Note: buttons remain unchanged during RECONNECTING — STOP stays visible so user can stop during reconnection.

- [ ] **Step 3: Verify no errors**

Reload the extension. Open popup. No visual changes yet, but confirm no console errors.

---

### Task 3: Refactor stop logic into `stopSession(closeWindow)`

**Files:**
- Modify: `extension/popup.js`

- [ ] **Step 1: Add reconnection state variables**

Find the line `let micStream = null;`. Immediately after it, add:

```js
let reconnectAttempts = 0;
let reconnectTimeout = null;
const MAX_RECONNECT_ATTEMPTS = 8;
```

- [ ] **Step 2: Add `stopSession` function**

Find the `btnStop.addEventListener` block. Immediately BEFORE it, add:

```js
async function stopSession(closeWindow = true) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "stop" }));
  }

  await chrome.runtime.sendMessage({ type: "stop-capture" });

  if (micStream) {
    micStream.getTracks().forEach((t) => t.stop());
    micStream = null;
  }
  if (micContext) {
    micContext.close();
    micContext = null;
  }

  isRecording = false;
  if (reconnectTimeout) {
    clearTimeout(reconnectTimeout);
    reconnectTimeout = null;
  }
  reconnectAttempts = 0;
  if (ws) {
    ws.close();
    ws = null;
  }

  setIdleUI();

  if (closeWindow) {
    window.close();
  }
}
```

- [ ] **Step 3: Replace `btnStop` handler body**

Replace the entire `btnStop.addEventListener("click", async () => { ... });` block with:

```js
btnStop.addEventListener("click", () => {
  stopSession(true);
});
```

- [ ] **Step 4: Verify stop still works**

Reload the extension. Open popup. Confirm no console errors and that clicking STOP closes the window.

---

### Task 4: Dual-mode `connectWebSocket(isReconnect)` with exponential backoff

**Files:**
- Modify: `extension/popup.js`

This is the most complex task. It replaces the current `connectWebSocket()` function and the polling logic in the start handler.

- [ ] **Step 1: Remove old constants and `connectWebSocket()` function**

Delete the line `const RECONNECT_INTERVAL = 3000;` (near the top of the file).

Delete the entire old `connectWebSocket()` function (starts with `function connectWebSocket() {`, contains `ws = new WebSocket(WS_URL)`, ends with closing brace after `ws.onerror`).

- [ ] **Step 2: Add new `connectWebSocket()`, `attachReconnectionHandlers()`, and `scheduleReconnect()`**

In the same location where the old `connectWebSocket()` was (under the `// --- WebSocket ---` comment), add:

```js
function connectWebSocket(isReconnect = false) {
  ws = new WebSocket(WS_URL);

  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.type === "transcript") {
      handleTranscript(msg);
    }
    if (msg.type === "suggestion") {
      handleSuggestion(msg);
    }
    if (msg.type === "suggestion_dim") {
      handleSuggestionDim();
    }
    if (msg.type === "error") {
      showError(msg.message);
    }
  };

  if (isReconnect) {
    ws.onopen = () => {
      clearError();
      reconnectAttempts = 0;
      showSystemMessage("[Connection restored]");
      setActiveUI();
    };

    ws.onerror = () => {};

    ws.onclose = () => {
      if (!isRecording) return;
      scheduleReconnect();
    };
  } else {
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => {
        reject(new Error("Connection timeout"));
      }, 5000);

      ws.onopen = () => {
        clearTimeout(timeout);
        clearError();
        resolve();
      };

      ws.onerror = () => {
        clearTimeout(timeout);
        reject(new Error("Cannot connect to server"));
      };

      ws.onclose = () => {};
    });
  }
}

function attachReconnectionHandlers() {
  if (!ws) return;
  ws.onerror = () => {};
  ws.onclose = () => {
    if (!isRecording) return;
    scheduleReconnect();
  };
}

function scheduleReconnect() {
  if (reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
    showSystemMessage("[Connection lost — server unreachable]");
    stopSession(false);
    return;
  }

  const delay = Math.min(3000 * Math.pow(2, reconnectAttempts), 15000);
  reconnectAttempts++;

  if (reconnectAttempts === 1) {
    showSystemMessage("[Connection lost — reconnecting...]");
    setReconnectingUI();
  }

  reconnectTimeout = setTimeout(() => {
    reconnectTimeout = null;
    connectWebSocket(true);
  }, delay);
}
```

- [ ] **Step 3: Replace `btnStart` handler**

Replace the entire `btnStart.addEventListener("click", async () => { ... });` block with:

```js
btnStart.addEventListener("click", async () => {
  if (!activeTabId) {
    showError("No target tab. Reopen extension from the tab you want to capture.");
    return;
  }

  try {
    await connectWebSocket(false);
  } catch (err) {
    showError(err.message + ". Is the server running?");
    return;
  }

  ws.send(JSON.stringify({ type: "start", tabId: activeTabId }));

  const result = await chrome.runtime.sendMessage({
    type: "start-capture",
    tabId: activeTabId,
  });

  if (!result.success) {
    showError(result.error || "Failed to start capture");
    if (ws) {
      ws.close();
      ws = null;
    }
    return;
  }

  // Attach reconnection handlers now that session is live
  attachReconnectionHandlers();

  // Capture mic from popup (visible page can prompt for permission)
  try {
    micStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    micContext = new AudioContext({ sampleRate: 48000 });
    await micContext.audioWorklet.addModule("pcm-processor.js");
    const micSource = micContext.createMediaStreamSource(micStream);
    const micProcessor = new AudioWorkletNode(micContext, "pcm-processor");
    micProcessor.port.onmessage = (e) => {
      if (ws && ws.readyState === WebSocket.OPEN) {
        const bytes = new Uint8Array(e.data);
        const b64 = arrayBufferToBase64(bytes);
        ws.send(JSON.stringify({ type: "audio", source: "mic", data: b64 }));
      }
    };
    micSource.connect(micProcessor);

    // Listen for mic stream ending mid-session
    micStream.getAudioTracks()[0].onended = () => {
      showSystemMessage("[Mic disconnected — tab-only mode]");
      if (micContext) {
        micContext.close();
        micContext = null;
      }
      micStream = null;
    };
  } catch (err) {
    showError("Mic access denied. Tab-only mode.");
  }

  isRecording = true;
  setActiveUI();
});
```

Note: This includes the mic `ended` handler from spec section 3 (wired where the mic stream is created) and the WebSocket cleanup on `start-capture` failure (closes dangling WebSocket if `result.success` is false).

- [ ] **Step 4: Verify connection and reconnection**

Reload the extension. Test:
1. With server NOT running: click START → should show error "Cannot connect to server. Is the server running?"
2. With server running: click START → should connect, show LIVE
3. Kill server while recording → should show RECONNECTING, system message "[Connection lost — reconnecting...]"
4. Restart server → should show "[Connection restored]", back to LIVE
5. Leave server down → should give up after ~96s, show "[Connection lost — server unreachable]", transition to OFFLINE

---

### Task 5: Handle target tab closing (offscreen.js + popup.js)

**Files:**
- Modify: `extension/offscreen.js`
- Modify: `extension/popup.js`

- [ ] **Step 1: Add tab stream `ended` listener to offscreen.js**

In `offscreen.js`, inside `startCapture()`, find the line `tabSource.connect(tabProcessor);`. Immediately after it (and before `channel.postMessage({ type: "status"...`), add:

```js
    // Detect tab closing
    tabStream.getAudioTracks()[0].onended = () => {
      channel.postMessage({ type: "error", message: "tab-closed" });
      stopCapture();
    };
```

- [ ] **Step 2: Handle `tab-closed` in popup.js BroadcastChannel handler**

In `popup.js`, find the `audioChannel.onmessage` handler. Inside it, find the block:

```js
  if (msg.type === "error") {
    showError(msg.message);
  }
```

Replace it with:

```js
  if (msg.type === "error") {
    if (msg.message === "tab-closed") {
      showSystemMessage("[Target tab closed — recording stopped]");
      stopSession(false);
    } else {
      showError(msg.message);
    }
  }
```

- [ ] **Step 3: Verify tab close handling**

Reload the extension. Start recording on a tab. Close the target tab. Confirm:
- System message appears: "[Target tab closed — recording stopped]"
- Status transitions to OFFLINE
- START button reappears
- Window stays open (does NOT auto-close)
- No console errors

---

### Task 6: Add keyboard shortcuts

**Files:**
- Modify: `extension/popup.js`

- [ ] **Step 1: Add keyboard listener**

At the very end of `popup.js` (after the `resetToast` function), add:

```js
// --- Keyboard shortcuts ---
document.addEventListener("keydown", (e) => {
  // Guard: skip if typing in an input
  if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return;

  if (e.key === "Escape") {
    window.close();
    return;
  }

  if (e.key === " " || e.key === "Enter") {
    e.preventDefault();
    if (isRecording) {
      stopSession(true);
    } else {
      btnStart.click();
    }
  }
});
```

- [ ] **Step 2: Verify shortcuts**

Reload the extension. Open popup. Test:
1. Press Space → should start recording (or show error if no server)
2. Press Space again → should stop recording and close window
3. Press Escape → should close window
4. Press Enter → should toggle start/stop (same as Space)

---

### Task 7: Update extension CLAUDE.md

**Files:**
- Modify: `extension/CLAUDE.md`

- [ ] **Step 1: Add robustness notes to Key conventions**

Find the line starting with `- Design system:` in the Key conventions section. Immediately after it, add:

```
- WebSocket: exponential backoff reconnection (3s→15s cap, max 8 attempts). Only `onclose` drives reconnection.
- Keyboard: Space/Enter toggles start/stop, Escape closes window
```
