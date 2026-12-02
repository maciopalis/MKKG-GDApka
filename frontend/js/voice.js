// Asystent głosowy (ElevenLabs Agents): pulsująca kula w rogu -> szklany panel na środku ekranu,
// a wydarzenie, o którym agent mówi, pojawia się obok niego (też na środku, telefon: nad nim).
// Agent sam woła nasze narzędzia (clientTools) – te same endpointy co UI, więc plan/karty zmieniają się
// na ekranie w trakcie rozmowy (głos + obraz). Klucz API zostaje na serwerze (/api/voice/session).
const SDK_URL = "https://cdn.jsdelivr.net/npm/@elevenlabs/client@1.36.1/+esm";

export function initVoice(ctx) {
  const { t, api, $ } = ctx;
  const fab = $("#voice-fab"), overlay = $("#voice-overlay"), glass = $("#voice-glass");
  const statusEl = $("#voice-status"), logEl = $("#voice-log"), mainBtn = $("#voice-main"), orb = $("#voice-orb");
  const micBtn = $("#voice-mic"), micHint = $("#voice-mic-hint"), focusEl = $("#voice-focus");
  const hintEl = $(".voice-hint");
  let hintIdx = 0;
  setInterval(() => {
    if (!hintEl || glass.classList.contains("said") || overlay.hidden) return;
    hintIdx = (hintIdx + 1) % 4;
    hintEl.classList.add("swap");
    setTimeout(() => { hintEl.textContent = t(hintIdx ? `vHint${hintIdx + 1}` : "vHint"); hintEl.classList.remove("swap"); }, 250);
  }, 6000);
  const mapBox = $("#voice-map"), mapSum = $("#voice-map-sum"), paceBox = $("#voice-pace");
  let conv = null, raf = 0, mode = "listening", config = null;
  let starting = false; // trwa łączenie – drugi start (klik, auto-start) jest ignorowany, inaczej agent wita się 2×
  let shown = false; // panel otwarty? (ustawiane od razu, nie po animacji)
  // Mikrofon: przytrzymaj = mów (agent nie wchodzi w słowo), puść = agent od razu odpowiada;
  // krótkie dotknięcie = włącz/wyłącz słuchanie. Spacja działa tak samo jak przytrzymanie.
  const HOLD_MS = 350;
  let muted = false, holding = false, pressAt = 0, wasMuted = false, lastPing = 0;
  let holdShown = false, holdTimer = 0; // czerwony stan „mów…” dopiero po HOLD_MS – krótkie dotknięcie nie miga

  const setState = (s, text) => {
    glass.dataset.state = s;
    fab.dataset.state = s;
    glass.classList.toggle("live", !!conv);
    statusEl.textContent = text ?? t("v_" + s);
    mainBtn.textContent = conv || starting ? `■ ${t("vStop")}` : `🎙 ${t("vStart")}`;
    mainBtn.classList.toggle("stop", !!conv || starting);
    renderMic();
  };
  function renderMic() {
    micBtn.hidden = micHint.hidden = !conv;
    const st = holding && holdShown ? "holding" : muted ? "muted" : "on";
    micBtn.dataset.mic = st;
    micBtn.setAttribute("aria-pressed", String(!muted || holding));
    micBtn.innerHTML = `<span class="mic-ico" aria-hidden="true">${st === "muted" ? "🔇" : "🎙"}</span><span>${t("vMic_" + st)}</span>`;
  }
  const idleStatus = () => (muted ? t("v_muted") : t("v_listening"));
  // Agent sam odzywa się po kilku sekundach ciszy. Liczymy takie odezwania; po SILENCE_LIMIT z rzędu
  // (bez żadnej wypowiedzi użytkownika) kończymy rozmowę, zamiast słuchać i ponaglać w nieskończoność.
  const SILENCE_GAP_MS = 5000, SILENCE_LIMIT = 3;
  let listenSince = 0, silences = 0;
  // tagi audio ElevenLabs v3 ([happy], [slow], [whispers]…) sterują głosem, ale w czacie ich nie pokazujemy
  const stripAudioTags = (text) => String(text)
    .replace(/\[[^\]]{1,30}\]/g, "")
    .replace(/\s{2,}/g, " ")
    .replace(/\s+([,.!?…])/g, "$1") // „pokazuję, [happy] oto” -> bez spacji przed przecinkiem
    .trim();
  const log = (who, text) => {
    if (who === "ai") text = stripAudioTags(text || "");
    if (!text) return;
    const p = document.createElement("p");
    p.className = `vl ${who}`;
    p.textContent = text;
    logEl.appendChild(p);
    while (logEl.children.length > 6) logEl.firstElementChild.remove();
    logEl.scrollTop = logEl.scrollHeight;
  };

  // ---------- otwieranie / zamykanie: kula „przelewa się” z rogu na środek ----------
  function flip(reverse) {
    const from = fab.getBoundingClientRect(), to = glass.getBoundingClientRect();
    const dx = from.left + from.width / 2 - (to.left + to.width / 2);
    const dy = from.top + from.height / 2 - (to.top + to.height / 2);
    const s = from.width / to.width;
    const frames = [
      { transform: `translate(${dx}px, ${dy}px) scale(${s})`, borderRadius: "50%", opacity: 0.4 },
      { transform: "translate(0, 0) scale(1.03)", borderRadius: "40px", opacity: 1, offset: 0.75 },
      { transform: "none", borderRadius: "36px", opacity: 1 },
    ];
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    return glass.animate(reverse ? frames.slice().reverse() : frames,
      { duration: reduce ? 1 : reverse ? 360 : 560, easing: "cubic-bezier(.2,.9,.25,1)", fill: "both" }).finished;
  }

  let opener = fab;
  async function open(trigger = fab) {
    if (shown) return;
    opener = trigger;
    shown = true;
    fab.classList.remove("live");
    overlay.hidden = false;
    fab.classList.add("away");
    overlay.classList.add("in");
    await flip(false);
    drawStart();
    renderPace();
    if (!config) config = await api("/api/voice/config").catch(() => ({ configured: false }));
    if (!config.configured) setState("unconfigured");
    else if (!window.isSecureContext) setState("error", t("vInsecure"));
    else if (conv || glass.dataset.state === "connecting") {
      // rozmowa trwała w tle (panel był tylko schowany) -> od razu można mówić dalej
      setMuted(false);
      setState(mode === "speaking" ? "speaking" : "listening");
      micBtn.focus();
      return;
    } else {
      // nowa rozmowa: czyścimy stary czat i startujemy od razu (bez drugiego klikania)
      logEl.innerHTML = "";
      spotlight(null);
      setState("idle");
      mainBtn.focus();
      start().catch(console.error);
      return;
    }
    mainBtn.focus();
  }

  // Escape / klik obok: tylko CHOWA panel – rozmowa trwa dalej (mikrofon wyciszony). Kończy ją „Zakończ” albo ✕.
  async function close() {
    shown = false;
    setMuted(true); holding = false; // także gdy dopiero się łączy
    fab.classList.toggle("live", !!conv || glass.dataset.state === "connecting");
    overlay.classList.remove("in");
    await flip(true);
    overlay.hidden = true;
    fab.classList.remove("away");
    (opener.getClientRects().length ? opener : fab).focus();
  }

  // ---------- rozmowa ----------
  async function start() {
    if (!config?.configured) { setState("unconfigured"); return; }
    if (!window.isSecureContext) { setState("error", t("vInsecure")); return; }
    if (conv || starting) return;
    starting = true;
    silences = 0; listenSince = 0;
    glass.classList.remove("said"); // nowa rozmowa: znów pokazujemy przykładowe zdania
    setState("connecting");
    try {
      const [{ Conversation }, sess] = await Promise.all([import(SDK_URL), api("/api/voice/session")]);
      const p = ctx.getProfile();
      const slow = slowPace();
      const opts = {
        ...(sess.signed_url ? { signedUrl: sess.signed_url } : { agentId: sess.agent_id }),
        // kontekst dla agenta (bez danych osobowych: wieku i płci nie wysyłamy – tylko „mów wolniej”)
        dynamicVariables: {
          today: new Date().toISOString().slice(0, 10),
          ui_language: ctx.lang(),
          start_place: p.start?.name || "",
          budget_pln: p.budget ?? "brak limitu",
          interests: (p.interests || []).join(", "),
          missing_info: missingInfo(p),
          speech_pace: slow ? "wolno: krótkie, proste zdania, jedna informacja naraz, potwierdzaj, co zrozumiałeś" : "normalnie",
        },
        // tempo głosu (ElevenLabs TTS speed): wolniej dla seniorów / po zaznaczeniu „Mów wolniej”
        overrides: { tts: { speed: slow ? 0.85 : 1.0 } },
        clientTools: tools,
        onInterruption: () => { unduck(); mode = "listening"; setState("listening", holding ? t("v_holding") : idleStatus()); },
        onConnect: () => { setMuted(!shown); fab.classList.toggle("live", !shown); setState("listening", shown ? undefined : t("v_muted")); },
        onDisconnect: () => { conv = null; holding = false; stopMeter(); fab.classList.remove("live"); setState("idle", t("vEnded")); },
        onError: (msg) => { log("sys", `⚠ ${msg}`); },
        onModeChange: ({ mode: m }) => {
          if (m === "listening" && mode !== "listening") listenSince = performance.now();
          mode = m;
          if (m === "speaking") setState("speaking");
          else if (glass.dataset.state !== "thinking") setState("listening", holding ? t("v_holding") : idleStatus());
        },
        onMessage: ({ source, message }) => {
          if (source === "user") unduck(); // serwer przyjął wypowiedź – następna odpowiedź agenta ma być słyszalna
          if (source === "user") { silences = 0; glass.classList.add("said"); }
          else if (!holding && listenSince && performance.now() - listenSince >= SILENCE_GAP_MS && ++silences >= SILENCE_LIMIT) {
            silences = 0;
            log("sys", t("vSilenceEnd"));
            stop().catch(() => {});
            return;
          }
          log(source === "user" ? "me" : "ai", message);
          // użytkownik skończył mówić, agent jeszcze nie mówi -> pokaż, że myśli (zamiast ciszy)
          if (source === "user" && mode !== "speaking" && !holding) setState("thinking");
        },
      };
      // gdy agent nie pozwala na zmianę tempa – połącz bez niej (tempo zostaje z promptu)
      const c = await Conversation.startSession(opts).catch((err) => {
        if (!/override/i.test(String(err?.message || err))) throw err;
        delete opts.overrides;
        return Conversation.startSession(opts);
      });
      // „Zakończ” kliknięte w trakcie łączenia -> od razu zamknij tę sesję
      if (!starting) { await c.endSession().catch(() => {}); return; }
      conv = c;
      starting = false;
      setMuted(!shown); // onConnect mógł przyjść przed przypisaniem conv – zsynchronizuj wyciszenie
      setState(mode === "speaking" ? "speaking" : "listening", shown ? undefined : t("v_muted"));
      meter();
    } catch (err) {
      conv = null;
      starting = false;
      const denied = /permission|notallowed|denied/i.test(String(err?.name) + String(err?.message));
      setState("error", denied ? t("vMicDenied") : `${t("v_error")} (${err?.message || err})`);
    }
  }

  async function stop() {
    starting = false;
    unduck();
    spotlight(null);
    fab.classList.remove("live");
    const c = conv;
    conv = null;
    holding = false;
    stopMeter();
    if (c) await c.endSession().catch(() => {});
    setState("idle", t("vEnded"));
  }

  // kula reaguje na głośność: mikrofon, gdy słucha, głos agenta, gdy mówi
  function meter() {
    const tick = () => {
      if (!conv) return;
      let v = 0;
      try { v = mode === "speaking" ? conv.getOutputVolume() : (muted && !holding ? 0 : conv.getInputVolume()); } catch {}
      orb.style.setProperty("--vol", Math.min(1, v * 1.8).toFixed(3));
      // Neptun „mówi” tylko głosem agenta (broda opada w rytm głośności)
      orb.style.setProperty("--talk", mode === "speaking" ? Math.min(1, v * 2.4).toFixed(3) : "0");
      // tylko gdy użytkownik TRZYMA mikrofon: „jestem aktywny”, żeby pauza w zdaniu nie oddała głosu agentowi
      const now = performance.now();
      if (holding && now - lastPing > 700) {
        lastPing = now;
        try { conv.sendUserActivity(); } catch {}
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
  }
  function stopMeter() { cancelAnimationFrame(raf); orb.style.setProperty("--vol", "0"); orb.style.setProperty("--talk", "0"); }

  // ---------- narzędzia, które agent woła sam (nazwy jak w panelu ElevenLabs) ----------
  const short = (e) => ({
    id: e.id, title: e.title, when: e.start || e.date_from, venue: e.venue_name || null,
    price: e.my_price ? (e.my_price.basis === "free" ? "za darmo" : e.my_price.amount == null ? "brak danych o cenie" : `${e.my_price.basis === "from" ? "od " : ""}${e.my_price.amount} zł`) : null,
    travel_min: e.travel ? e.travel.minutes : null,
  });
  const planSummary = (p) => JSON.stringify({
    date: p.date, events: p.items.filter((i) => i.type === "event").map((i) => ({ start: i.start, end: i.end, title: i.event.title, venue: i.event.venue_name })),
    travel: p.items.filter((i) => i.type === "travel").map((i) => ({ leave: i.depart, to: i.to, minutes: i.minutes, mode: i.mode })),
    cost_pln: p.cost.total_known, unknown_prices: p.cost.unknown_count, budget: p.cost.budget,
    not_fitting: p.unscheduled.filter((u) => u.reason !== "other_day").map((u) => ({ title: u.event.title, reason: u.reason })),
  });
  const need = () => ctx.ensureSession();
  const clip = (txt, n) => (txt && txt.length > n ? `${txt.slice(0, n).replace(/\s+\S*$/, "")}…` : txt || null);
  let lastFound = new Map(); // ID -> karta z ostatniego search (ma cenę „dla mnie” i dojazd)
  let current = null;
  let browsing = "new"; // "new" = nowe propozycje, "skipped" = przeglądamy wcześniej pominięte (show_skipped)
  let currentEvent = null; // pełny obiekt wydarzenia na ekranie (do przeliczenia trasy po zmianie startu)
  let pendingRoute = Promise.resolve(null);
  // trasa dla agenta: czekamy najwyżej chwilę, żeby nie robić długich pauz w rozmowie
  const routeSoon = () => Promise.race([pendingRoute, new Promise((r) => setTimeout(() => r(null), 2500))]).then(routeForAgent).catch(() => null); // (current = ID wydarzenia na ekranie obok asystenta)
  const decided = new Set();  // już ocenione (chcę / nie) – nie wracają jako „następna”

  // karta „O tym mówię” w panelu: zdjęcie + kiedy / gdzie / ile; „Szczegóły” otwiera pełny panel z dołu
  function spotlight(e, i, n) {
    overlay.classList.toggle("has-focus", !!e);
    current = e?.id ?? null;
    currentEvent = e || null;
    pendingRoute = e ? routeTo(e) : Promise.resolve(null); // trasa na mapie obok – liczy się w tle
    focusEl.classList.remove("out-left", "out-right");
    if (!e) { focusEl.hidden = true; focusEl.innerHTML = ""; return; }
    const { esc } = ctx;
    const meta = [`🕒 ${ctx.shortWhen(e)}`, e.venue_name ? `📍 ${e.venue_name}` : null,
      e.my_price ? `🎟 ${ctx.shortPrice(e)}` : null, e.travel ? `🚋 ${e.travel.minutes} ${t("minutes")}` : null].filter(Boolean);
    focusEl.innerHTML = `
      <div class="vf-img">
        ${e.image_url ? `<img alt="" decoding="async">` : ""}
        <span class="vf-tag${browsing === "skipped" ? " skipped" : ""}">${esc(t(browsing === "skipped" ? "vSkippedTag" : "vNowTalking"))}${n > 1 ? ` · ${i + 1}/${n}` : ""}</span></div>
      <div class="vf-body">
        <h3>${esc(e.title)}</h3>
        <p class="vf-meta">${meta.map((m) => `<span${m.startsWith("🚋") ? ' class="vf-travel"' : ""}>${esc(m)}</span>`).join("")}</p>
        <div class="vf-actions">
          <button type="button" class="vf-no">✕ ${esc(t("no"))}</button>
          <button type="button" class="vf-more">${esc(t("details"))}</button>
          <button type="button" class="vf-like">♥ ${esc(t("yes"))}</button>
        </div>
      </div>`;
    focusEl.hidden = false;
    focusEl.classList.remove("pop"); void focusEl.offsetWidth; focusEl.classList.add("pop");
    ctx.loadEventImage(focusEl.querySelector(".vf-img img"), e.image_url);
    focusEl.querySelector(".vf-more").onclick = () => ctx.openSheet(e);
    focusEl.querySelector(".vf-like").onclick = async () => {
      await decide(e.id, true);
      log("sys", `♥ ${e.title}`);
      // agent wie, co kliknięto na ekranie
      try { conv?.sendContextualUpdate(`Użytkownik kliknął „Chcę” przy wydarzeniu ${e.id} („${e.title}”).`); } catch {}
    };
    focusEl.querySelector(".vf-no").onclick = async () => {
      const r = await decide(e.id, false);
      log("sys", `✕ ${e.title}`);
      const nx = r.next_event;
      try {
        conv?.sendContextualUpdate(`Użytkownik kliknął „Nie” przy ${e.id} („${e.title}”). ` + (nx
          ? `Na ekranie jest teraz następna propozycja: ${nx.id} („${nx.title}”). Opowiedz o niej krótko: ${JSON.stringify(nx)}`
          : "Nie ma więcej propozycji – zaproponuj zmianę dnia, pory albo budżetu."));
      } catch {}
    };
  }

  // karta odlatuje (lewo = nie, prawo = chcę)
  function flyOut(dir) {
    if (focusEl.hidden || matchMedia("(prefers-reduced-motion: reduce)").matches) return Promise.resolve();
    focusEl.classList.remove("pop");
    focusEl.classList.add(dir < 0 ? "out-left" : "out-right");
    return new Promise((r) => setTimeout(r, 380));
  }
  // pełne dane wydarzenia (baza + cena/dojazd z kart), ID musi istnieć w bazie
  async function full(id) {
    const base = await api(`/api/events/${encodeURIComponent(id)}`).catch(() => null);
    return base ? { ...base, ...(lastFound.get(id)?.c || ctx.cardFor(id) || {}) } : null;
  }
  // następna nieoceniona propozycja; gdy skończą się wyniki – nowe wyszukiwanie (backend pomija ocenione)
  async function nextProposal() {
    let ids = [...lastFound.keys()].filter((id) => !decided.has(id));
    if (!ids.length) {
      browsing = "new";
      const r = await api(`/api/session/${ctx.getSid()}/cards?n=5`);
      lastFound = new Map(r.cards.map((c, i) => [c.id, { c, i, n: r.cards.length }]));
      ids = [...lastFound.keys()].filter((id) => !decided.has(id));
    }
    if (!ids.length) { spotlight(null); return null; }
    const e = await full(ids[0]);
    const hit = lastFound.get(ids[0]);
    spotlight(e, hit.i, hit.n);
    ctx.focusCard(e.id);
    return e;
  }
  // „chcę” / „nie” – z głosu (like_event) albo z przycisków na karcie
  async function decide(id, liked) {
    await need();
    const r = await ctx.like(id, liked);
    decided.add(id);
    let next = null;
    if (id === current) {
      await flyOut(liked ? 1 : -1);
      if (liked) spotlight(null);              // po „chcę” agent sam wybiera, co dalej (plan albo następne)
      else next = await nextProposal();        // po „nie” od razu wskakuje następna propozycja
    }
    // przekroczony budżet -> opcje na ekranie obok asystenta (można kliknąć albo powiedzieć agentowi)
    const options = liked && r.budget?.over_by ? showBudgetChoice(r.budget, id) : null;
    return { r, options, next_event: next ? { ...details(next), route: await routeSoon() } : null, removed: !liked && id === current };
  }

  // plik do pobrania bez klikania (np. .ics z kalendarza)
  function download(href, name) {
    const a = document.createElement("a");
    a.href = href; a.download = name; a.hidden = true;
    document.body.appendChild(a); a.click(); a.remove();
  }
  // krótka karta informacyjna w miejscu propozycji (np. „Dodano do kalendarza”, „Nowy budżet”)
  function showInfo(icon, title, text, actions = []) {
    current = null;
    overlay.classList.add("has-focus");
    focusEl.classList.remove("out-left", "out-right");
    focusEl.innerHTML = `<div class="vb"><span class="vf-tag vb-tag info">${icon} ${ctx.esc(title)}</span>
      <p class="vb-sum">${ctx.esc(text)}</p>${actions.length ? `<div class="vb-acts">${actions.join("")}</div>` : ""}</div>`;
    focusEl.hidden = false;
    focusEl.classList.remove("pop"); void focusEl.offsetWidth; focusEl.classList.add("pop");
  }

  // ---------- budżet przekroczony: karta z opcjami (1, 2, 3…) – klik albo głos (resolve_budget) ----------
  let budgetOpts = null; // [{option:"1", kind, ids?, amount?, label}]
  const zl = (v) => `${Math.round(v * 100) / 100} zł`;
  const q = (x) => `„${String(x).replace(/^["„”'\s]+|["„”'\s]+$/g, "")}”`; // tytuł w cudzysłowie, bez podwójnych
  function budgetOptions(b, addedId) {
    const opts = [];
    (b.fixes || []).forEach((f) => {
      if (f.ids.length === 1 && f.ids[0] === addedId) return; // „usuń dodane” jest osobną opcją niżej
      opts.push({ kind: "remove", ids: f.ids, label: `${t("vbRemove")} ${f.titles.map(q).join(" + ")} – ${t("vbSaves")} ${zl(f.saves)}` });
    });
    if (addedId) {
      const it = (b.items || []).find((i) => i.id === addedId);
      opts.push({ kind: "undo", ids: [addedId], label: `${t("vbUndo")}${it ? ` ${q(it.title)}` : ""}` });
    }
    opts.push({ kind: "raise", amount: Math.ceil(b.spent), label: `${t("vbRaise")} ${zl(Math.ceil(b.spent))}` });
    opts.push({ kind: "fit", label: t("vbFit") });
    return opts.slice(0, 5).map((o, i) => ({ option: String(i + 1), ...o }));
  }
  function showBudgetChoice(b, addedId) {
    budgetOpts = budgetOptions(b, addedId);
    const { esc } = ctx;
    current = null;
    overlay.classList.add("has-focus");
    focusEl.classList.remove("out-left", "out-right");
    focusEl.innerHTML = `<div class="vb">
        <span class="vf-tag vb-tag">💸 ${esc(t("vbTitle"))}</span>
        <p class="vb-sum">${esc(t("vbSpent"))} <b>${zl(b.spent)}</b> · ${esc(t("vbBudget"))} <b>${zl(b.budget)}</b><br>
          <b class="vb-over">${esc(t("vbOver"))} ${zl(b.over_by)}</b></p>
        <p class="vb-ask">${esc(t("vbAsk"))}</p>
        <ol class="vb-list">${budgetOpts.map((o) => `<li><button type="button" data-opt="${o.option}"><span class="vb-n">${o.option}</span><span>${esc(o.label)}</span></button></li>`).join("")}</ol>
      </div>`;
    focusEl.hidden = false;
    focusEl.classList.remove("pop"); void focusEl.offsetWidth; focusEl.classList.add("pop");
    focusEl.querySelectorAll("[data-opt]").forEach((btn) => btn.addEventListener("click", async () => {
      const res = await applyBudget(btn.dataset.opt);
      try { conv?.sendContextualUpdate(`Użytkownik wybrał na ekranie opcję budżetu ${btn.dataset.opt}: ${res.chosen}. Wynik: ${JSON.stringify(res.budget)}. Nie wołaj resolve_budget drugi raz.`); } catch {}
    }));
    return budgetOpts.map((o) => ({ option: o.option, label: o.label }));
  }
  async function applyBudget(option) {
    const o = (budgetOpts || []).find((x) => x.option === String(option).replace(/\D/g, "") || x.kind === option);
    if (!o) return { error: "nie ma takiej opcji", options: (budgetOpts || []).map((x) => ({ option: x.option, label: x.label })) };
    const sid = ctx.getSid();
    if (o.kind === "remove" || o.kind === "undo") {
      let last;
      for (const id of o.ids) last = await api(`/api/session/${sid}/unlike`, { method: "POST", body: { event_id: id } });
      if (last) ctx.$("#liked-count").textContent = last.liked_count;
    } else if (o.kind === "raise") {
      await ctx.updateProfile({ budget: o.amount });
    } else if (o.kind === "fit") {
      const r = await api(`/api/session/${sid}/plan/modify`, { method: "POST", body: { ops: [{ op: "fit_budget" }] } });
      ctx.show("plan");
      if (r.plan) drawPlanRoute(r.plan);
    }
    const b = await api(`/api/session/${sid}/budget`);
    if (b.over_by && o.kind !== "fit") showBudgetChoice(b, null); // nadal za dużo -> nowe opcje
    else { budgetOpts = null; await flyOut(1); spotlight(null); log("sys", `✅ ${t("vbOk")}`); }
    return { chosen: o.label, budget: { budget: b.budget, spent: b.spent, left: b.left, over_by: b.over_by },
      ...(b.over_by && o.kind !== "fit" ? { still_over: true, options: budgetOpts.map((x) => ({ option: x.option, label: x.label })) } : {}) };
  }
  const details = (e) => ({
    id: e.id, title: e.title, start: e.start || e.date_from || null, end: e.end || e.date_to || null,
    venue: e.venue_name || null, address: e.address || null, district: e.district || null,
    price_for_user: e.my_price ? short(e).price : null,
    price_normal: e.price_normal ?? null, price_reduced: e.price_reduced ?? null, is_free: e.is_free ?? null,
    discounts: (e.discounts || []).map((d) => ({ type: d.type, price: d.price ?? null })),
    indoor: e.indoor ?? null, accessibility: e.accessibility || null, age_min: e.age_min ?? null,
    travel_min: e.travel ? e.travel.minutes : null, category: e.category || null,
    description: clip(e.description, 700) || "źródło nie podaje opisu", source: e.source || null,
  });

  // ---------- tempo i braki w profilu ----------
  const PACE_KEY = "gnd_voice_slow";
  function slowPace() {
    const p = ctx.getProfile();
    let manual = null;
    try { manual = localStorage.getItem(PACE_KEY); } catch {}
    if (manual != null) return manual === "1";
    return !!(p.needs?.senior || (p.age && Number(p.age) > 60) || document.body.classList.contains("big"));
  }
  function renderPace() {
    if (!paceBox) return;
    const on = slowPace();
    paceBox.setAttribute("aria-pressed", String(on));
    paceBox.textContent = `🐢 ${t(on ? "vPaceOn" : "vPaceOff")}`;
  }
  paceBox?.addEventListener("click", () => {
    const on = !slowPace();
    try { localStorage.setItem(PACE_KEY, on ? "1" : "0"); } catch {}
    renderPace();
    // w trakcie rozmowy: tempo głosu zmieni się od następnej rozmowy, ale styl mówienia od razu
    try { conv?.sendContextualUpdate(on ? "Użytkownik prosi: mów wolniej, krótkimi i prostymi zdaniami, jedna informacja naraz." : "Użytkownik prosi: możesz mówić normalnym tempem."); } catch {}
  });
  function missingInfo(p) {
    const miss = [];
    if (!p.start?.lat) miss.push("skąd rusza (dzielnica albo adres)");
    if (!p.when?.day || p.when.day === "today" && p.when.slot === "now" && !p.interests?.length) miss.push("kiedy ma czas (dzień, pora)");
    if (p.budget == null) miss.push("ile chce wydać");
    if (!p.interests?.length) miss.push("co lubi");
    return miss.length ? miss.join("; ") : "nic – profil jest kompletny";
  }

  // ---------- mapa na żywo obok asystenta: start + trasa po ulicach (komunikacja / pieszo / auto) ----------
  let vmap = null, routeLayer = null, startLayer = null, routeMode = "transit", lastRoute = null, lastTarget = null;
  const COL = { tram: "#c0283d", bus: "#1a5fd0", walk: "#6b4f3a", car: "#7a4fd0" };
  function ensureMap() {
    if (!mapBox || !window.L) return null;
    mapBox.hidden = false;
    overlay.classList.add("has-map");
    if (!vmap) {
      vmap = L.map($("#voice-map-canvas"), { zoomControl: false, attributionControl: true }).setView([54.372, 18.638], 12);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(vmap);
      routeLayer = L.layerGroup().addTo(vmap);
      startLayer = L.layerGroup().addTo(vmap);
    }
    setTimeout(() => vmap.invalidateSize(), 60);
    return vmap;
  }
  // dopasuj widok po przeliczeniu rozmiaru panelu (układ zmienia się, gdy pojawia się/znika propozycja)
  function fit(pts, maxZoom) {
    setTimeout(() => { vmap.invalidateSize(); vmap.fitBounds(L.latLngBounds(pts), { padding: [28, 28], maxZoom, animate: false }); }, 150);
  }
  function drawStart(keepView = false) {
    const s = ctx.getProfile().start;
    if (!ensureMap()) return;
    startLayer.clearLayers();
    if (s?.lat == null) { mapSum.textContent = t("vMapNoStart"); return; }
    L.marker([s.lat, s.lon], { icon: ctx.homeIcon(), zIndexOffset: 1000 })
      .bindTooltip(ctx.esc(s.name || t("start")), { permanent: true, direction: "right", offset: [16, -18], className: "home-tip" }).addTo(startLayer);
    if (!lastRoute && !keepView) { vmap.setView([s.lat, s.lon], 13); mapSum.textContent = `🏠 ${s.name || ""}`; }
  }
  const hhmm = (iso) => (iso ? new Date(iso).toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" }) : "");
  function line(path, color, dashed, weight = 5) {
    return L.polyline(path, { color, weight, opacity: .9, ...(dashed ? { dashArray: "2 9", lineCap: "round" } : {}) }).addTo(routeLayer);
  }
  function drawRoute(r, target) {
    if (!ensureMap()) return;
    routeLayer.clearLayers();
    const pts = [];
    if (routeMode === "car" && r.car?.path) {
      line(r.car.path, COL.car, !r.car.street, 6); pts.push(...r.car.path);
    } else if (r.transit) {
      r.transit.legs.forEach((l) => {
        if (!l.path) return;
        if (l.type === "ride") {
          line(l.path, l.vehicle === "tramwaj" ? COL.tram : COL.bus, false, 6)
            .bindPopup(`${l.vehicle === "tramwaj" ? "🚋" : "🚌"} <b>${ctx.esc(l.line)}</b> ${ctx.esc(l.from_stop)} ${hhmm(l.depart)} → ${ctx.esc(l.to_stop)} ${hhmm(l.arrive)}`);
          L.circleMarker(l.path[0], { radius: 6, color: "#1d1b19", fillColor: "#ffd98a", fillOpacity: 1, weight: 2 })
            .bindTooltip(`${ctx.esc(l.from_stop)} · ${hhmm(l.depart)}`).addTo(routeLayer);
        } else line(l.path, COL.walk, true, 5);
        pts.push(...l.path);
      });
    } else if (r.path) { line(r.path, COL.walk, true, 5); pts.push(...r.path); }
    if (target) L.marker(target, { icon: currentEvent ? ctx.eventIcon(currentEvent, "sel") : ctx.numIcon("★") }).addTo(routeLayer);
    if (pts.length) fit(pts, 16);
    mapSum.innerHTML = routeText(r);
    mapBox.querySelectorAll("[data-rmode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.rmode === routeMode)));
  }
  function routeText(r) {
    if (routeMode === "car") return r.car?.minutes ? `🚗 ${r.car.minutes} ${t("minutes")} · ${r.car.km} km <span class="est">(${t("vEstimate")})</span>` : t("vNoRoute");
    if (r.transit) {
      const rides = r.transit.legs.filter((l) => l.type === "ride").map((l) => `${l.vehicle === "tramwaj" ? "🚋" : "🚌"} ${ctx.esc(l.line)}`).join(" → ");
      return `${rides} · ${r.minutes} ${t("minutes")} · ${t("vLeave")} ${hhmm(r.depart)}`;
    }
    if (r.mode === "pieszo") return `🚶 ${r.minutes} ${t("minutes")}`;
    return r.minutes ? `≈ ${r.minutes} ${t("minutes")} <span class="est">(${t("vEstimate")})</span>` : t("vNoRoute");
  }
  mapBox?.querySelectorAll("[data-rmode]").forEach((b) => b.addEventListener("click", () => {
    routeMode = b.dataset.rmode;
    if (lastRoute) drawRoute(lastRoute, lastTarget);
  }));
  // nowy punkt startu: przesuń 🏠, przelicz trasę do omawianego wydarzenia (dla agenta – z krótkim limitem czasu)
  async function afterStartChange() {
    lastRoute = null;
    drawStart();
    // propozycje mają czas dojazdu liczony od startu – pobierz je od nowa (te same ID, nowe dojazdy)
    if (lastFound.size) {
      const r = await api(`/api/session/${ctx.getSid()}/cards?n=20`).catch(() => null);
      (r?.cards || []).forEach((c) => { const hit = lastFound.get(c.id); if (hit) hit.c = { ...hit.c, ...c }; });
    }
    if (!currentEvent) return null;
    const hit = lastFound.get(currentEvent.id);
    spotlight({ ...currentEvent, ...(hit?.c || {}) }, hit?.i ?? 0, hit?.n ?? 1); // karta z nowym dojazdem + nowa trasa na mapie
    return routeSoon();
  }
  // trasa do wydarzenia: z rozkładu (na godzinę startu) + dojścia i auto po ulicach
  async function routeTo(e) {
    const s = ctx.getProfile().start || {};
    if (s.lat == null || e.lat == null) { drawStart(); return null; }
    const n = ctx.getProfile().needs || {};
    const q = new URLSearchParams({ from_lat: s.lat, from_lon: s.lon, to_lat: e.lat, to_lon: e.lon,
      no_transfers: !!n.no_transfers, slow: !!(n.mobility || n.senior) });
    if (e.start && new Date(e.start) > new Date()) q.set("arrive_by", e.start);
    const r = await api(`/api/live_route?${q}`).catch(() => null);
    if (!r || current !== e.id) return r;
    lastRoute = r; lastTarget = [e.lat, e.lon];
    // czas dojazdu na karcie = ta sama trasa co na mapie (rozkład ZTM), a nie szacunek z odległości
    if (r.minutes != null) {
      const meta = focusEl.querySelector(".vf-meta");
      let tr = meta?.querySelector(".vf-travel");
      if (meta && !tr) { tr = document.createElement("span"); tr.className = "vf-travel"; meta.appendChild(tr); }
      if (tr) tr.textContent = `${r.transit ? "🚋" : r.mode === "pieszo" ? "🚶" : "🚋"} ${r.minutes} ${t("minutes")}`;
    }
    drawStart(true); drawRoute(r, lastTarget);
    return r;
  }
  const routeForAgent = (r) => r && ({
    mode: r.transit ? "komunikacja ZTM" : r.mode, minutes: r.minutes, leave_at: r.depart, arrive: r.arrive, estimated: r.estimated,
    lines: r.transit ? r.transit.legs.filter((l) => l.type === "ride").map((l) => `${l.vehicle} ${l.line} z ${l.from_stop} o ${hhmm(l.depart)} do ${l.to_stop}`) : [],
    car_minutes: r.car?.minutes ?? null,
  });
  // cały plan na mapie (zmienia się na żywo po plan_* / modify_plan)
  function drawPlanRoute(p) {
    if (!ensureMap()) return;
    lastRoute = null; routeLayer.clearLayers(); drawStart(true);
    const s = ctx.getProfile().start || {};
    const home = s.lat != null ? [s.lat, s.lon] : null;
    const evs = p.items.filter((i) => i.type === "event");
    const pts = home ? [home] : [];
    let prev = home, ei = 0, n = 0;
    p.items.forEach((it) => {
      if (it.type === "event") {
        const e = it.event; n += 1;
        if (e.lat != null) {
          pts.push([e.lat, e.lon]);
          L.marker([e.lat, e.lon], { icon: ctx.numIcon(n) })
            .bindTooltip(`${n}. ${ctx.esc(e.title)} · ${hhmm(it.start)}`).addTo(routeLayer);
        }
        return;
      }
      if (it.type !== "travel") return;
      const ev = it.home ? null : evs[ei++]?.event;
      const target = it.home ? home : (ev?.lat != null ? [ev.lat, ev.lon] : null);
      let cur = prev;
      const walkTo = (a, b) => { if (a && b) streetLine(a, b, "foot", COL.walk, true); };
      if (it.transit) {
        it.transit.legs.filter((l) => l.type === "ride").forEach((l) => {
          walkTo(cur, l.path[0]);
          line(l.path, it.home ? COL.car : (l.vehicle === "tramwaj" ? COL.tram : COL.bus), !!it.home, 6);
          pts.push(...l.path); cur = l.path[l.path.length - 1];
        });
        walkTo(cur, target);
      } else if (cur && target) streetLine(cur, target, "foot", COL.walk, true);
      prev = target || prev;
    });
    if (pts.length > 1) fit(pts, 15);
    const cost = p.cost?.total_known;
    mapSum.innerHTML = `🗺 ${t("vStops")}: ${n}${cost != null ? ` · ${cost} zł` : ""}`;
  }
  // odcinek po ulicach: najpierw cienka linia szacunkowa, potem podmiana na drogę z OSRM
  function streetLine(a, b, mode, color, dashed) {
    const tmp = line([a, b], color, true, 3);
    const q = new URLSearchParams({ from_lat: a[0], from_lon: a[1], to_lat: b[0], to_lon: b[1], mode });
    api(`/api/street?${q}`).then((r) => { if (r?.path && routeLayer.hasLayer(tmp)) { routeLayer.removeLayer(tmp); line(r.path, color, dashed, 5); } }).catch(() => {});
  }

  const tools = {
    async save_profile(a = {}) {
      const patch = {};
      if (a.interests) patch.interests = Array.isArray(a.interests) ? a.interests : String(a.interests).split(/[,;]\s*/).filter(Boolean);
      if ("budget" in a) patch.budget = a.budget === null || a.budget === "" ? null : Number(a.budget);
      if (a.price_pref) patch.price_pref = a.price_pref;
      if (a.day || a.slot) patch.when = { ...(a.day ? { day: a.day } : {}), ...(a.slot ? { slot: a.slot } : {}) };
      if (a.start) patch.start = a.start;
      if (a.needs) patch.needs = a.needs;
      if (a.discounts) patch.discounts = Array.isArray(a.discounts) ? a.discounts : String(a.discounts).split(/[,;]\s*/).filter(Boolean);
      const r = await ctx.updateProfile(patch);
      if (patch.start) await afterStartChange();
      return JSON.stringify({ ok: true, saved: r });
    },
    async search({ n = 5 } = {}) {
      await need();
      const r = await api(`/api/session/${ctx.getSid()}/cards?n=${Math.min(10, Number(n) || 5)}`);
      browsing = "new";
      lastFound = new Map(r.cards.map((c, i) => [c.id, { c, i, n: r.cards.length }]));
      spotlight(r.cards[0], 0, r.cards.length); // propozycje pokazujemy obok asystenta, bez przełączania ekranu pod spodem
      return JSON.stringify(r.cards.map((c) => ({ ...short(c), about: clip(c.description, 160) })));
    },
    async like_event({ event_id, liked = true }) {
      const yes = liked !== false && liked !== "false";
      const { r, next_event, options } = await decide(String(event_id), yes);
      return JSON.stringify({ ok: true, budget_left: r.budget?.left ?? null, over_budget_by: r.budget?.over_by || 0,
        ...(options ? { budget_options: options, note_budget: "Budżet przekroczony – opcje są na ekranie z numerami. Przeczytaj je krótko (numer + skrót) i zapytaj, którą wybrać; potem resolve_budget z numerem." } : {}),
        conflicts: (r.conflicts || []).map((c) => ({ title: c.title, kind: c.kind, start: c.start })),
        ...(yes ? {} : next_event
          ? { next_event, note: "Odrzucona propozycja zniknęła, na ekranie jest już next_event – opowiedz o nim (nie wołaj show_event)." }
          : { next_event: null, note: "Brak kolejnych propozycji – zaproponuj inny dzień, porę albo budżet." }) });
    },
    async plan_day({ date } = {}) { await need(); const p = await ctx.showPlan("day", date); drawPlanRoute(p); return planSummary(p); },
    async plan_evening({ date } = {}) { await need(); const p = await ctx.showPlan("evening", date); drawPlanRoute(p); return planSummary(p); },
    async plan_week() {
      await need();
      const w = await api(`/api/session/${ctx.getSid()}/week`);
      ctx.show("plan");
      return JSON.stringify({ days: w.days.map((d) => ({ date: d.date, events: d.events.map((e) => ({ start: e.start, title: e.title, price: e.price })), cost: d.cost.total_known })), total: w.total_known });
    },
    async modify_plan({ command }) {
      await need();
      const r = await ctx.modifyPlan(String(command || ""));
      if (r.plan) drawPlanRoute(r.plan);
      return JSON.stringify({ understood: r.understood, applied: r.applied, plan: JSON.parse(planSummary(r.plan)) });
    },
    // „zmień budżet na 80 zł” – zapis w profilu + karta z nowym stanem (i opcjami, jeśli nadal za dużo)
    async set_budget({ budget } = {}) {
      await need();
      const raw = String(budget ?? "");
      const noLimit = budget === null || /brak|bez|no limit|none/i.test(raw);
      const num = raw.replace(",", ".").match(/\d+(\.\d+)?/);
      if (!noLimit && !num) return JSON.stringify({ error: "Nie rozumiem kwoty – dopytaj o liczbę w zł, np. 80." });
      const v = noLimit ? null : Number(num[0]);
      await ctx.updateProfile({ budget: v });
      const b = await api(`/api/session/${ctx.getSid()}/budget`);
      if (b.over_by) return JSON.stringify({ ok: true, budget: b.budget, spent: b.spent, over_by: b.over_by, budget_options: showBudgetChoice(b, null) });
      budgetOpts = null;
      showInfo("💰", t("vbSet"), v == null ? t("vbNoLimit") : `${t("vbBudget")} ${zl(v)} · ${t("vbSpent")} ${zl(b.spent)} · ${t("left")} ${zl(b.left)}`);
      return JSON.stringify({ ok: true, budget: b.budget, spent: b.spent, left: b.left });
    },
    // dodaj do kalendarza: jedno wydarzenie (najpierw „Chcę”, jeśli jeszcze nie) albo wszystkie wybrane
    async add_to_calendar({ event_id } = {}) {
      await need();
      const sid = ctx.getSid();
      let ids = null, title = null;
      if (event_id) {
        const e = await full(String(event_id));
        if (!e) return JSON.stringify({ error: "nie ma takiego wydarzenia – użyj ID z search" });
        if (!e.start && !e.date_from) return JSON.stringify({ error: "źródło nie podaje terminu – nie da się dodać do kalendarza" });
        const liked = (await api(`/api/session/${sid}/liked`)).events.some((x) => x.id === e.id);
        if (!liked) await ctx.like(e.id, true);
        ids = [e.id]; title = e.title;
        const href = `/api/session/${sid}/calendar.ics?ids=${encodeURIComponent(e.id)}`;
        download(href, "GDApka.ics");
        showInfo("📅", t("vcAdded"), `„${e.title}” · ${ctx.shortWhen(e)}`,
          [`<a class="btn ghost small" href="${ctx.esc(ctx.gcalLink(e))}" target="_blank" rel="noopener">＋ Google</a>`,
           `<a class="btn ghost small" href="${ctx.esc(href)}" download="GDApka.ics">📥 .ics</a>`]);
      } else {
        const evs = (await api(`/api/session/${sid}/liked`)).events.filter((x) => x.start || x.date_from);
        if (!evs.length) return JSON.stringify({ error: "Brak wybranych wydarzeń – najpierw like_event." });
        download(`/api/session/${sid}/calendar.ics`, "GDApka.ics");
        await ctx.openCalendar(); // okno „Twój kalendarz” z przyciskami Google przy każdym
        ids = evs.map((x) => x.id);
      }
      return JSON.stringify({ ok: true, added: ids.length, title, note: "Plik kalendarza (.ics) został pobrany – wystarczy go otworzyć; jest też przycisk Google na ekranie." });
    },
    // „ruszam z Oliwy / z Dworca Głównego / z Kartuskiej 100” – zmiana punktu startu od razu: mapa, trasa, propozycje
    async set_start({ place } = {}) {
      await need();
      const name = String(place || "").trim();
      if (!name) return JSON.stringify({ error: "Podaj miejsce: dzielnicę, przystanek albo adres w Gdańsku." });
      const r = await ctx.updateProfile({ start: name });
      if (!r.start_found) return JSON.stringify({ error: `Nie znalazłem „${name}” w Gdańsku – dopytaj o dzielnicę, przystanek albo ulicę z numerem.` });
      const s = ctx.getProfile().start;
      const route = await afterStartChange();
      return JSON.stringify({ ok: true, start: s.name, ...(route ? { route_to_current_event: route } : {}),
        note: "Start zmieniony – mapa, trasa i propozycje (dojazd) są już przeliczone na ekranie." });
    },
    // „pokaż, co odrzuciłem / co pominąłem” – wcześniej pominięte wracają po kolei do karty obok asystenta
    async show_skipped({ n = 10 } = {}) {
      await need();
      const r = await api(`/api/session/${ctx.getSid()}/skipped`);
      const list = r.events.slice(0, Math.min(20, Number(n) || 10));
      if (!list.length) return JSON.stringify({ count: 0, note: "Rozmówca niczego jeszcze nie pominął (albo pominięte już się odbyły)." });
      browsing = "skipped";
      list.forEach((e) => decided.delete(e.id)); // znów do oceny: „Nie” pokaże następne pominięte, „Chcę” doda
      lastFound = new Map(list.map((c, i) => [c.id, { c, i, n: list.length }]));
      spotlight(list[0], 0, list.length);
      return JSON.stringify({ count: list.length, shown_first: list[0].id,
        events: list.map((c) => ({ ...short(c), about: clip(c.description, 140) })),
        note: "Pierwsze pominięte jest na ekranie. Opowiadaj po kolei (show_event z ID); „jednak chcę” → like_event, „nie” → like_event liked=false (pokaże się następne pominięte)." });
    },
    async resolve_budget({ option } = {}) {
      await need();
      if (!budgetOpts) return JSON.stringify({ error: "Nie ma teraz otwartych opcji budżetu – sprawdź budget_status." });
      return JSON.stringify(await applyBudget(String(option ?? "")));
    },
    async budget_status() {
      await need();
      const b = await api(`/api/session/${ctx.getSid()}/budget`);
      return JSON.stringify({ budget: b.budget, spent: b.spent, left: b.left, over_by: b.over_by, unknown_prices: b.unknown_count, fixes: b.fixes.map((f) => ({ remove: f.titles, saves: f.saves })) });
    },
    async travel_time({ event_id }) {
      const e = await api(`/api/events/${encodeURIComponent(event_id)}`); // ID musi istnieć w bazie
      const s = ctx.getProfile().start || {};
      if (s.lat == null || e.lat == null) return JSON.stringify({ error: "brak współrzędnych startu albo miejsca" });
      const q = new URLSearchParams({ from_lat: s.lat, from_lon: s.lon, to_lat: e.lat, to_lon: e.lon, ...(e.start ? { arrive_by: e.start } : {}) });
      const r = await api(`/api/travel_time?${q}`);
      return JSON.stringify({ minutes: r.minutes, mode: r.mode, leave_at: r.depart, arrive: r.arrive, estimated: r.estimated });
    },
    // agent mówi o konkretnym wydarzeniu -> pokaż je obok (panel + wierzch talii) i oddaj pełne dane do opowiedzenia
    async show_event({ event_id }) {
      const id = String(event_id || "");
      const hit = lastFound.get(id);
      const e = await full(id);
      if (!e) return JSON.stringify({ error: "nie ma takiego wydarzenia – użyj ID z search" });
      spotlight(e, hit?.i ?? 0, hit?.n ?? 1);
      ctx.focusCard(id);
      return JSON.stringify({ ...details(e), route: await routeSoon() });
    },
    async show_view({ view }) {
      const map = { karty: "swipe", cards: "swipe", mapa: "explore", map: "explore", plan: "plan", profil: "profile", profile: "profile", wybrane: "liked", liked: "liked" };
      ctx.show(map[view] || view);
      return "ok";
    },
  };

  // Narzędzia wykonujemy PO KOLEI: agent potrafi zawołać save_profile i search naraz – wtedy search
  // szukał jeszcze na stary dzień (audyt rozmów: „jutro” dawało wyniki z dziś). Kolejka = zawsze świeży profil.
  // W trakcie pokazujemy, co agent robi („Szukam wydarzeń…”, „Układam plan…”).
  let toolQueue = Promise.resolve();
  for (const [name, fn] of Object.entries(tools)) {
    tools[name] = (args) => {
      const run = async () => {
        setState("thinking", t("vTool_" + name) || t("v_thinking"));
        try { return await fn(args); }
        finally { if (conv && glass.dataset.state === "thinking") setState("thinking"); }
      };
      const p = toolQueue.then(run, run);
      toolQueue = p.catch(() => {});
      return p;
    };
  }

  // ---------- mikrofon: przytrzymaj = mów, puść = odpowiedź; dotknij = wł./wył. ----------
  function setMuted(m) {
    muted = m;
    try { conv?.setMicMuted(m); } catch {}
    renderMic();
  }
  // naciśnięcie mikrofonu, gdy agent mówi (także powitanie): od razu go ściszamy – użytkownik chce mówić teraz.
  // Głośność wraca, gdy serwer potwierdzi przerwanie albo zacznie się nowa odpowiedź po wypowiedzi użytkownika.
  let ducked = false, duckTimer = 0;
  function duck() {
    if (!conv || mode !== "speaking" || ducked) return;
    ducked = true;
    try { conv.setVolume({ volume: 0 }); } catch {}
  }
  function unduck() {
    clearTimeout(duckTimer);
    if (!ducked) return;
    ducked = false;
    try { conv?.setVolume({ volume: 1 }); } catch {}
  }
  function pressStart() {
    if (!conv || holding) return;
    duck();
    holding = true; pressAt = performance.now(); wasMuted = muted;
    setMuted(false); // słuchamy od razu, żeby nie uciąć początku wypowiedzi
    try { conv.sendUserActivity(); } catch {}
    lastPing = performance.now();
    clearTimeout(holdTimer);
    holdTimer = setTimeout(() => { if (holding) { holdShown = true; setState("listening", t("v_holding")); } }, HOLD_MS);
  }
  function pressEnd() {
    if (!holding) return;
    holding = false;
    clearTimeout(holdTimer);
    holdShown = false;
    const held = performance.now() - pressAt;
    if (ducked) { clearTimeout(duckTimer); duckTimer = setTimeout(unduck, 5000); } // awaryjnie: głos wraca najpóźniej po 5 s
    if (held >= HOLD_MS) {
      setMuted(true); // puszczone po przytrzymaniu: koniec wypowiedzi -> agent odpowiada od razu
      setState("thinking");
    } else {
      setMuted(!wasMuted); // krótkie dotknięcie: przełącz słuchanie
      setState("listening", idleStatus());
    }
  }
  micBtn.addEventListener("pointerdown", (ev) => { ev.preventDefault(); micBtn.setPointerCapture?.(ev.pointerId); pressStart(); });
  micBtn.addEventListener("pointerup", pressEnd);
  micBtn.addEventListener("pointercancel", pressEnd);
  micBtn.addEventListener("contextmenu", (ev) => ev.preventDefault()); // długie przytrzymanie na telefonie
  micBtn.addEventListener("keydown", (ev) => { if ((ev.key === "Enter" || ev.key === " ") && !ev.repeat) { ev.preventDefault(); pressStart(); } });
  micBtn.addEventListener("keyup", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pressEnd(); } });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === " " && !ev.repeat && conv && !overlay.hidden && document.activeElement !== micBtn && !/INPUT|TEXTAREA|BUTTON/.test(document.activeElement?.tagName)) { ev.preventDefault(); pressStart(); }
  });
  document.addEventListener("keyup", (ev) => { if (ev.key === " " && holding && document.activeElement !== micBtn) { ev.preventDefault(); pressEnd(); } });

  // ---------- wąskie okno + ekran kart: kula w rzędzie przycisków „Nie | 🎙 | Chcę” ----------
  const fabHome = { parent: fab.parentElement, next: fab.nextSibling };
  const narrowMq = matchMedia("(max-width: 899px)");
  function placeFab() {
    const row = document.querySelector("#view-swipe .swipe-buttons");
    const inline = narrowMq.matches && document.body.dataset.view === "swipe" && row && !row.closest("[hidden]");
    if (inline && fab.parentElement !== row) {
      row.insertBefore(fab, row.querySelector("#btn-yes"));
      fab.classList.add("inline");
    } else if (!inline && fab.classList.contains("inline")) {
      fabHome.parent.insertBefore(fab, fabHome.next && fabHome.next.parentNode === fabHome.parent ? fabHome.next : null);
      fab.classList.remove("inline");
    }
  }
  new MutationObserver(placeFab).observe(document.body, { attributes: true, attributeFilter: ["data-view"] });
  narrowMq.addEventListener?.("change", placeFab);
  placeFab();

  // ---------- zdarzenia ----------
  for (const trigger of [fab, $("#hero-voice")]) {
    trigger.addEventListener("click", () => open(trigger).catch(console.error));
  }
  // ✕ w prawym górnym rogu = to samo co „Zakończ”: kończy rozmowę i zamyka panel
  $("#voice-x").addEventListener("click", async () => {
    try { if (conv || starting) await stop(); await close(); } catch (err) { console.error(err); }
  });
  overlay.addEventListener("click", (ev) => { if (ev.target === overlay || ev.target.classList.contains("voice-stage")) close().catch(console.error); });
  // Escape chowa panel (rozmowa trwa w tle, mikrofon wyciszony); kończy ją tylko „Zakończ”
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && !overlay.hidden && !document.querySelector("dialog[open]")) close().catch(console.error); });
  mainBtn.addEventListener("click", () => (conv || starting ? stop() : start()).catch(console.error));
  setState("idle");
  return { open, close };
}
