chrome.action.onClicked.addListener(async (tab) => {
  const popupUrl = chrome.runtime.getURL("popup.html") + `?tabId=${tab.id}`;
  chrome.windows.create({
    url: popupUrl,
    type: "popup",
    width: 480,
    height: 300,
    focused: true,
  });
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === "start-capture") {
    handleStartCapture(message.tabId).then(sendResponse);
    return true;
  }

  if (message.type === "stop-capture") {
    handleStopCapture().then(sendResponse);
    return true;
  }
});

async function hasOffscreenDocument() {
  const contexts = await chrome.runtime.getContexts({
    contextTypes: ["OFFSCREEN_DOCUMENT"],
  });
  return contexts.length > 0;
}

async function handleStartCapture(tabId) {
  try {
    const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tabId });

    if (!(await hasOffscreenDocument())) {
      await chrome.offscreen.createDocument({
        url: "offscreen.html",
        reasons: ["USER_MEDIA"],
        justification: "Audio capture and processing for transcription",
      });
    }

    chrome.runtime.sendMessage({
      type: "offscreen-start",
      streamId: streamId,
    });

    return { success: true };
  } catch (err) {
    return { success: false, error: err.message };
  }
}

async function handleStopCapture() {
  try {
    chrome.runtime.sendMessage({ type: "offscreen-stop" });

    if (await hasOffscreenDocument()) {
      await chrome.offscreen.closeDocument();
    }

    return { success: true };
  } catch (err) {
    return { success: false, error: err.message };
  }
}
