"use strict";
(() => {
  const start = document.getElementById("start");
  const stop = document.getElementById("stop");
  const language = document.getElementById("language");
  const status = document.getElementById("status");
  const Recognizer = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
  let active = false;
  let failed = false;
  let enabled = false;
  let sequence = 0;

  // Streamlit's v1 component protocol; only the parent frame receives the transcript.
  function send(type, data = {}) {
    window.parent.postMessage({isStreamlitMessage: true, type, ...data}, "*");
  }
  function height() {
    send("streamlit:setFrameHeight", {height: Math.ceil(document.body.getBoundingClientRect().height) + 4});
  }
  function show(message) {
    status.textContent = message;
    height();
  }
  function controls() {
    start.disabled = !Recognizer || active || !enabled;
    stop.disabled = !active;
    language.disabled = active || !enabled;
  }
  function cancel() {
    failed = true;
    if (recognition && active) {
      try { recognition.abort(); } catch (_) {}
    }
    active = false;
    controls();
  }

  start.addEventListener("click", () => {
    if (!Recognizer || active || !enabled) return;
    let finalText = "";
    failed = false;
    try {
      recognition = new Recognizer();
      recognition.lang = language.value;
      recognition.continuous = false;
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;
      recognition.onstart = () => show("Listening… speak your question.");
      recognition.onresult = event => {
        const words = [];
        for (let i = 0; i < event.results.length; i++) {
          if (event.results[i].isFinal && event.results[i][0]) words.push(event.results[i][0].transcript);
        }
        finalText = words.join(" ").trim().slice(0, 600);
      };
      recognition.onerror = event => {
        failed = true;
        const messages = {
          "not-allowed": "Microphone access was denied. You can type your question instead.",
          "service-not-allowed": "Speech recognition is unavailable here. You can type instead.",
          "audio-capture": "No microphone was available. You can type instead.",
          "no-speech": "No speech detected. Try again or type.",
          "network": "Speech service could not be reached. You can type instead.",
          "aborted": "Recording stopped."
        };
        show(messages[event.error] || "Voice recognition failed. You can type instead.");
      };
      recognition.onend = () => {
        active = false;
        controls();
        if (!failed && finalText) {
          const id = Date.now().toString(36) + "-" + (++sequence).toString(36);
          show("Transcript ready. Review the question before pressing Ask SmartDine.");
          send("streamlit:setComponentValue", {value: {id, transcript: finalText}, dataType: "json"});
        } else if (!failed) {
          show("No speech detected. Try again or type your question.");
        }
        recognition = null;
      };
      active = true;
      controls();
      show("Requesting microphone access…");
      recognition.start();
    } catch (_) {
      active = false;
      failed = true;
      recognition = null;
      controls();
      show("Voice recognition could not start. You can type your question instead.");
    }
  });

  stop.addEventListener("click", () => {
    if (recognition && active) {
      try { recognition.stop(); } catch (_) { cancel(); show("Recording stopped."); }
    }
  });

  window.addEventListener("message", event => {
    if (event.source !== window.parent || event.data?.type !== "streamlit:render") return;
    enabled = !event.data.disabled && event.data.args?.enabled !== false;
    if (!enabled && active) cancel();
    controls();
    height();
  });
  window.addEventListener("pagehide", cancel);
  controls();
  if (!Recognizer) show("Voice recognition is not supported in this browser. The text question box still works.");
  send("streamlit:componentReady", {apiVersion: 1});
  height();
  if (window.ResizeObserver) new ResizeObserver(height).observe(document.body);
})();
