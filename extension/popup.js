const WS_URL = "ws://localhost:8765";

let ws = null;
let isRecording = false;
let micContext = null;
let micStream = null;

let reconnectAttempts = 0;
let reconnectTimeout = null;
const MAX_RECONNECT_ATTEMPTS = 8;

const urlParams = new URLSearchParams(window.location.search);
const activeTabId = parseInt(urlParams.get("tabId"), 10);

const statusEl = document.getElementById("status");
const transcriptEl = document.getElementById("transcript");
const placeholderEl = document.getElementById("placeholder");
const btnStart = document.getElementById("btn-start");
const btnStop = document.getElementById("btn-stop");

// --- BroadcastChannel: receive PCM from offscreen ---
const audioChannel = new BroadcastChannel("goose-audio");
audioChannel.onmessage = (e) => {
  const msg = e.data;

  if (msg.type === "audio" && ws && ws.readyState === WebSocket.OPEN) {
    const bytes = new Uint8Array(msg.data);
    const b64 = arrayBufferToBase64(bytes);
    ws.send(JSON.stringify({
      type: "audio",
      source: msg.source,
      data: b64,
    }));
  }

  if (msg.type === "error") {
    if (msg.message === "tab-closed") {
      showSystemMessage("[Target tab closed — recording stopped]");
      stopSession(false);
    } else {
      showError(msg.message);
    }
  }
};

// --- WebSocket ---
function connectWebSocket(isReconnect = false) {
  ws = new WebSocket(WS_URL);

  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.type === "transcript") {
      handleTranscript(msg);
    }
    if (msg.type === "intent") {
      handleIntent(msg);
    }
    if (msg.type === "suggestion_start") {
      handleSuggestionStart(msg);
    }
    if (msg.type === "suggestion_token") {
      handleSuggestionToken(msg);
    }
    if (msg.type === "suggestion_done") {
      handleSuggestionDone(msg);
    }
    if (msg.type === "suggestion_cancel") {
      handleSuggestionCancel();
    }
    if (msg.type === "error") {
      showError(msg.message);
    }
    if (msg.type === "issue") {
      showIssueAlert(msg.label);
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

// --- Transcript rendering ---
const typingIndicators = {};
const typingTimeouts = {};
const TYPING_TIMEOUT_MS = 3000;

function clearTypingIndicator(source) {
  if (typingIndicators[source]) {
    typingIndicators[source].remove();
    delete typingIndicators[source];
  }
  if (typingTimeouts[source]) {
    clearTimeout(typingTimeouts[source]);
    delete typingTimeouts[source];
  }
}

function resetTypingTimeout(source) {
  if (typingTimeouts[source]) {
    clearTimeout(typingTimeouts[source]);
  }
  typingTimeouts[source] = setTimeout(() => {
    clearTypingIndicator(source);
  }, TYPING_TIMEOUT_MS);
}

// Track the in-progress prospect row so partials update it in place
let prospectPartialEl = null;

function handleTranscript(msg) {
  // Only display prospect speech — mic transcript is used by server but not shown
  if (msg.source === "mic") return;

  if (placeholderEl) {
    placeholderEl.remove();
  }

  clearTypingIndicator(msg.source);
  const ts = new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

  if (msg.is_final) {
    // Finalize: update the partial row (or create one) with final text, then detach
    if (!prospectPartialEl) {
      prospectPartialEl = document.createElement("div");
      prospectPartialEl.className = "entry";
      transcriptEl.appendChild(prospectPartialEl);
    }
    prospectPartialEl.innerHTML = `<span class="timestamp">${ts}</span><span class="label prospect">PROSPECT</span><span class="text prospect">${escapeHtml(msg.text)}</span>`;
    prospectPartialEl = null;  // detach — next utterance creates a new row
  } else {
    // Partial: create or update the in-progress row
    if (!prospectPartialEl) {
      prospectPartialEl = document.createElement("div");
      prospectPartialEl.className = "entry";
      transcriptEl.appendChild(prospectPartialEl);
    }
    prospectPartialEl.innerHTML = `<span class="timestamp">${ts}</span><span class="label prospect" style="opacity:0.5;">PROSPECT</span><span class="text prospect" style="opacity:0.5;">${escapeHtml(msg.text)}</span>`;
  }

  transcriptEl.scrollTop = transcriptEl.scrollHeight;

  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

// --- Session controls ---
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

btnStop.addEventListener("click", () => {
  stopSession(true);
});

// --- UI state ---
function setActiveUI() {
  statusEl.className = "status live";
  statusEl.textContent = "LIVE";
  btnStart.style.display = "none";
  btnStop.style.display = "block";
}

function setIdleUI() {
  statusEl.className = "status offline";
  statusEl.textContent = "OFFLINE";
  btnStart.style.display = "block";
  btnStop.style.display = "none";
}

function setReconnectingUI() {
  statusEl.className = "status reconnecting";
  statusEl.textContent = "RECONNECTING";
}

function showError(message) {
  clearError();
  const el = document.createElement("div");
  el.className = "error-msg";
  el.textContent = message;
  el.id = "error";
  transcriptEl.appendChild(el);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

function clearError() {
  const existing = document.getElementById("error");
  if (existing) existing.remove();
}

function showSystemMessage(text) {
  const el = document.createElement("div");
  el.className = "system-msg";
  el.textContent = text;
  transcriptEl.appendChild(el);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

// --- Helpers ---
function arrayBufferToBase64(bytes) {
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

// --- Suggestion handlers (streaming token protocol) ---
let currentSuggestionEl = null;

function handleSuggestionStart(msg) {
  // Dim previous suggestion
  const prevSuggestions = document.querySelectorAll(".suggestion-entry:not(.dimmed)");
  prevSuggestions.forEach(el => el.classList.add("dimmed"));

  const el = document.createElement("div");
  el.className = "suggestion-entry streaming";
  el.dataset.action = msg.action;

  const label = document.createElement("span");
  label.className = "action-label";
  label.textContent = msg.action;
  el.appendChild(label);

  const speech = document.createElement("span");
  speech.className = "speech-text";
  el.appendChild(speech);

  transcriptEl.appendChild(el);
  currentSuggestionEl = el;
  el.scrollIntoView({ behavior: "smooth", block: "end" });
}

function handleSuggestionToken(msg) {
  if (!currentSuggestionEl) return;
  const speech = currentSuggestionEl.querySelector(".speech-text");
  if (speech) {
    speech.textContent += msg.token;
  }
}

function handleSuggestionDone(msg) {
  if (currentSuggestionEl) {
    currentSuggestionEl.classList.remove("streaming");
  }
  currentSuggestionEl = null;
}

function handleSuggestionCancel() {
  if (currentSuggestionEl) {
    const el = currentSuggestionEl;
    el.classList.add("cancelled");
    setTimeout(() => {
      if (el.classList.contains("cancelled")) {
        el.remove();
      }
    }, 300);
  }
  currentSuggestionEl = null;
}

function formatIntent(intent) {
  return intent.split("_").map(w => w.charAt(0) + w.slice(1).toLowerCase()).join(" ");
}

function handleIntent(msg) {
  console.log("[Goose] intent received:", msg.intent);
  const intentBar = document.getElementById("intent-bar");
  const intentText = document.getElementById("intent-text");
  if (msg.intent) {
    intentText.textContent = formatIntent(msg.intent);
    intentBar.style.display = "flex";
  }
}

// --- Issue alert ---
function showIssueAlert(label) {
    const existing = document.querySelector('.issue-alert');
    if (existing) existing.remove();

    const alert = document.createElement('div');
    alert.className = 'issue-alert';
    alert.textContent = label;
    document.body.appendChild(alert);

    // Auto-dismiss after 4 seconds
    setTimeout(() => {
        alert.classList.add('issue-alert-fade');
        setTimeout(() => alert.remove(), 500);
    }, 4000);
}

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
