// offscreen.js — Tab audio capture only. Mic is handled in popup.js
// (offscreen documents can't show permission prompts).

const channel = new BroadcastChannel("goose-audio");
let tabContext = null;
let tabStream = null;
let playbackContext = null;

chrome.runtime.onMessage.addListener((message) => {
  if (message.type === "offscreen-start") {
    startCapture(message.streamId);
  }
  if (message.type === "offscreen-stop") {
    stopCapture();
  }
});

async function startCapture(streamId) {
  try {
    tabStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        mandatory: {
          chromeMediaSource: "tab",
          chromeMediaSourceId: streamId,
        },
      },
    });

    // Play tab audio back through a dedicated AudioContext for smooth playback
    playbackContext = new AudioContext();
    const playbackSource = playbackContext.createMediaStreamSource(tabStream);
    playbackSource.connect(playbackContext.destination);

    tabContext = new AudioContext({ sampleRate: 48000 });
    await tabContext.audioWorklet.addModule("pcm-processor.js");
    const tabSource = tabContext.createMediaStreamSource(tabStream);
    const tabProcessor = new AudioWorkletNode(tabContext, "pcm-processor");
    tabProcessor.port.onmessage = (e) => {
      channel.postMessage({ type: "audio", source: "tab", data: e.data });
    };
    tabSource.connect(tabProcessor);

    // Detect tab closing
    tabStream.getAudioTracks()[0].onended = () => {
      channel.postMessage({ type: "error", message: "tab-closed" });
      stopCapture();
    };

    channel.postMessage({ type: "status", message: "capturing" });
  } catch (err) {
    console.error("Tab capture error:", err);
    channel.postMessage({ type: "error", message: err.message });
  }
}

function stopCapture() {
  if (tabStream) {
    tabStream.getTracks().forEach((t) => t.stop());
    tabStream = null;
  }
  if (tabContext) {
    tabContext.close();
    tabContext = null;
  }
  if (playbackContext) {
    playbackContext.close();
    playbackContext = null;
  }
}
