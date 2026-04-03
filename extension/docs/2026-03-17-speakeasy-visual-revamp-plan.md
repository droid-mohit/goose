# SpeakEasy Visual Revamp (Phase 1) — Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebrand the Chrome extension from "Sauron" to "SpeakEasy" with a complete visual overhaul — muted earth tones, frosted glass effects, wider/shorter window — while keeping all functional logic untouched.

**Architecture:** Pure visual layer changes. CSS full rewrite, HTML structure tweaks (remove eye icon, rename labels), minor JS string/reference updates. No WebSocket, audio, or messaging logic changes.

**Tech Stack:** Vanilla CSS, HTML, JS (Chrome MV3 extension — no build step)

**Spec:** `extension/docs/2026-03-17-speakeasy-visual-revamp-design.md`
**Mockup:** `extension/mockup.html`

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `extension/manifest.json` | Modify | Name + description rebrand |
| `extension/background.js` | Modify | Window dimensions, action title |
| `extension/popup.html` | Modify | Rebrand text, remove eye icon, button labels |
| `extension/popup.css` | Rewrite | Entire stylesheet — new palette, card styling, glass effects |
| `extension/popup.js` | Modify | Label strings, CSS class names, remove eyeEl |
| `extension/offscreen.html` | Modify | Title rebrand |
| `extension/CLAUDE.md` | Modify | Update to reflect SpeakEasy branding |

---

### Task 1: Rebrand manifest and background service worker

**Files:**
- Modify: `extension/manifest.json`
- Modify: `extension/background.js`

- [ ] **Step 1: Update manifest.json**

```json
{
  "manifest_version": 3,
  "name": "SpeakEasy",
  "version": "0.1.0",
  "description": "Real-time conversation coaching overlay",
  "permissions": [
    "tabCapture",
    "activeTab",
    "offscreen"
  ],
  "action": {
    "default_title": "SpeakEasy"
  },
  "background": {
    "service_worker": "background.js"
  }
}
```

- [ ] **Step 2: Update background.js window dimensions and title**

In `background.js`, change **only** lines 6-7 inside the `chrome.windows.create()` call. Do NOT replace the entire file — the message listeners, `handleStartCapture`, `handleStopCapture`, etc. must remain untouched.

Change:
```js
    width: 380,
    height: 480,
```
To:
```js
    width: 480,
    height: 300,
```

- [ ] **Step 3: Update offscreen.html title**

```html
<!DOCTYPE html>
<html>
<head><title>SpeakEasy Offscreen</title></head>
<body>
  <script src="offscreen.js"></script>
</body>
</html>
```

- [ ] **Step 4: Verify extension loads**

Load the unpacked extension in Chrome (`chrome://extensions` → "Load unpacked" → select `extension/` folder). Click the extension icon on any tab. Confirm:
- Popup opens at the new wider/shorter size (480x300)
- Title bar shows "SpeakEasy"
- No console errors

- [ ] **Step 5: Commit**

```bash
git add extension/manifest.json extension/background.js extension/offscreen.html
git commit -m "rebrand: rename Sauron to SpeakEasy, update window dimensions to 480x300"
```

---

### Task 2: Rebrand popup HTML + JS cleanup (atomic — both must land together)

**Files:**
- Modify: `extension/popup.html`
- Modify: `extension/popup.js`

> **Why atomic:** Removing the `.eye` div from HTML without removing the `eyeEl` reference in JS causes a null-reference crash when START is clicked. Both files must be updated in the same commit.

- [ ] **Step 1: Rewrite popup.html**

```html
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>SpeakEasy</title>
  <link rel="stylesheet" href="popup.css">
</head>
<body>
  <div id="app">
    <header>
      <div class="logo">
        <span class="title">speakeasy</span>
      </div>
      <div id="status" class="status offline">OFFLINE</div>
    </header>

    <div id="transcript" class="transcript">
      <div id="placeholder" class="placeholder">Ready when you are</div>
    </div>

    <button id="btn-start" class="btn btn-start">START</button>
    <button id="btn-stop" class="btn btn-stop" style="display:none;">STOP</button>
  </div>

  <script src="popup.js"></script>
</body>
</html>
```

Changes from original:
- Title: "Sauron" → "SpeakEasy"
- Removed `<div class="eye">&#x1F441;</div>`
- Wordmark: "SAURON" → lowercase "speakeasy"
- Buttons: "INITIALIZE" → "START", "TERMINATE" → "STOP"
- Placeholder: "Awaiting activation" → "Ready when you are"

- [ ] **Step 2: Remove eyeEl reference from popup.js**

Delete this line (line 17):
```js
const eyeEl = document.querySelector(".eye");
```

- [ ] **Step 3: Remove eyeEl usage in setActiveUI()**

In `setActiveUI()`, remove this line:
```js
  eyeEl.classList.add("active");
```

The function becomes:
```js
function setActiveUI() {
  statusEl.className = "status live";
  statusEl.textContent = "LIVE";
  btnStart.style.display = "none";
  btnStop.style.display = "block";
}
```

- [ ] **Step 4: Remove eyeEl usage in setIdleUI()**

In `setIdleUI()`, remove this line:
```js
  eyeEl.classList.remove("active");
```

The function becomes:
```js
function setIdleUI() {
  statusEl.className = "status offline";
  statusEl.textContent = "OFFLINE";
  btnStart.style.display = "block";
  btnStop.style.display = "none";
}
```

- [ ] **Step 5: Rename OTHER → PROSPECT labels and CSS classes**

In `handleTranscript()`, there are two blocks that set `labelClass` and `labelText`. Update both.

**In the `is_final` block (around lines 106-107):**
Change:
```js
    const labelClass = msg.source === "mic" ? "you" : "other";
    const labelText = msg.source === "mic" ? "YOU" : "OTHER";
```
To:
```js
    const labelClass = msg.source === "mic" ? "you" : "prospect";
    const labelText = msg.source === "mic" ? "YOU" : "PROSPECT";
```

**In the typing indicator block (around lines 115-116):**
Change:
```js
      const labelClass = msg.source === "mic" ? "you" : "other";
      const labelText = msg.source === "mic" ? "YOU" : "OTHER";
```
To:
```js
      const labelClass = msg.source === "mic" ? "you" : "prospect";
      const labelText = msg.source === "mic" ? "YOU" : "PROSPECT";
```

- [ ] **Step 6: Verify both files**

Reload the extension. Confirm the popup shows the new text. Styling will still be the old green theme — that's expected (CSS comes in Task 3). Click to open popup. Confirm:
- No console errors (especially no `null` reference for eyeEl)
- START button visible, STOP hidden
- No runtime crashes

- [ ] **Step 7: Commit**

```bash
git add extension/popup.html extension/popup.js
git commit -m "rebrand: update popup HTML + JS — new wordmark, labels, remove eyeEl, OTHER→PROSPECT"
```

---

### Task 3: Rewrite popup.css — full visual overhaul

**Files:**
- Rewrite: `extension/popup.css`

- [ ] **Step 1: Write the new stylesheet**

Replace the entire contents of `popup.css` with the new earth-tone theme. The full CSS is below. Key changes from original:

- All green `rgba(170, 255, 210, ...)` → warm cream/copper palette
- Background: solid dark → warm brown gradient
- `.other` class → `.prospect` class
- `.eye` styles removed
- Transcript area gets inset card styling
- Toast gets `backdrop-filter: blur(12px)` frosted glass
- Buttons get `transition: all 0.2s ease` and copper glow on hover
- `.title` gets `font-weight: 200`, `letter-spacing: 5px`, no `text-transform`

```css
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  background: linear-gradient(170deg, #1a1410 0%, #1e1814 50%, #1a1510 100%);
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
  font-weight: 300;
  color: rgba(245, 235, 220, 0.7);
  min-height: 100vh;
  overflow: hidden;
}

#app {
  padding: 20px;
  display: flex;
  flex-direction: column;
  height: 100vh;
}

header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 12px;
  margin-bottom: 16px;
  border-bottom: 1px solid rgba(205, 175, 130, 0.08);
}

.logo {
  display: flex;
  align-items: center;
}

.title {
  font-size: 14px;
  font-weight: 200;
  letter-spacing: 5px;
  color: rgba(245, 235, 220, 0.5);
}

.status {
  font-size: 10px;
  letter-spacing: 1px;
  font-weight: 300;
}

.status.offline {
  color: rgba(245, 235, 220, 0.15);
}

.status.live {
  display: flex;
  align-items: center;
  gap: 6px;
  color: rgba(205, 175, 130, 0.5);
}

.status.live::before {
  content: '';
  width: 6px;
  height: 6px;
  background: rgba(205, 175, 130, 0.6);
  border-radius: 50%;
  box-shadow: 0 0 10px rgba(205, 175, 130, 0.3);
  animation: glow 2s ease-in-out infinite;
}

.transcript {
  flex: 1;
  overflow-y: auto;
  margin-bottom: 16px;
  font-size: 12px;
  line-height: 2;
  background: rgba(15, 12, 9, 0.4);
  border: 1px solid rgba(205, 175, 130, 0.06);
  border-radius: 10px;
  padding: 12px 14px;
}

.placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: rgba(245, 235, 220, 0.15);
  font-size: 11px;
  letter-spacing: 0.5px;
}

.entry {
  padding: 4px 0;
  border-bottom: 1px solid rgba(205, 175, 130, 0.04);
}

.entry:last-child {
  border-bottom: none;
}

.entry .timestamp {
  font-size: 9px;
  color: rgba(245, 235, 220, 0.2);
  margin-right: 6px;
  letter-spacing: 0.5px;
}

.entry .label {
  font-size: 10px;
  font-weight: 400;
  letter-spacing: 1px;
}

.entry .label.prospect {
  color: rgba(190, 165, 145, 0.6);
}

.entry .label.you {
  color: rgba(205, 175, 130, 0.8);
}

.entry .text {
  margin-left: 8px;
}

.entry .text.prospect {
  color: rgba(245, 235, 220, 0.5);
}

.entry .text.you {
  color: rgba(245, 235, 220, 0.6);
}

.typing-dots {
  display: inline-flex;
  gap: 3px;
  margin-left: 8px;
  vertical-align: middle;
}

.typing-dots span {
  width: 3px;
  height: 3px;
  background: rgba(205, 175, 130, 0.25);
  border-radius: 50%;
  animation: dot 1.4s ease-in-out infinite;
}

.typing-dots span:nth-child(2) { animation-delay: 0.2s; }
.typing-dots span:nth-child(3) { animation-delay: 0.4s; }

.btn {
  background: transparent;
  border: 1px solid rgba(205, 175, 130, 0.25);
  color: rgba(245, 235, 220, 0.6);
  padding: 10px;
  border-radius: 10px;
  font-weight: 300;
  font-size: 12px;
  letter-spacing: 2px;
  text-transform: uppercase;
  cursor: pointer;
  font-family: inherit;
  transition: all 0.2s ease;
}

.btn:hover {
  border-color: rgba(205, 175, 130, 0.45);
  color: rgba(245, 235, 220, 0.85);
  box-shadow: 0 0 12px rgba(205, 175, 130, 0.08);
}

.btn-stop {
  border-color: rgba(210, 120, 100, 0.25);
  color: rgba(210, 120, 100, 0.6);
}

.btn-stop:hover {
  border-color: rgba(210, 120, 100, 0.4);
  color: rgba(210, 120, 100, 0.8);
}

.error-msg {
  color: rgba(210, 120, 100, 0.7);
  font-size: 11px;
  text-align: center;
  padding: 8px;
}

@keyframes glow {
  0%, 100% { opacity: 1; box-shadow: 0 0 10px rgba(205, 175, 130, 0.3); }
  50% { opacity: 0.3; box-shadow: 0 0 4px rgba(205, 175, 130, 0.1); }
}

@keyframes dot {
  0%, 80%, 100% { opacity: 0.15; transform: scale(0.8); }
  40% { opacity: 0.6; transform: scale(1.2); }
}

.transcript::-webkit-scrollbar {
  width: 4px;
}

.transcript::-webkit-scrollbar-track {
  background: transparent;
}

.transcript::-webkit-scrollbar-thumb {
  background: rgba(205, 175, 130, 0.1);
  border-radius: 2px;
}

/* --- Suggestion toast --- */
.toast {
  position: fixed;
  bottom: 60px;
  left: 12px;
  right: 12px;
  background: rgba(30, 24, 20, 0.92);
  border: 1px solid rgba(205, 175, 130, 0.15);
  border-radius: 12px;
  padding: 14px 16px;
  z-index: 100;
  opacity: 0;
  transform: translateY(12px);
  transition: opacity 0.3s ease, transform 0.3s ease;
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.3);
}

.toast.visible {
  opacity: 1;
  transform: translateY(0);
}

.toast.pinned {
  border-color: rgba(205, 175, 130, 0.3);
}

.toast.pinned::after {
  content: '📌';
  position: absolute;
  top: 6px;
  right: 10px;
  font-size: 10px;
  opacity: 0.5;
}

.toast.fading {
  animation: fadeOut 0.4s ease forwards;
}

.toast-text {
  font-size: 12px;
  line-height: 1.6;
  color: rgba(235, 200, 150, 0.8);
  font-weight: 300;
  letter-spacing: 0.2px;
}

.toast:hover {
  cursor: pointer;
  border-color: rgba(205, 175, 130, 0.25);
}

@keyframes fadeOut {
  from { opacity: 1; transform: translateY(0); }
  to { opacity: 0; transform: translateY(8px); }
}
```

- [ ] **Step 2: Verify visual output**

Reload the extension. Open the popup. Compare against `extension/mockup.html` opened side by side. Confirm:
- Warm brown background gradient
- Cream text, copper labels
- Transcript area has inset card feel
- Buttons have copper borders
- LIVE status dot pulses in amber (if you can test with a running server)
- No leftover green colors

- [ ] **Step 3: Commit**

```bash
git add extension/popup.css
git commit -m "style: full CSS rewrite — earth tone palette, frosted glass, card styling"
```

---

### Task 4: Update extension CLAUDE.md

**Files:**
- Modify: `extension/CLAUDE.md`

- [ ] **Step 1: Update CLAUDE.md branding**

Replace all references to "Sauron" with "SpeakEasy" in `extension/CLAUDE.md`. Update the title line:

Change:
```
# extension/CLAUDE.md
```
To:
```
# SpeakEasy Extension
```

Update the description on line 3:
Change:
```
Chrome extension (Manifest V3) for real-time dual-stream audio capture and transcription display.
```
To:
```
SpeakEasy — Chrome extension (Manifest V3) for real-time dual-stream audio capture, transcription display, and conversation coaching.
```

Also update all remaining references throughout the file:
- Replace any mentions of "Sauron" with "SpeakEasy"
- Update the UI description on line 13 (`popup.html` / `popup.css` line) to reflect the new earth-tone theme instead of "Dark-themed UI"
- Update the data flow section if it references "Sauron" in any channel names

- [ ] **Step 2: Commit**

```bash
git add extension/CLAUDE.md
git commit -m "docs: update extension CLAUDE.md for SpeakEasy rebrand"
```

---

### Task 5: Final visual QA pass

- [ ] **Step 1: Full end-to-end visual check**

Reload the extension in Chrome. Open popup on any tab. Verify:

1. Window opens at 480x300 (wider than tall)
2. Header shows lowercase "speakeasy" wordmark — subtle, light weight
3. Status shows "OFFLINE" in faint cream
4. Placeholder reads "Ready when you are"
5. START button has copper border
6. No eye icon anywhere
7. No "Sauron" text anywhere
8. No green colors anywhere
9. No console errors

- [ ] **Step 2: Compare against mockup**

Open `extension/mockup.html` in a browser tab. Compare the idle and live states visually. The popup should match the mockup's palette, typography, and card styling.

- [ ] **Step 3: Delete mockup file**

The mockup was a design artifact (untracked file, never committed). Simply delete it:
```bash
rm extension/mockup.html
```
