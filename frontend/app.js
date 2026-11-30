let API_BASE = "";

async function resolveApiBase() {
  if (window.location.protocol !== "file:") {
    try {
      const res = await fetch("/api/health");
      if (res.ok) return;
    } catch (e) {}
  }
  API_BASE = `http://${window.location.hostname || "127.0.0.1"}:8000`;
}

const state = { lang: localStorage.getItem("raasta_lang") || null };

const el = (id) => document.getElementById(id);
const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

let currentAudio = null;

function stopSpeaking() {
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  if (currentAudio) {
    currentAudio.pause();
    currentAudio = null;
  }
}

function playBase64(b64) {
  stopSpeaking();
  currentAudio = new Audio(`data:audio/wav;base64,${b64}`);
  currentAudio.play();
}

function browserSpeak(text, lang) {
  if (!("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(text);
  u.lang = lang;
  window.speechSynthesis.speak(u);
}

async function speak(text, lang) {
  lang = lang || state.lang || "en-IN";
  stopSpeaking();
  if (state.sarvamConfigured && lang !== "en-IN") {
    try {
      const res = await fetch(`${API_BASE}/api/tts`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, lang }),
      });
      const data = await res.json();
      if (data.audio_base64) {
        playBase64(data.audio_base64);
        return;
      }
    } catch (e) {}
  }
  browserSpeak(text, lang);
}

function showScreen() {
  if (state.lang) {
    el("lang-screen").classList.add("hidden");
    el("home-screen").classList.remove("hidden");
  } else {
    el("lang-screen").classList.remove("hidden");
    el("home-screen").classList.add("hidden");
  }
}

document.querySelectorAll(".lang-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.lang = btn.dataset.lang;
    localStorage.setItem("raasta_lang", state.lang);
    showScreen();
  });
});
el("change-lang").addEventListener("click", () => {
  state.lang = null;
  localStorage.removeItem("raasta_lang");
  showScreen();
});

el("tab-get-there").addEventListener("click", () => switchTab("get-there"));
el("tab-talk").addEventListener("click", () => switchTab("talk"));
function switchTab(which) {
  el("tab-get-there").classList.toggle("active", which === "get-there");
  el("tab-talk").classList.toggle("active", which === "talk");
  el("mode-get-there").classList.toggle("hidden", which !== "get-there");
  el("mode-talk").classList.toggle("hidden", which !== "talk");
}

async function checkHealth() {
  try {
    const res = await fetch(`${API_BASE}/api/health`);
    const data = await res.json();
    const notes = [];
    if (!data.sarvam_configured) notes.push("Sarvam: key not set");
    if (!data.gemini_configured) notes.push("Gemini: key not set");
    if (notes.length) {
      el("key-badge").textContent = notes.join(" · ");
      el("key-badge").classList.remove("hidden");
    }
    state.sarvamConfigured = data.sarvam_configured;
  } catch (e) {
    el("key-badge").textContent = "Backend unreachable";
    el("key-badge").classList.remove("hidden");
  }
}

function startRecognition(lang, onResult) {
  if (!SpeechRec) {
    alert("Voice input is not supported in this browser. Try Chrome on Android/desktop.");
    return null;
  }
  stopSpeaking();
  const rec = new SpeechRec();
  rec.lang = lang;
  rec.interimResults = false;
  rec.maxAlternatives = 1;
  rec.onresult = (e) => onResult(e.results[0][0].transcript);
  rec.start();
  return rec;
}

// ---- Mode 1: Get There ----
el("mic-btn").addEventListener("click", () => {
  el("mic-btn").classList.add("listening");
  el("transcript").textContent = "Listening...";
  el("trip-card").classList.add("hidden");
  el("trip-live").classList.add("hidden");
  const rec = startRecognition(state.lang, async (text) => {
    el("mic-btn").classList.remove("listening");
    el("transcript").textContent = `"${text}"`;
    await planTrip(text);
  });
  if (rec) {
    rec.onerror = () => el("mic-btn").classList.remove("listening");
    rec.onend = () => el("mic-btn").classList.remove("listening");
  } else {
    el("mic-btn").classList.remove("listening");
  }
});

async function planTrip(text) {
  try {
    const res = await fetch(`${API_BASE}/api/plan-trip`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, lang: state.lang }),
    });
    const data = await res.json();
    if (!data.matched) {
      el("transcript").textContent = data.message;
      speak(data.message, "en-IN");
      return;
    }
    el("trip-dest").textContent = `${data.origin} → ${data.destination}`;
    el("trip-mode").textContent = `${data.mode} (${data.line})`;
    el("trip-board").textContent = data.board_stop;
    el("trip-alight").textContent = data.alight_stop;
    el("trip-time").textContent = `${data.eta_min} min`;
    el("trip-fare").textContent = data.fare_inr;
    el("trip-card").classList.remove("hidden");
    el("trip-card").dataset.payload = JSON.stringify(data);

    const summary = `Take the ${data.mode} on ${data.line}. Board at ${data.board_stop}. Get off at ${data.alight_stop}. It takes about ${data.eta_min} minutes and costs ${data.fare_inr} rupees.`;
    speak(summary, "en-IN");
  } catch (e) {
    el("transcript").textContent = "Could not reach the server. Is the backend running?";
  }
}

let tripTimer = null;
el("start-trip-btn").addEventListener("click", () => {
  const data = JSON.parse(el("trip-card").dataset.payload);
  el("trip-card").classList.add("hidden");
  el("trip-live").classList.remove("hidden");
  el("live-dest").textContent = data.destination;
  runTripSimulation(data.stop_sequence);
});

function renderStepper(stops, currentIdx) {
  el("stepper").innerHTML = stops
    .map((s, idx) => {
      const cls = idx < currentIdx ? "done" : idx === currentIdx ? "current" : "";
      const mark = idx < currentIdx ? "✓" : idx + 1;
      return `<div class="step-row ${cls}"><span class="step-dot">${mark}</span><span class="step-label">${s}</span></div>`;
    })
    .join("");
}

function runTripSimulation(stops) {
  let i = 0;
  const announce = () => {
    if (i >= stops.length) {
      el("live-stop").textContent = "Arrived!";
      renderStepper(stops, stops.length);
      speak(`You have arrived at ${stops[stops.length - 1]}.`, "en-IN");
      clearInterval(tripTimer);
      return;
    }
    el("live-stop").textContent = stops[i];
    renderStepper(stops, i);
    const msg = i === stops.length - 1 ? `Next stop, ${stops[i]}. Get off here.` : `Next stop, ${stops[i]}.`;
    speak(msg, "en-IN");
    i++;
  };
  announce();
  tripTimer = setInterval(announce, 4000);
}
el("stop-trip-btn").addEventListener("click", () => {
  clearInterval(tripTimer);
  el("trip-live").classList.add("hidden");
});

// ---- Mode 2: Talk to Someone ----
function logTalk(text, cls) {
  const p = document.createElement("p");
  p.className = cls;
  const span = document.createElement("span");
  span.textContent = text;
  p.appendChild(span);
  if (cls === "kn") {
    const btn = document.createElement("button");
    btn.className = "speak-icon";
    btn.textContent = "🔊";
    btn.title = "Hear this in Kannada";
    btn.addEventListener("click", () => speak(text, "kn-IN"));
    p.appendChild(btn);
  }
  el("talk-log").appendChild(p);
  el("talk-log").scrollTop = el("talk-log").scrollHeight;
}

const recorders = {}; // side -> { recorder, chunks }

function setupTalkMic(btnId, textId, fromLang, toLang, cls) {
  const btn = el(btnId);
  const resolve = (v) => (typeof v === "function" ? v() : v);
  btn.addEventListener("click", async () => {
    const from = resolve(fromLang);
    const to = resolve(toLang);
    if (state.sarvamConfigured) {
      if (recorders[btnId]) {
        recorders[btnId].recorder.stop(); // stop -> triggers onstop handler below
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const recorder = new MediaRecorder(stream);
        const chunks = [];
        recorder.ondataavailable = (e) => chunks.push(e.data);
        recorder.onstop = async () => {
          stream.getTracks().forEach((t) => t.stop());
          delete recorders[btnId];
          btn.classList.remove("listening");
          const blob = new Blob(chunks, { type: recorder.mimeType });
          await voiceTranslate(blob, from, to, textId, cls);
        };
        recorders[btnId] = { recorder, chunks };
        recorder.start();
        btn.classList.add("listening");
      } catch (e) {
        logTalk("(microphone access denied)", cls);
      }
      return;
    }
    btn.classList.add("listening");
    startRecognition(from, (text) => {
      btn.classList.remove("listening");
      el(textId).textContent = text;
      logTalk(text, cls);
      translateAndSpeak(text, from, to);
    });
  });
}

setupTalkMic("talk-mic-user", "talk-user-text", () => state.lang, "kn-IN", "user");
setupTalkMic("talk-mic-kn", "talk-kn-text", "kn-IN", () => state.lang, "kn");

async function voiceTranslate(blob, from, to, textId, cls) {
  const form = new FormData();
  form.append("audio", blob, "audio.webm");
  form.append("source_lang", from);
  form.append("target_lang", to);
  try {
    const res = await fetch(`${API_BASE}/api/voice-translate`, { method: "POST", body: form });
    const data = await res.json();
    if (data.error) {
      logTalk(`(voice translation failed: ${data.error})`, cls);
      return;
    }
    el(textId).textContent = data.transcript;
    logTalk(data.transcript, cls);
    logTalk(data.translated, cls === "kn" ? "user" : "kn");
    if (data.audio_base64) {
      playBase64(data.audio_base64);
    }
  } catch (e) {
    logTalk("(could not reach voice translation service)", cls);
  }
}

async function translateAndSpeak(text, fromLang, toLang) {
  try {
    const res = await fetch(`${API_BASE}/api/translate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, source_lang: fromLang, target_lang: toLang }),
    });
    const data = await res.json();
    if (!data.translated) {
      const note = data.error === "key not set"
        ? "(translation needs a Sarvam or Gemini key — showing transcript only)"
        : `(translation failed: ${data.error || "unknown error"})`;
      logTalk(note, toLang === "kn-IN" ? "kn" : "user");
      return;
    }
    logTalk(data.translated, toLang === "kn-IN" ? "kn" : "user");
    if (toLang === "kn-IN") {
      el("talk-kn-text").textContent = data.translated;
    } else {
      el("talk-user-text").textContent = data.translated;
    }
    speak(data.translated, toLang);
  } catch (e) {
    logTalk("(could not reach translation service)", toLang === "kn-IN" ? "kn" : "user");
  }
}

document.querySelectorAll(".phrase-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    logTalk(btn.dataset.kn, "kn");
    speak(btn.dataset.kn, "kn-IN");
  });
});

async function loadQuickDestinations() {
  try {
    const res = await fetch(`${API_BASE}/api/stops`);
    const data = await res.json();
    const picks = data.stops.filter((s) => s !== data.origin_default).slice(0, 4);
    el("quick-dest").innerHTML = picks
      .map((s) => `<button class="phrase-btn" data-dest="${s}">${s}</button>`)
      .join("");
    el("quick-dest").querySelectorAll(".phrase-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        el("transcript").textContent = `"${btn.dataset.dest}"`;
        planTrip(btn.dataset.dest);
      });
    });
  } catch (e) {
    // backend unreachable — leave quick destinations empty, mic still works once it's up
  }
}

showScreen();
resolveApiBase().then(() => {
  checkHealth();
  loadQuickDestinations();
});
