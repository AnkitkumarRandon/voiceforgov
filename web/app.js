// AAJEEVIKA SAATHI - voice-first web / kiosk client. No framework, ~10 KB, works on low-end phones.
(() => {
  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const KIOSK = params.get("kiosk") === "1";
  const DEBUG = params.get("debug") === "1";
  if (KIOSK) document.body.classList.add("kiosk");

  const L = {
    en: { stat: "PMKVY in your state ({years}): {rate}% of certified trainees got placed (India: {nat}%). Source: data.gov.in", jobs: "Jobs near you", ncs: "Search more jobs on National Career Service", phone: "Your mobile number (for reminders and updates)", sample: "sample centre (demo data)", findReal: "Find real centres on Skill India Digital Hub", type: "Type your answer…", done: "Done", listening: "Listening…", interested: "I'm interested", why: "Why this suits you",
          gaps: "Skills to learn", centres: "Nearest training centres", schemes: "Schemes that can help you", again: "Start again",
          saved: "Registered ✓", days: "days", level: "NSQF level", perMonth: "₹/month", rpl: "RPL eligible", bridge: "Bridge course first",
          foundation: "Also build", noMic: "Voice input is not supported in this browser. Please type or tap an option." },
    hi: { stat: "आपके राज्य में पीएमकेवीवाई ({years}): प्रमाणित प्रशिक्षुओं में से {rate}% को रोज़गार मिला (भारत: {nat}%)। स्रोत: data.gov.in", jobs: "आपके पास की नौकरियाँ", ncs: "नेशनल करियर सर्विस पर और नौकरियाँ खोजें", phone: "आपका मोबाइल नंबर (याद दिलाने और जानकारी के लिए)", sample: "नमूना केंद्र (डेमो डेटा)", findReal: "असली केंद्र स्किल इंडिया डिजिटल हब पर देखें", type: "अपना जवाब लिखें…", done: "हो गया", listening: "सुन रहा हूँ…", interested: "मुझे यह करना है", why: "यह आपके लिए क्यों सही है",
          gaps: "सीखने वाले हुनर", centres: "नज़दीकी प्रशिक्षण केंद्र", schemes: "आपके काम की योजनाएँ", again: "फिर से शुरू करें",
          saved: "दर्ज हो गया ✓", days: "दिन", level: "एनएसक्यूएफ स्तर", perMonth: "₹/महीना", rpl: "आरपीएल योग्य", bridge: "पहले ब्रिज कोर्स",
          foundation: "साथ में सीखें", noMic: "इस ब्राउज़र में बोलकर जवाब नहीं दे सकते। कृपया लिखें या विकल्प चुनें।" },
    mr: { stat: "तुमच्या राज्यात पीएमकेव्हीवाय ({years}): प्रमाणित प्रशिक्षणार्थींपैकी {rate}% ना रोजगार मिळाला (भारत: {nat}%). स्रोत: data.gov.in", jobs: "तुमच्या जवळच्या नोकऱ्या", ncs: "नॅशनल करिअर सर्व्हिसवर आणखी नोकऱ्या शोधा", phone: "तुमचा मोबाईल नंबर (आठवण आणि माहितीसाठी)", sample: "नमुना केंद्र (डेमो डेटा)", findReal: "खरी केंद्रे स्किल इंडिया डिजिटल हबवर पाहा", type: "तुमचं उत्तर लिहा…", done: "झालं", listening: "ऐकत आहे…", interested: "मला हे करायचं आहे", why: "हे तुमच्यासाठी का योग्य आहे",
          gaps: "शिकायची कौशल्ये", centres: "जवळची प्रशिक्षण केंद्रे", schemes: "उपयुक्त योजना", again: "पुन्हा सुरू करा",
          saved: "नोंदवलं ✓", days: "दिवस", level: "एनएसक्यूएफ स्तर", perMonth: "₹/महिना", rpl: "आरपीएल पात्र", bridge: "आधी ब्रिज कोर्स",
          foundation: "सोबत शिका", noMic: "या ब्राउझरमध्ये बोलून उत्तर देता येत नाही. कृपया लिहा किंवा पर्याय निवडा." },
    bn: { stat: "আপনার রাজ্যে পিএমকেভিওয়াই ({years}): সার্টিফিকেটপ্রাপ্তদের {rate}% কাজ পেয়েছেন (ভারত: {nat}%)। উৎস: data.gov.in", jobs: "আপনার কাছের চাকরি", ncs: "ন্যাশনাল কেরিয়ার সার্ভিসে আরও চাকরি খুঁজুন", phone: "আপনার মোবাইল নম্বর (মনে করিয়ে দেওয়া ও তথ্যের জন্য)", sample: "নমুনা কেন্দ্র (ডেমো ডেটা)", findReal: "আসল কেন্দ্র স্কিল ইন্ডিয়া ডিজিটাল হাবে দেখুন", type: "আপনার উত্তর লিখুন…", done: "হয়ে গেছে", listening: "শুনছি…", interested: "আমি আগ্রহী", why: "এটি কেন আপনার জন্য উপযুক্ত",
          gaps: "যে দক্ষতা শিখতে হবে", centres: "কাছের প্রশিক্ষণ কেন্দ্র", schemes: "সহায়ক প্রকল্প", again: "আবার শুরু করুন",
          saved: "নথিভুক্ত ✓", days: "দিন", level: "এনএসকিউএফ স্তর", perMonth: "₹/মাস", rpl: "আরপিএল যোগ্য", bridge: "আগে ব্রিজ কোর্স",
          foundation: "সাথে শিখুন", noMic: "এই ব্রাউজারে বলে উত্তর দেওয়া যাবে না। অনুগ্রহ করে লিখুন বা বিকল্প বেছে নিন।" },
    ta: { stat: "உங்கள் மாநிலத்தில் பிஎம்கேவிஒய் ({years}): சான்றிதழ் பெற்றவர்களில் {rate}% பேருக்கு வேலை கிடைத்தது (இந்தியா: {nat}%). ஆதாரம்: data.gov.in", jobs: "உங்கள் அருகிலுள்ள வேலைகள்", ncs: "நேஷனல் கேரியர் சர்வீஸில் மேலும் வேலைகளைத் தேடுங்கள்", phone: "உங்கள் மொபைல் எண் (நினைவூட்டல்கள் மற்றும் தகவல்களுக்கு)", sample: "மாதிரி மையம் (டெமோ தரவு)", findReal: "உண்மையான மையங்களை ஸ்கில் இந்தியா டிஜிட்டல் ஹப்பில் பார்க்கவும்", type: "உங்கள் பதிலைத் தட்டச்சு செய்யவும்…", done: "முடிந்தது", listening: "கேட்கிறேன்…", interested: "எனக்கு விருப்பம்", why: "இது ஏன் உங்களுக்குப் பொருந்தும்",
          gaps: "கற்க வேண்டிய திறன்கள்", centres: "அருகிலுள்ள பயிற்சி மையங்கள்", schemes: "உதவும் திட்டங்கள்", again: "மீண்டும் தொடங்கு",
          saved: "பதிவு செய்யப்பட்டது ✓", days: "நாட்கள்", level: "என்எஸ்க்யூஎஃப் நிலை", perMonth: "₹/மாதம்", rpl: "ஆர்பிஎல் தகுதி", bridge: "முதலில் இணைப்புப் பயிற்சி",
          foundation: "கூடவே கற்கவும்", noMic: "இந்த உலாவியில் குரல் உள்ளீடு இல்லை. தட்டச்சு செய்யவும் அல்லது ஒரு விருப்பத்தைத் தேர்ந்தெடுக்கவும்." },
    te: { stat: "మీ రాష్ట్రంలో పీఎంకేవీవై ({years}): సర్టిఫికేట్ పొందినవారిలో {rate}% మందికి ఉపాధి లభించింది (భారత్: {nat}%). మూలం: data.gov.in", jobs: "మీ దగ్గరి ఉద్యోగాలు", ncs: "నేషనల్ కెరీర్ సర్వీస్‌లో మరిన్ని ఉద్యోగాలు వెతకండి", phone: "మీ మొబైల్ నంబర్ (గుర్తుచేయడానికి మరియు సమాచారం కోసం)", sample: "నమూనా కేంద్రం (డెమో డేటా)", findReal: "నిజమైన కేంద్రాలను స్కిల్ ఇండియా డిజిటల్ హబ్‌లో చూడండి", type: "మీ సమాధానం టైప్ చేయండి…", done: "అయిపోయింది", listening: "వింటున్నాను…", interested: "నాకు ఆసక్తి ఉంది", why: "ఇది మీకు ఎందుకు సరిపోతుంది",
          gaps: "నేర్చుకోవాల్సిన నైపుణ్యాలు", centres: "దగ్గరి శిక్షణ కేంద్రాలు", schemes: "సహాయపడే పథకాలు", again: "మళ్ళీ ప్రారంభించండి",
          saved: "నమోదైంది ✓", days: "రోజులు", level: "ఎన్ఎస్‌క్యూఎఫ్ స్థాయి", perMonth: "₹/నెల", rpl: "ఆర్‌పీఎల్ అర్హత", bridge: "ముందుగా బ్రిడ్జ్ కోర్సు",
          foundation: "దీనితో పాటు నేర్చుకోండి", noMic: "ఈ బ్రౌజర్‌లో వాయిస్ ఇన్‌పుట్ లేదు. దయచేసి టైప్ చేయండి లేదా ఎంపికను నొక్కండి." },
  };

  const state = { sid: null, lang: "hi", bcp47: "hi-IN", q: null, multi: new Set(), speak: true, serverStt: false, busy: false };
  const tr = (k) => (L[state.lang] || L.en)[k] || L.en[k];
  const fx = (m) => window.SaathiFx && window.SaathiFx.setMode(m);
  const GLYPH = { en: "A", hi: "अ", mr: "म", bn: "অ", ta: "த", te: "త" };

  // ---------- API ----------
  async function api(path, body) {
    const res = await fetch(path, { method: body ? "POST" : "GET", headers: { "Content-Type": "application/json" },
                                    body: body ? JSON.stringify(body) : undefined });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  // ---------- Speech out ----------
  function say(text) {
    if (!state.speak || !("speechSynthesis" in window) || !text) return;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = state.bcp47;
    const v = speechSynthesis.getVoices().find((x) => x.lang === state.bcp47) ||
              speechSynthesis.getVoices().find((x) => x.lang && x.lang.startsWith(state.lang));
    if (v) u.voice = v;
    u.rate = 0.95;
    u.onstart = () => fx("speaking");
    u.onend = u.onerror = () => { if (!speechSynthesis.speaking) fx("idle"); };
    speechSynthesis.speak(u);
  }

  // ---------- Speech in ----------
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recog = null, recorder = null;
  function listen() {
    if (state.busy) return;
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    if (SR) {
      if (recog) { recog.stop(); return; }
      recog = new SR();
      recog.lang = state.bcp47;
      recog.interimResults = false;
      recog.maxAlternatives = 1;
      $("micBtn").classList.add("live");
      fx("listening");
      $("textInput").placeholder = tr("listening");
      recog.onresult = (e) => send(e.results[0][0].transcript);
      recog.onerror = () => {};
      recog.onend = () => { recog = null; $("micBtn").classList.remove("live"); fx("idle"); $("textInput").placeholder = tr("type"); };
      recog.start();
    } else if (state.serverStt && navigator.mediaDevices && window.MediaRecorder) {
      if (recorder) { recorder.stop(); return; }
      navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
        const chunks = [];
        recorder = new MediaRecorder(stream);
        recorder.ondataavailable = (e) => chunks.push(e.data);
        recorder.onstop = async () => {
          stream.getTracks().forEach((t) => t.stop());
          $("micBtn").classList.remove("live");
          fx("idle");
          recorder = null;
          const fd = new FormData();
          fd.append("file", new Blob(chunks, { type: "audio/webm" }), "voice.webm");
          fd.append("lang", state.lang);
          const r = await fetch("/api/speech/transcribe", { method: "POST", body: fd }).then((x) => x.json()).catch(() => ({}));
          if (r.text) send(r.text);
        };
        recorder.start();
        $("micBtn").classList.add("live");
        fx("listening");
        setTimeout(() => recorder && recorder.state === "recording" && recorder.stop(), 8000);
      });
    } else {
      addMsg(tr("noMic"), "bot");
    }
  }

  // ---------- UI ----------
  function addMsg(text, who) {
    const d = document.createElement("div");
    d.className = `msg ${who}`;
    d.textContent = text;
    $("chat").appendChild(d);
    d.scrollIntoView({ behavior: "smooth", block: "end" });
  }

  // Small badge showing when Gemini (not the built-in rules) understood something or wrote the summary.
  function showAi(ai) {
    if (!ai) return;
    const fields = Object.entries(ai.fields || {});
    let text = "";
    if (fields.length) text = `✨ Gemini understood: ${fields.map(([k, v]) => `${k.replace(/_/g, " ")} = ${[].concat(v).join(", ")}`).join("; ")}`;
    if (ai.summary) text += `${text ? " · " : "✨ "}Gemini wrote the summary`;
    if (!text && DEBUG) text = ai.called ? `Gemini called (${ai.model}) - rules already understood` : "Rules only (Gemini not called)";
    if (!text) return;
    if (ai.model && fields.length) text += ` (${ai.model})`;
    const d = document.createElement("div");
    d.className = "ai-badge";
    d.textContent = text;
    $("chat").appendChild(d);
  }

  function renderChips(q) {
    const box = $("chips");
    box.innerHTML = "";
    state.multi.clear();
    if (!q) return;
    (q.options || []).forEach((o) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip";
      b.textContent = o.label;
      b.onclick = () => {
        if (q.type === "multi") {
          state.multi.has(o.key) ? state.multi.delete(o.key) : state.multi.add(o.key);
          b.classList.toggle("on");
        } else {
          send(o.label, [o.key]);
        }
      };
      box.appendChild(b);
    });
    if (q.type === "multi") {
      const d = document.createElement("button");
      d.type = "button";
      d.className = "btn";
      d.textContent = tr("done");
      d.onclick = () => {
        if (!state.multi.size) return;
        const keys = [...state.multi];
        const labels = keys.map((k) => q.options.find((o) => o.key === k).label).join(", ");
        send(labels, keys);
      };
      box.appendChild(d);
    }
    if (q.optional) {
      const s = document.createElement("button");
      s.type = "button";
      s.className = "chip ghost";
      s.textContent = "⤼";
      s.title = "Skip";
      s.onclick = () => send("skip");
      box.appendChild(s);
    }
    if (box.childElementCount) requestAnimationFrame(() => box.scrollIntoView({ behavior: "smooth", block: "end" }));
    $("textInput").inputMode = q.type === "number" ? "numeric" : "text";
  }

  function esc(s) { return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

  function renderResults(res) {
    const box = $("results");
    box.innerHTML = "";
    const ph = document.createElement("label");
    ph.className = "card";
    ph.style.display = "block";
    ph.innerHTML = `<span class="meta">${esc(tr("phone"))}</span><br>
      <input id="phoneInput" type="tel" inputmode="tel" maxlength="14" placeholder="98XXXXXXXX"
             style="width:100%;padding:10px;border-radius:10px;border:1px solid var(--line);background:var(--card);margin-top:6px">`;
    box.appendChild(ph);
    if (res.state_stats) {
      const st = res.state_stats;
      const p = document.createElement("p");
      p.className = "meta";
      p.innerHTML = `📊 <a href="${esc(st.url || "https://data.gov.in")}" target="_blank" rel="noopener">${esc(tr("stat")
        .replace("{years}", st.years).replace("{rate}", Math.round(st.rate)).replace("{nat}", Math.round(st.national)))}</a>`;
      box.appendChild(p);
    }
    (res.recommendations || []).forEach((r, i) => {
      const c = document.createElement("div");
      c.className = "card rec tilt";
      const tags = [
        r.rpl_eligible ? `<span class="tag">${esc(tr("rpl"))}</span>` : "",
        r.needs_bridge ? `<span class="tag warn">${esc(tr("bridge"))}</span>` : "",
      ].join("");
      c.innerHTML = `
        <span class="score">${Math.round(r.score)}%</span>
        <h3>${esc(r.title)}</h3>
        <div class="meta">${esc(r.qp_code)} · ${esc(tr("level"))} ${r.nsqf_level} · ${r.duration_days} ${esc(tr("days"))} · ${esc(r.earning_text)} ${esc(tr("perMonth"))}</div>
        <div>${tags}</div>
        <strong>${esc(tr("why"))}</strong>
        <ul>${r.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        <details><summary>${esc(tr("gaps"))}</summary>
          <ul>${r.skill_gaps.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
          ${r.foundation_gaps.length ? `<div class="meta">${esc(tr("foundation"))}: ${r.foundation_gaps.map(esc).join("; ")}</div>` : ""}
        </details>
        ${(r.jobs || []).length ? `<div class="jobs"><strong>💼 ${esc(tr("jobs"))}</strong><ul>${r.jobs.map((j) => `<li><b>${esc(j.title)}</b>${j.employer ? " · " + esc(j.employer) : ""}${j.district ? " · " + esc(j.district) : ""}
            ${j.salary_min ? `<br><span class="meta">₹${Number(j.salary_min).toLocaleString("en-IN")}${j.salary_max ? "–" + Number(j.salary_max).toLocaleString("en-IN") : ""} ${esc(tr("perMonth"))}${j.openings ? " · " + j.openings + " openings" : ""}</span>` : ""}
            ${j.contact_phone ? ` · <a href="tel:${esc(j.contact_phone)}">${esc(j.contact_phone)}</a>` : ""}${j.apply_url ? ` · <a href="${esc(j.apply_url)}" target="_blank" rel="noopener">Apply</a>` : ""}</li>`).join("")}</ul></div>` : ""}
        <details><summary>${esc(tr("centres"))}</summary>
          <ul>${r.centres.map((x) => `<li><b>${esc(x.name)}</b>${x.district ? " · " + esc(x.district) : ""}${x.phone ? ` · <a href="tel:${esc(x.phone)}">${esc(x.phone)}</a>` : ""}
            ${x.address ? `<br><span class="meta">${esc(x.address)}</span>` : ""}
            ${x.illustrative ? ` <span class="tag warn">${esc(tr("sample"))}</span>` : ` <span class="tag">${esc(x.type || "")} · ${esc(x.source || "")}</span>`}</li>`).join("") || "<li>-</li>"}</ul>
          <a href="https://www.skillindiadigital.gov.in" target="_blank" rel="noopener">${esc(tr("findReal"))}</a>
        </details>`;
      const b = document.createElement("button");
      b.className = "btn secondary";
      b.style.marginTop = "8px";
      b.textContent = tr("interested");
      b.onclick = async () => {
        b.disabled = true;
        try {
          const phone = ($("phoneInput") && $("phoneInput").value.trim()) || null;
          await api(`/api/sessions/${state.sid}/interest`, { index: i + 1, phone });
          b.textContent = tr("saved");
        } catch { b.disabled = false; }
      };
      c.appendChild(b);
      box.appendChild(c);
    });
    if (res.ncs_url) {
      const n = document.createElement("p");
      n.innerHTML = `<a href="${esc(res.ncs_url)}" target="_blank" rel="noopener">🔎 ${esc(tr("ncs"))}</a>`;
      box.appendChild(n);
    }
    if ((res.schemes || []).length) {
      const s = document.createElement("div");
      s.className = "card";
      s.innerHTML = `<h3>${esc(tr("schemes"))}</h3><ul>${res.schemes.map((x) =>
        `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a> - ${esc(x.benefit)}</li>`).join("")}</ul>`;
      box.appendChild(s);
    }
    const again = document.createElement("button");
    again.className = "btn";
    again.textContent = tr("again");
    again.onclick = restart;
    box.appendChild(again);
  }

  function apply(res) {
    state.sid = res.session_id;
    state.lang = res.lang;
    state.bcp47 = res.bcp47;
    document.documentElement.lang = res.lang;
    $("textInput").placeholder = tr("type");
    $("progressBar").style.width = `${res.done ? 100 : res.progress}%`;
    res.messages.forEach((m) => addMsg(m, "bot"));
    showAi(res.ai);
    // Speak the conversational part; for results, speak summary + first recommendation only.
    say(res.done ? res.messages.filter((m) => !/^\d\./.test(m) || m.startsWith("1.")).join(" ") : res.messages.join(" "));
    state.q = res.question;
    renderChips(res.question);
    if (res.done && res.recommendations && !$("results").childElementCount) renderResults(res);
    $("composer").classList.toggle("hidden", !!res.done);
  }

  async function send(text, choice) {
    text = (text || "").trim();
    if ((!text && !choice) || state.busy) return;
    addMsg(text, "me");
    $("textInput").value = "";
    state.busy = true;
    fx("thinking");
    try {
      apply(await api(`/api/sessions/${state.sid}/messages`, { text, choice }));
    } catch (e) {
      addMsg("⚠ Network problem - please try again.", "bot");
    } finally {
      state.busy = false;
      if (!("speechSynthesis" in window) || !speechSynthesis.speaking) fx("idle");
    }
  }

  async function begin(lang) {
    localStorage.setItem("saathi_lang", lang);
    $("langScreen").classList.add("hidden");
    $("chatScreen").classList.remove("hidden");
    $("restartBtn").classList.remove("hidden");
    $("chat").innerHTML = "";
    $("results").innerHTML = "";
    const channel = KIOSK ? "kiosk" : "web";
    try { apply(await api("/api/sessions", { lang, channel })); }
    catch { addMsg("⚠ Cannot reach server. Please check your connection.", "bot"); }
  }

  function restart() {
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    state.sid = null;
    $("chatScreen").classList.add("hidden");
    $("langScreen").classList.remove("hidden");
    $("restartBtn").classList.add("hidden");
  }

  // ---------- boot ----------
  api("/api/meta").then((m) => {
    state.serverStt = m.features.server_stt;
    const grid = $("langGrid");
    m.languages.forEach((l) => {
      const b = document.createElement("button");
      b.type = "button";
      b.innerHTML = `<span class="glyph" lang="${esc(l.code)}">${esc(GLYPH[l.code] || l.name[0])}</span><span class="lname">${esc(l.name)}</span>`;
      b.onclick = () => begin(l.code);
      grid.appendChild(b);
    });
    // Optional keys: say plainly what runs without them, so the app is usable with none set.
    const notes = [];
    if (!m.features.llm) notes.push("AI understanding: GEMINI_API_KEYS not set - using built-in multilingual rules.");
    if (!m.features.server_stt) notes.push("Server speech: key not set - using your browser's voice (Chrome/Edge).");
    $("keysNote").textContent = notes.join(" ");
  }).catch(() => { $("offline").classList.remove("hidden"); });

  $("composer").addEventListener("submit", (e) => { e.preventDefault(); send($("textInput").value); });
  $("micBtn").addEventListener("click", listen);
  $("restartBtn").addEventListener("click", restart);
  $("speakerBtn").addEventListener("click", () => {
    state.speak = !state.speak;
    $("speakerBtn").setAttribute("aria-pressed", String(state.speak));
    if (!state.speak && "speechSynthesis" in window) { speechSynthesis.cancel(); fx("idle"); }
  });
  addEventListener("online", () => $("offline").classList.add("hidden"));
  addEventListener("offline", () => $("offline").classList.remove("hidden"));

  // Kiosk: reset to language screen after 2 minutes of inactivity.
  if (KIOSK) {
    let idle;
    const bump = () => { clearTimeout(idle); idle = setTimeout(restart, 120000); };
    ["click", "keydown", "touchstart"].forEach((e) => addEventListener(e, bump));
    bump();
  }
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
