/* Говорящее лицо — РЕЖИМ ЭКЗАМЕНАТОРА (только умный режим, Claude). */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const faceBob = $("faceBob");
  const mouthInner = $("mouthInner");
  const mouthLip = $("mouthLip");
  const tongue = $("tongue");
  const teeth = $("teeth");
  const lidL = $("lidL"), lidR = $("lidR");
  const browL = $("browL"), browR = $("browR");
  const pupilL = $("pupilL"), pupilR = $("pupilR");
  const statusLine = $("statusLine");
  const badge = $("badge");
  const chat = $("chat");

  const infoEl = $("info");
  const startBtn = $("start");
  const startState = $("startState");
  const ttsOn = $("ttsOn");
  const msgEl = $("msg");
  const micBtn = $("mic");
  const sendBtn = $("send");
  const skipBtn = $("skip");

  const keyBox = $("keyBox");
  const keyInput = $("keyInput");
  const keySave = $("keySave");
  const keyState = $("keyState");

  // ---------- состояние опроса ----------
  let infoText = "";
  let currentQ = null;
  let attempt = 0;
  let asked = [];
  let busy = false;

  // ================= ЛИЦО: анимация =================
  let talking = false, mouthOpen = 0, mouthTarget = 0, lastTargetT = 0;
  const MX = 200, MY = 300, MW = 56;
  function mouthGeom(o) {
    const drop = 4 + o * 46, rise = o * 7;
    const top = `M${MX - MW} ${MY} Q${MX} ${MY - rise} ${MX + MW} ${MY}`;
    const bottom = `Q${MX} ${MY + drop} ${MX - MW} ${MY}`;
    return { d: top + " " + bottom + " Z", drop };
  }
  function renderMouth(o) {
    const g = mouthGeom(o);
    mouthInner.setAttribute("d", g.d);
    mouthLip.setAttribute("d", g.d);
    if (o > 0.12) {
      const th = Math.min(10, 3 + o * 9);
      teeth.setAttribute("d",
        `M${MX - MW + 8} ${MY} Q${MX} ${MY - 2} ${MX + MW - 8} ${MY} L${MX + MW - 10} ${MY + th} Q${MX} ${MY + th - 2} ${MX - MW + 10} ${MY + th} Z`);
      teeth.style.opacity = "1";
    } else teeth.style.opacity = "0";
    if (o > 0.45) {
      const ty = MY + g.drop - 6;
      tongue.setAttribute("d", `M${MX - 26} ${ty} Q${MX} ${ty + 16} ${MX + 26} ${ty} Q${MX} ${ty + 6} ${MX - 26} ${ty} Z`);
      tongue.style.opacity = "1";
    } else tongue.style.opacity = "0";
  }
  renderMouth(0);
  function tick(t) {
    if (talking) {
      if (t - lastTargetT > 90 + Math.random() * 70) { mouthTarget = 0.25 + Math.random() * 0.75; lastTargetT = t; }
    } else mouthTarget = 0;
    mouthOpen += (mouthTarget - mouthOpen) * 0.35;
    if (mouthOpen < 0.005) mouthOpen = 0;
    renderMouth(mouthOpen);
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
  function blink() {
    lidL.classList.add("blink"); lidR.classList.add("blink");
    setTimeout(() => { lidL.classList.remove("blink"); lidR.classList.remove("blink"); }, 130);
    setTimeout(blink, 2600 + Math.random() * 3800);
  }
  setTimeout(blink, 1500);
  setInterval(() => {
    if (talking) return;
    const dx = (Math.random() - 0.5) * 8, dy = (Math.random() - 0.5) * 5;
    [pupilL, pupilR].forEach((p) => { p.style.transition = "transform .5s ease"; p.style.transform = `translate(${dx}px,${dy}px)`; });
  }, 2200);
  function startTalking() { talking = true; faceBob.classList.add("talking"); browL.style.transform = "translateY(-4px)"; browR.style.transform = "translateY(-4px)"; }
  function stopTalking() { talking = false; faceBob.classList.remove("talking"); browL.style.transform = ""; browR.style.transform = ""; }

  // ================= ГОЛОС: синтез (любой доступный, предпочтительно русский) =================
  let voices = [];
  function loadVoices() { voices = window.speechSynthesis ? window.speechSynthesis.getVoices() : []; }
  if (window.speechSynthesis) { loadVoices(); window.speechSynthesis.onvoiceschanged = loadVoices; }
  else { ttsOn.checked = false; ttsOn.disabled = true; }
  function pickVoice() {
    return voices.find((v) => /ru/i.test(v.lang)) || voices.find((v) => v.default) || voices[0] || null;
  }
  function speak(text, queue) {
    if (!ttsOn.checked || !window.speechSynthesis) {
      startTalking();
      const dur = Math.min(8000, 600 + text.length * 45);
      clearTimeout(speak._t); speak._t = setTimeout(stopTalking, dur);
      return;
    }
    if (!queue) window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    const v = pickVoice();
    if (v) { u.voice = v; u.lang = v.lang; } else u.lang = "ru-RU";
    u.rate = 1.0; u.pitch = 1.05;
    u.onstart = startTalking;
    u.onend = () => { if (!window.speechSynthesis.speaking) stopTalking(); };
    u.onerror = stopTalking;
    u.onboundary = () => { mouthTarget = 0.4 + Math.random() * 0.6; };
    window.speechSynthesis.speak(u);
  }

  // ================= ГОЛОС: распознавание =================
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec = null, listening = false;
  if (SR) {
    rec = new SR(); rec.lang = "ru-RU"; rec.interimResults = true; rec.continuous = false;
    rec.onresult = (e) => {
      let txt = "";
      for (let i = e.resultIndex; i < e.results.length; i++) txt += e.results[i][0].transcript;
      msgEl.value = txt;
      if (e.results[e.results.length - 1].isFinal) { stopListening(); if (txt.trim()) onAnswer(); }
    };
    rec.onend = stopListening; rec.onerror = stopListening;
  } else { micBtn.disabled = true; micBtn.title = "Распознавание речи не поддерживается"; }
  function startListening() {
    if (!rec || listening) return;
    try { window.speechSynthesis && window.speechSynthesis.cancel(); rec.start(); listening = true; micBtn.classList.add("listening"); } catch (_) {}
  }
  function stopListening() { listening = false; micBtn.classList.remove("listening"); try { rec && rec.stop(); } catch (_) {} }
  micBtn.addEventListener("click", () => (listening ? stopListening() : startListening()));

  // ================= ЧАТ =================
  function addBubble(text, who, extra) {
    const b = document.createElement("div");
    b.className = "bubble " + who + (extra ? " " + extra : "");
    b.textContent = text;
    chat.appendChild(b);
    chat.scrollTop = chat.scrollHeight;
    return b;
  }

  // ================= КЛЮЧ =================
  let hasKey = false;
  function setMode(s) {
    s = s || {};
    hasKey = !!s.smart;
    const ollama = s.provider === "ollama";
    if (s.smart) {
      badge.textContent = (ollama ? "Локальная модель · " : "Умный режим · ") + (s.model || (ollama ? "Ollama" : "Claude"));
      badge.className = "badge smart";
      keyBox.style.display = "none";
    } else if (ollama) {
      badge.textContent = "Ollama не запущена";
      badge.className = "badge local";
      keyBox.style.display = "none";
      statusLine.textContent = "Запусти Ollama, чтобы лицо заработало";
    } else {
      badge.textContent = "Нужен ключ Claude";
      badge.className = "badge local";
      keyBox.style.display = "block";
    }
  }
  keySave.addEventListener("click", async () => {
    const k = keyInput.value.trim();
    if (!k) { keyState.textContent = "вставь ключ"; keyState.style.color = "var(--warn)"; return; }
    keyState.textContent = "сохраняю…"; keyState.style.color = "var(--muted)";
    try {
      const r = await (await fetch("/api/key", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: k }) })).json();
      if (r.ok) { keyInput.value = ""; keyState.textContent = ""; refreshStatus(); }
      else { keyState.textContent = "не принят"; keyState.style.color = "var(--warn)"; }
    } catch (_) { keyState.textContent = "ошибка"; keyState.style.color = "var(--warn)"; }
  });

  // ================= API =================
  async function apiQuestion() {
    const r = await fetch("/api/question", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: infoText, asked }),
    });
    return r.json();
  }
  async function apiCheck(userAns, att) {
    const r = await fetch("/api/check", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: infoText, question: currentQ.question, answer: currentQ.answer, user_answer: userAns, attempt: att }),
    });
    return r.json();
  }
  function handleError(data) {
    if (data.error === "need_key") {
      setKeyUI(false, null);
      addBubble("Сначала вставь ключ Claude (поле сверху).", "bot", "reveal");
      statusLine.textContent = "Нужен ключ Claude";
      return true;
    }
    if (data.error) {
      addBubble("Ошибка Claude: " + (data.detail || data.error), "bot", "reveal");
      statusLine.textContent = "Ошибка";
      return true;
    }
    return false;
  }

  // ================= ЛОГИКА ОПРОСА =================
  async function askNext(queueSpeak) {
    busy = true; statusLine.textContent = "Придумываю вопрос…";
    let data;
    try { data = await apiQuestion(); }
    catch (_) { addBubble("Ошибка связи с сервером.", "bot", "reveal"); busy = false; return; }
    if (handleError(data)) { busy = false; return; }

    currentQ = { question: data.question, answer: data.answer || "" };
    attempt = 0;
    asked.push(currentQ.question);
    addBubble("❓ " + currentQ.question, "bot");
    speak(currentQ.question, queueSpeak);
    statusLine.textContent = "Отвечай на вопрос";
    busy = false;
  }

  async function onAnswer() {
    const ans = msgEl.value.trim();
    if (!ans || busy) return;
    if (!currentQ) { startBtn.focus(); statusLine.textContent = "Сначала начни опрос"; return; }
    msgEl.value = "";
    addBubble(ans, "user");
    attempt += 1;

    busy = true; sendBtn.disabled = true;
    const thinking = addBubble("…проверяю…", "bot", "think");
    let r;
    try { r = await apiCheck(ans, attempt); }
    catch (_) { thinking.remove(); addBubble("Ошибка связи с сервером.", "bot", "reveal"); busy = false; sendBtn.disabled = false; return; }
    thinking.remove();
    busy = false; sendBtn.disabled = false;
    if (handleError(r)) return;

    const fb = r.feedback || "";
    if (r.action === "retry") {
      addBubble(fb, "bot", "hint"); speak(fb);
      statusLine.textContent = "Попробуй ещё раз";
    } else if (r.action === "reveal") {
      addBubble(fb, "bot", "reveal"); speak(fb);
      await askNext(true);
    } else {
      addBubble(fb, "bot", "ok"); speak(fb);
      await askNext(true);
    }
  }

  startBtn.addEventListener("click", async () => {
    infoText = infoEl.value.trim();
    if (!infoText) { startState.textContent = "введите текст"; startState.style.color = "var(--warn)"; return; }
    if (!hasKey) { startState.textContent = "сначала ключ Claude"; startState.style.color = "var(--warn)"; keyInput.focus(); return; }
    startState.textContent = "✓ опрос идёт"; startState.style.color = "var(--ok)";
    asked = []; currentQ = null; attempt = 0; chat.innerHTML = "";
    addBubble("Отлично! Слушай первый вопрос 🙂", "bot");
    speak("Отлично! Слушай первый вопрос.");
    await askNext(true);
  });

  skipBtn.addEventListener("click", () => { if (!busy && infoText && hasKey) askNext(false); });
  sendBtn.addEventListener("click", onAnswer);
  msgEl.addEventListener("keydown", (e) => { if (e.key === "Enter") onAnswer(); });

  // ================= СТАТУС =================
  function refreshStatus() {
    fetch("/api/status").then((r) => r.json())
      .then(setMode)
      .catch(() => setMode({ smart: false, provider: "ollama" }));
  }
  refreshStatus();
})();
