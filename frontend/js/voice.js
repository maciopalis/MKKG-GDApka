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
  let conv = null, raf = 0, mode = "listening", config = null;
  let starting = false; // trwa łączenie – drugi start (klik, auto-start) jest ignorowany, inaczej agent wita się 2×
  let shown = false; // panel otwarty? (ustawiane od razu, nie po animacji)
  // Mikrofon: przytrzymaj = mów (agent nie wchodzi w słowo), puść = agent od razu odpowiada;
  // krótkie dotknięcie = włącz/wyłącz słuchanie. Spacja działa tak samo jak przytrzymanie.
  const HOLD_MS = 350;
  let muted = false, holding = false, pressAt = 0, wasMuted = false, lastPing = 0;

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
    const st = holding ? "holding" : muted ? "muted" : "on";
    micBtn.dataset.mic = st;
    micBtn.setAttribute("aria-pressed", String(!muted || holding));
    micBtn.innerHTML = `<span class="mic-ico" aria-hidden="true">${st === "muted" ? "🔇" : "🎙"}</span><span>${t("vMic_" + st)}</span>`;
  }
  const idleStatus = () => (muted ? t("v_muted") : t("v_listening"));
  const log = (who, text) => {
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

  async function open() {
    shown = true;
    fab.classList.remove("live");
    overlay.hidden = false;
    fab.classList.add("away");
    overlay.classList.add("in");
    await flip(false);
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

  // ✕ / Escape / klik obok: tylko CHOWA panel – rozmowa trwa dalej (mikrofon wyciszony). Kończy ją „Zakończ”.
  async function close() {
    shown = false;
    setMuted(true); holding = false; // także gdy dopiero się łączy
    fab.classList.toggle("live", !!conv || glass.dataset.state === "connecting");
    overlay.classList.remove("in");
    await flip(true);
    overlay.hidden = true;
    fab.classList.remove("away");
    fab.focus();
  }

  // ---------- rozmowa ----------
  async function start() {
    if (!config?.configured) { setState("unconfigured"); return; }
    if (!window.isSecureContext) { setState("error", t("vInsecure")); return; }
    if (conv || starting) return;
    starting = true;
    setState("connecting");
    try {
      const [{ Conversation }, sess] = await Promise.all([import(SDK_URL), api("/api/voice/session")]);
      const p = ctx.getProfile();
      const c = await Conversation.startSession({
        ...(sess.signed_url ? { signedUrl: sess.signed_url } : { agentId: sess.agent_id }),
        // kontekst dla agenta (bez danych osobowych: wieku i płci nie wysyłamy)
        dynamicVariables: {
          today: new Date().toISOString().slice(0, 10),
          ui_language: ctx.lang(),
          start_place: p.start?.name || "",
          budget_pln: p.budget ?? "brak limitu",
          interests: (p.interests || []).join(", "),
        },
        clientTools: tools,
        onConnect: () => { setMuted(!shown); fab.classList.toggle("live", !shown); setState("listening", shown ? undefined : t("v_muted")); },
        onDisconnect: () => { conv = null; holding = false; stopMeter(); fab.classList.remove("live"); setState("idle", t("vEnded")); },
        onError: (msg) => { log("sys", `⚠ ${msg}`); },
        onModeChange: ({ mode: m }) => {
          mode = m;
          if (m === "speaking") setState("speaking");
          else if (glass.dataset.state !== "thinking") setState("listening", holding ? t("v_holding") : idleStatus());
        },
        onMessage: ({ source, message }) => {
          log(source === "user" ? "me" : "ai", message);
          // użytkownik skończył mówić, agent jeszcze nie mówi -> pokaż, że myśli (zamiast ciszy)
          if (source === "user" && mode !== "speaking" && !holding) setState("thinking");
        },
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
  let current = null;         // ID wydarzenia, które teraz jest na ekranie obok asystenta
  const decided = new Set();  // już ocenione (chcę / nie) – nie wracają jako „następna”

  // karta „O tym mówię” w panelu: zdjęcie + kiedy / gdzie / ile; „Szczegóły” otwiera pełny panel z dołu
  function spotlight(e, i, n) {
    overlay.classList.toggle("has-focus", !!e);
    current = e?.id ?? null;
    focusEl.classList.remove("out-left", "out-right");
    if (!e) { focusEl.hidden = true; focusEl.innerHTML = ""; return; }
    const { esc } = ctx;
    const meta = [`🕒 ${ctx.shortWhen(e)}`, e.venue_name ? `📍 ${e.venue_name}` : null,
      e.my_price ? `🎟 ${ctx.shortPrice(e)}` : null, e.travel ? `🚋 ${e.travel.minutes} ${t("minutes")}` : null].filter(Boolean);
    focusEl.innerHTML = `
      <div class="vf-img${e.image_url ? "" : " none"}" ${e.image_url ? `style="background-image:url('${esc(e.image_url)}')"` : ""}>
        <span class="vf-tag">${esc(t("vNowTalking"))}${n > 1 ? ` · ${i + 1}/${n}` : ""}</span></div>
      <div class="vf-body">
        <h3>${esc(e.title)}</h3>
        <p class="vf-meta">${meta.map((m) => `<span>${esc(m)}</span>`).join("")}</p>
        <div class="vf-actions">
          <button type="button" class="vf-no">✕ ${esc(t("no"))}</button>
          <button type="button" class="vf-more">${esc(t("details"))}</button>
          <button type="button" class="vf-like">♥ ${esc(t("yes"))}</button>
        </div>
      </div>`;
    focusEl.hidden = false;
    focusEl.classList.remove("pop"); void focusEl.offsetWidth; focusEl.classList.add("pop");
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
    return { r, next_event: next ? details(next) : null, removed: !liked && id === current };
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
      return JSON.stringify({ ok: true, saved: r });
    },
    async search({ n = 5 } = {}) {
      await need();
      const r = await api(`/api/session/${ctx.getSid()}/cards?n=${Math.min(10, Number(n) || 5)}`);
      lastFound = new Map(r.cards.map((c, i) => [c.id, { c, i, n: r.cards.length }]));
      spotlight(r.cards[0], 0, r.cards.length); // propozycje pokazujemy obok asystenta, bez przełączania ekranu pod spodem
      return JSON.stringify(r.cards.map((c) => ({ ...short(c), about: clip(c.description, 160) })));
    },
    async like_event({ event_id, liked = true }) {
      const yes = liked !== false && liked !== "false";
      const { r, next_event } = await decide(String(event_id), yes);
      return JSON.stringify({ ok: true, budget_left: r.budget?.left ?? null, over_budget_by: r.budget?.over_by || 0,
        conflicts: (r.conflicts || []).map((c) => ({ title: c.title, kind: c.kind, start: c.start })),
        ...(yes ? {} : next_event
          ? { next_event, note: "Odrzucona propozycja zniknęła, na ekranie jest już next_event – opowiedz o nim (nie wołaj show_event)." }
          : { next_event: null, note: "Brak kolejnych propozycji – zaproponuj inny dzień, porę albo budżet." }) });
    },
    async plan_day({ date } = {}) { await need(); return planSummary(await ctx.showPlan("day", date)); },
    async plan_evening({ date } = {}) { await need(); return planSummary(await ctx.showPlan("evening", date)); },
    async plan_week() {
      await need();
      const w = await api(`/api/session/${ctx.getSid()}/week`);
      ctx.show("plan");
      return JSON.stringify({ days: w.days.map((d) => ({ date: d.date, events: d.events.map((e) => ({ start: e.start, title: e.title, price: e.price })), cost: d.cost.total_known })), total: w.total_known });
    },
    async modify_plan({ command }) {
      await need();
      const r = await ctx.modifyPlan(String(command || ""));
      return JSON.stringify({ understood: r.understood, applied: r.applied, plan: JSON.parse(planSummary(r.plan)) });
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
      return JSON.stringify(details(e));
    },
    async show_view({ view }) {
      const map = { karty: "swipe", cards: "swipe", mapa: "explore", map: "explore", plan: "plan", profil: "profile", profile: "profile", wybrane: "liked", liked: "liked" };
      ctx.show(map[view] || view);
      return "ok";
    },
  };

  // podczas wywołania narzędzia pokaż, co agent robi („Szukam wydarzeń…”, „Układam plan…”)
  for (const [name, fn] of Object.entries(tools)) {
    tools[name] = async (args) => {
      setState("thinking", t("vTool_" + name) || t("v_thinking"));
      try { return await fn(args); }
      finally { if (conv && glass.dataset.state === "thinking") setState("thinking"); }
    };
  }

  // ---------- mikrofon: przytrzymaj = mów, puść = odpowiedź; dotknij = wł./wył. ----------
  function setMuted(m) {
    muted = m;
    try { conv?.setMicMuted(m); } catch {}
    renderMic();
  }
  function pressStart() {
    if (!conv || holding) return;
    holding = true; pressAt = performance.now(); wasMuted = muted;
    setMuted(false);
    try { conv.sendUserActivity(); } catch {}
    lastPing = performance.now();
    setState("listening", t("v_holding"));
  }
  function pressEnd() {
    if (!holding) return;
    holding = false;
    const held = performance.now() - pressAt;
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

  // ---------- zdarzenia ----------
  fab.addEventListener("click", () => open().catch(console.error));
  $("#voice-x").addEventListener("click", () => close().catch(console.error));
  overlay.addEventListener("click", (ev) => { if (ev.target === overlay || ev.target.classList.contains("voice-stage")) close().catch(console.error); });
  // Escape chowa panel (rozmowa trwa w tle, mikrofon wyciszony); kończy ją tylko „Zakończ”
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && !overlay.hidden && !document.querySelector("dialog[open]")) close().catch(console.error); });
  mainBtn.addEventListener("click", () => (conv || starting ? stop() : start()).catch(console.error));
  setState("idle");
  return { open, close };
}
