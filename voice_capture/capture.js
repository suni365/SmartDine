"use strict";
(() => {
  const start = document.getElementById("start");
  const stop = document.getElementById("stop");
  const language = document.getElementById("language");
  const status = document.getElementById("status");
  const stopSpeech = document.getElementById("stop-speech");
  const mute = document.getElementById("mute");
  const synth = window.speechSynthesis;
  const Recognizer = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
  let active = false;
  let failed = false;
  let enabled = false;
  let sequence = 0;
  let conversation = false;
  let recordingMode = false;
  let pendingId = null;
  let speaking = false;
  let spokenId = null;
  let speechGeneration = 0;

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
    start.disabled = !Recognizer || active || !!pendingId || !enabled;
    stopSpeech.disabled = !speaking;
    mute.disabled = !conversation;
    stop.disabled = !active;
    language.disabled = active || !enabled;
  }
  function cancelSpeech() {
    // Invalidate callbacks from a previous utterance before cancelling it.
    speechGeneration++;
    speaking = false;
    if (synth) { try { synth.cancel(); } catch (_) {} }
    controls();
  }
  function playReply(reply) {
    if (!reply || reply.id === spokenId || typeof reply.text !== "string") return;
    spokenId = reply.id;
    if (mute.checked) {show("Answer ready · muted."); return;}
    if (!synth || !window.SpeechSynthesisUtterance) {
      show("Answer ready. Automatic playback is unavailable; use Listen to answer.");
      return;
    }
    cancelSpeech();
    const generation = speechGeneration;
    try {
      // Keep speech chunks modest to reduce browser playback timeouts.
      const chunks = [];
      let remaining = reply.text.slice(0, 4000).trim();
      while (remaining) {
        let end = remaining.length <= 240 ? remaining.length : remaining.lastIndexOf(" ", 240);
        if (end <= 0) end = Math.min(240, remaining.length);
        chunks.push(remaining.slice(0, end));
        remaining = remaining.slice(end).trim();
      }
      const language = /[ഀ-ൿ]/u.test(reply.text) ? "ml-IN" : "en-IN";
      let index = 0;
      function next() {
        if (generation !== speechGeneration || mute.checked || !conversation) return;
        if (index === chunks.length) {
          speaking = false;
          controls();
          show("Answer complete. Speak your next question whenever ready.");
          return;
        }
        const utterance = new window.SpeechSynthesisUtterance(chunks[index++]);
        utterance.lang = language;
        utterance.rate = 0.95;
        utterance.onend = next;
        utterance.onerror = () => {
          if (generation !== speechGeneration) return;
          speaking = false;
          controls();
          show("Answer ready. Browser blocked playback; use Listen to answer.");
        };
        synth.speak(utterance);
      }
      speaking = true;
      controls();
      show("SmartDine is speaking…");
      next();
    } catch (_) {
      speaking = false;
      controls();
      show("Answer ready. Use Listen to answer for manual playback.");
    }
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
    if (!Recognizer || active || pendingId || !enabled) return;
    cancelSpeech();
    recordingMode = conversation;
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
          if (recordingMode && conversation && enabled) {
            pendingId = id;
            controls();
            show("Question received. Analysing live data…");
          } else {
            show("Transcript ready. Review the question before pressing Ask SmartDine.");
          }
          send("streamlit:setComponentValue", {value: {id, transcript: finalText,
            mode: pendingId === id ? "conversation" : "draft"}, dataType: "json"});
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

  stopSpeech.addEventListener("click", () => {
    cancelSpeech();
    show("Playback stopped. Speak another question whenever ready.");
  });
  mute.addEventListener("change", () => {
    if (mute.checked) cancelSpeech();
  });
  window.addEventListener("message", event => {
    if (event.source !== window.parent || event.data?.type !== "streamlit:render") return;
    const args = event.data.args || {};
    const wasConversation = conversation;
    enabled = !event.data.disabled && args.enabled !== false;
    conversation = enabled && args.conversation === true;
    if ((!enabled || wasConversation !== conversation) && active) cancel();
    if (!conversation && wasConversation) {
      pendingId = null;
      cancelSpeech();
    }
    if (pendingId && args.done_id === pendingId) {
      const finishedId = pendingId;
      pendingId = null;
      if (conversation && args.reply?.id === finishedId) playReply(args.reply);
      else show("Request finished. Check the result below.");
    }
    controls();
    height();
  });
  window.addEventListener("pagehide", () => {cancel(); cancelSpeech();});
  controls();
  if (!Recognizer) show("Voice recognition is not supported in this browser. The text question box still works.");
  send("streamlit:componentReady", {apiVersion: 1});
  height();
  if (window.ResizeObserver) new ResizeObserver(height).observe(document.body);
})();
