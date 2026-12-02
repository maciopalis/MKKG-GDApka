import { t, setLang, getLang, applyStatic, plural } from "./i18n.js";
import { initVoice } from "./voice.js";

// ---------- stan (profil zostaje lokalnie w przeglądarce) ----------
const LS = "gnd_state_v1";
const load = () => { try { return JSON.parse(localStorage.getItem(LS)) || {}; } catch { return {}; } };
const saved = load();
const state = {
  sid: saved.sid || null,
  step: 0,
  meta: null,
  cards: [],
  liked: [],
  profile: saved.profile || {
    interests: [],
    when: { date: null, from: null, to: null, slot: "now", day: "today" },
    start: { name: null, lat: null, lon: null },
    budget: null,
    discounts: [],
    price_pref: "any",
    needs: { mobility: null, no_transfers: false, step_free: false, kids: false, senior: false },
    lang: "pl",
    simple_mode: false,
    age: null,
    gender: null,
  },
};
const persist = () => { try { localStorage.setItem(LS, JSON.stringify({ sid: state.sid, profile: state.profile })); } catch {} };

const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

// ---------- czas ----------
const pad = (n) => String(n).padStart(2, "0");
const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
// Dzień planowania: today | tomorrow | d2…d6 (konkretny dzień tygodnia naprzód) | week (7 dni od dziś).
const dayOffset = (d) => (d === "tomorrow" ? 1 : /^d[2-6]$/.test(d || "") ? Number(d[1]) : 0);
function resolveWhen(w) {
  const now = new Date();
  const day = new Date(now);
  const off = dayOffset(w.day);
  day.setDate(day.getDate() + off);
  const slots = {
    now: [off > 0 ? "08:00" : `${pad(now.getHours())}:${pad(now.getMinutes())}`, "23:30"],
    afternoon: ["12:00", "18:00"],
    evening: ["18:00", "23:30"],
    all: ["08:00", "23:30"],
    custom: [w.from || "12:00", w.to || "20:00"],
  };
  const [from, to] = slots[w.slot] || slots.now;
  return { ...w, date: isoDay(day), from, to, days: w.day === "week" ? 7 : 1 };
}

function dayLabel(offset) {
  const d = new Date(`${warsawDay(new Date())}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + offset);
  const loc = { pl: "pl-PL", en: "en-GB" }[getLang()];
  return d.toLocaleDateString(loc, { weekday: "short", day: "numeric", month: "numeric", timeZone: "UTC" });
}

const PRICE_PREFS = [["any", "ppAny"], ["free", "ppFree"], ["paid", "ppPaid"]];

// ---------- ankieta ----------
function chip(label, pressed, attrs = "") {
  return `<button type="button" class="chip" aria-pressed="${pressed ? "true" : "false"}" ${attrs}>${esc(label)}</button>`;
}
const MINUTE_STEP = 5; // zmień na 1, jeśli chcecie wybór co minutę (00–59)
function timePicker(id, val, label) {
  const [hh = "", mm = ""] = (val || "").split(":");
  const hours = Array.from({ length: 24 }, (_, i) => pad(i));
  const mins = Array.from({ length: Math.ceil(60 / MINUTE_STEP) }, (_, i) => pad(i * MINUTE_STEP));
  if (mm && !mins.includes(mm)) { mins.push(mm); mins.sort(); }
  const filled = Boolean(hh && mm);
  const col = (part, head, list, cur) => {
    const btns = [0, 1, 2].map((copy) =>
      list.map((x) => `<button type="button" class="tp-opt" data-v="${x}" data-copy="${copy}" aria-selected="${cur === x ? "true" : "false"}"${copy !== 1 ? ' tabindex="-1" aria-hidden="true"' : ""}>${x}</button>`).join("")
    ).join("");
    return `<div class="tp-col" data-part="${part}">
      <div class="tp-head">${head}</div>
      <div class="tp-list" data-len="${list.length}">${btns}</div>
    </div>`;
  };
  return `<div class="field"><span>${esc(label)}</span>
    <div class="time-pick" id="${id}" data-h="${esc(hh)}" data-m="${esc(mm)}">
      <button type="button" class="tp-btn" aria-expanded="false" data-filled="${filled ? "true" : "false"}">
        <span class="tp-ico" aria-hidden="true">🕒</span>
        <span class="tp-val">${filled ? `${hh}:${mm}` : "-- : --"}</span>
        <span class="tp-caret" aria-hidden="true">▾</span>
      </button>
      <div class="tp-pop" hidden>
        <div class="tp-cols">${col("h", "HH", hours, hh)}${col("m", "MM", mins, mm)}</div>
        <div class="tp-foot">
          <button type="button" class="tp-clear" aria-label="Wyczyść">✕</button>
          <button type="button" class="tp-ok" aria-label="Zatwierdź">✓</button>
        </div>
      </div>
    </div></div>`;
}
const STEPS = [
  // 1. Kiedy
  () => {
    const w = state.profile.when;
    return `<div class="step"><h1>${t("q1")}</h1><p class="hint">${t("q1h")}</p>
      <div class="chips" data-group="day">
        ${chip(t("today"), !w.day || w.day === "today", 'data-val="today"')}${chip(t("tomorrow"), w.day === "tomorrow", 'data-val="tomorrow"')}
        ${[2, 3, 4, 5, 6].map((n) => chip(dayLabel(n), w.day === `d${n}`, `data-val="d${n}"`)).join("")}
        ${chip("📅 " + t("wholeWeek"), w.day === "week", 'data-val="week"')}
      </div>
      <h2>&nbsp;</h2>
      <div class="chips" data-group="slot">
        ${[["now", "slotNow"], ["afternoon", "slotAfternoon"], ["evening", "slotEvening"], ["all", "slotAll"]]
          .map(([v, k]) => chip(t(k), w.slot === v, `data-val="${v}"`)).join("")}
      </div>
      <div class="row" style="margin-top:14px">
        ${timePicker("t-from", w.slot === "custom" ? w.from : "", t("from"))}
        ${timePicker("t-to", w.slot === "custom" ? w.to : "", t("to"))}
      </div></div>`;
  },
  // 2. Skąd
  () => {
    const s = state.profile.start;
    const d = (state.meta?.districts || []).slice().sort((a, b) => a.name.localeCompare(b.name, "pl"));
    return `<div class="step"><h1>${t("q2")}</h1><p class="hint">${t("q2h")}</p>
      <button type="button" class="btn ghost" id="gps" style="width:100%">${t("useGps")}</button>
      <div class="row" style="margin-top:12px">
        <label class="field" style="flex:1">${t("orType")}<input id="addr" placeholder="${esc(t("addrPh"))}" value=""></label>
        <button type="button" class="btn ghost" id="addr-go" style="align-self:flex-end">${t("find")}</button>
      </div>
      <div class="status" id="start-status">${s.name ? `${t("start")}: <b>${esc(s.name)}</b>` : ""}</div>
      <div class="chips" data-group="district" style="margin-top:10px">
        ${d.map((x) => chip(x.name, s.name === x.name, `data-val="${esc(x.name)}"`)).join("")}
      </div></div>`;
  },
  // 3. Zainteresowania
  () => {
    const ints = state.meta?.interests || [];
    return `<div class="step"><h1>${t("q3")}</h1><p class="hint">${t("q3h")}</p>
      <div class="chips" data-group="interests" data-multi="1">
        ${ints.map((k) => chip(t("int_" + k), state.profile.interests.includes(k), `data-val="${k}"`)).join("")}
      </div></div>`;
  },
  // 4. Budżet + zniżki
  () => {
    const b = state.profile.budget;
    const opts = [[0, "0 zł"], [20, `${t("upTo")} 20 zł`], [50, `${t("upTo")} 50 zł`], [100, `${t("upTo")} 100 zł`], [150, `${t("upTo")} 150 zł`], [300, `${t("upTo")} 300 zł`], [null, t("noLimit")]];
    const custom = b != null && !opts.some(([v]) => v === b);
    const pp = state.profile.price_pref || "any";
    return `<div class="step"><h1>${t("q4")}</h1><p class="hint">${t("q4h")}</p>
      <h2>${t("pricePrefQ")}</h2>
      <div class="chips" data-group="pricePref">
        ${PRICE_PREFS.map(([v, k]) => chip(t(k), pp === v, `data-val="${v}"`)).join("")}
      </div>
      <h2>${t("howMuch")}</h2>
      <div class="chips" data-group="budget">
        ${opts.map(([v, l]) => chip(l, b === v, `data-val="${v}"`)).join("")}
      </div>
      <label class="field budget-custom">${t("customAmount")}
        <span class="row"><input id="budget-custom" type="number" min="0" max="10000" step="1" inputmode="numeric"
          value="${custom ? esc(b) : ""}" placeholder="${t("customAmountPh")}" aria-describedby="budget-custom-hint"> zł</span>
        <small id="budget-custom-hint" class="est">${t("customAmountHint")}</small>
      </label>
      <label class="field budget-monthly">${t("monthlyQ")}
        <span class="row"><input id="budget-monthly" type="number" min="0" max="100000" step="1" inputmode="numeric"
          value="${state.profile.monthly_budget ?? ""}" placeholder="${t("monthlyPh")}" aria-describedby="budget-monthly-hint"> zł</span>
        <small id="budget-monthly-hint" class="est">${t("monthlyHint")}</small>
      </label>
      <h2>${t("discounts")}</h2>
      <div class="chips" data-group="discounts" data-multi="1">
        ${["student", "kmg", "senior"].map((k) => chip(t(k), state.profile.discounts.includes(k), `data-val="${k}"`)).join("")}
      </div></div>`;
  },
  // 5. Potrzeby
  () => {
    const n = state.profile.needs;
    return `<div class="step"><h1>${t("q5")}</h1><p class="hint">${t("q5h")}</p>
      <div class="chips" data-group="needs" data-multi="1">
        ${chip(t("cane"), n.mobility === "cane", 'data-val="cane"')}
        ${chip(t("wheelchair"), n.mobility === "wheelchair", 'data-val="wheelchair"')}
        ${chip(t("stepFree"), n.step_free, 'data-val="step_free"')}
        ${chip(t("noTransfers"), n.no_transfers, 'data-val="no_transfers"')}
        ${chip(t("kids"), n.kids, 'data-val="kids"')}
        ${chip(t("seniorNeed"), n.senior, 'data-val="senior"')}
      </div>
      <h2>${t("aboutYou")}</h2>
      <div class="row">
        <label class="field">${t("age")}<input id="age" type="number" min="5" max="110" inputmode="numeric" style="width:110px" value="${esc(state.profile.age ?? "")}"></label>
        <label class="field">${t("gender")}<select id="gender">
          ${[["", "genderNo"], ["f", "genderF"], ["m", "genderM"], ["o", "genderO"]].map(([v, k]) => `<option value="${v}" ${state.profile.gender === v || (!state.profile.gender && !v) ? "selected" : ""}>${t(k)}</option>`).join("")}
        </select></label>
      </div></div>`;
  },
];

function renderSurvey() {
  const editing = !!state.editing;
  $("#survey-title").textContent = editing ? t("profileEdit") : t("profileStep").replace("{n}", state.step + 1);
  $("#survey-step").innerHTML = STEPS[state.step]();
  $("#progress-bar").style.width = `${((state.step + 1) / STEPS.length) * 100}%`;
  $("#btn-back").style.visibility = state.step === 0 || editing ? "hidden" : "visible";
  $("#btn-next").textContent = editing ? t("save") : state.step === STEPS.length - 1 ? t("show") : t("next");
  $("#btn-skip").hidden = editing || !!state.sid;
  bindStep();
}

// Walidacja kroku ankiety: godzina „do” po „od” (B), wiek w rozsądnym zakresie (C).
const AGE_MIN = 5, AGE_MAX = 110;
function stepError() {
  const p = state.profile;
  if ($("#t-from") && p.when.slot === "custom" && p.when.from && p.when.to && p.when.to <= p.when.from) {
    return { at: "#t-to", msg: t("errTimeOrder") };
  }
  const a = $("#age");
  if (a && a.value !== "") {
    const v = Number(a.value);
    if (!Number.isInteger(v) || v < AGE_MIN || v > AGE_MAX) return { at: "#age", msg: t("errAge").replace("{min}", AGE_MIN).replace("{max}", AGE_MAX) };
  }
  return null;
}
function showStepError(err) {
  document.querySelectorAll(".step-err").forEach((x) => x.remove());
  const host = $(err.at)?.closest(".row, .field, label") || $("#survey-step");
  const p = document.createElement("p");
  p.className = "step-err"; p.setAttribute("role", "alert"); p.textContent = `⚠️ ${err.msg}`;
  host.after(p);
  $(err.at)?.focus?.();
}

// Edycja jednej sekcji profilu (z zakładki Profil): jeden krok ankiety + „Zapisz”.
function editProfile(step, back = "profile") {
  show("survey");
  state.editBack = back;
  state.editing = true;
  state.step = step;
  renderSurvey();
}

function bindStep() {
  const p = state.profile;
  document.querySelectorAll("#survey-step .chips").forEach((group) => {
    group.addEventListener("click", (ev) => {
      const b = ev.target.closest(".chip");
      if (!b) return;
      const g = group.dataset.group, v = b.dataset.val;
      if (g === "day") p.when.day = v;
      if (g === "slot") {
        p.when.slot = v;
        document.querySelectorAll("#t-from, #t-to").forEach((box) => box._reset?.());
      }
      if (g === "district") {
        const d = state.meta.districts.find((x) => x.name === v);
        p.start = { name: d.name, lat: d.lat, lon: d.lon };
        $("#start-status").innerHTML = `${t("start")}: <b>${esc(d.name)}</b>`;
      }
      if (g === "interests") p.interests = toggle(p.interests, v);
      if (g === "budget") {
        p.budget = v === "null" ? null : Number(v);
        const ci = $("#budget-custom");
        if (ci) ci.value = "";
      }
      if (g === "discounts") p.discounts = toggle(p.discounts, v);
      if (g === "pricePref") p.price_pref = v;
      if (g === "needs") {
        if (v === "cane" || v === "wheelchair") p.needs.mobility = p.needs.mobility === v ? null : v;
        else p.needs[v] = !p.needs[v];
      }
      if (group.dataset.multi) {
        if (g === "needs") group.querySelectorAll(".chip").forEach((c) => {
          const k = c.dataset.val;
          c.setAttribute("aria-pressed", String(k === "cane" || k === "wheelchair" ? p.needs.mobility === k : !!p.needs[k]));
        });
        else b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") === "true" ? "false" : "true");
      } else {
        group.querySelectorAll(".chip").forEach((c) => c.setAttribute("aria-pressed", String(c === b)));
      }
      persist();
    });
  });
  const bc = $("#budget-custom");
  if (bc) bc.addEventListener("input", () => {
    if (bc.value === "") return;
    // Własna kwota (#6): liczba całkowita 0–10000 zł; zaznaczenie gotowych kwot znika.
    const v = Math.min(10000, Math.max(0, Math.round(Number(bc.value))));
    if (Number.isNaN(v)) return;
    p.budget = v;
    document.querySelectorAll('[data-group="budget"] .chip').forEach((c) => c.setAttribute("aria-pressed", "false"));
    persist();
  });
  bc?.addEventListener("change", () => { if (bc.value !== "" && String(p.budget) !== bc.value) bc.value = p.budget; });
  // #13: budżet miesięczny – opcjonalny; puste pole = brak
  $("#budget-monthly")?.addEventListener("input", (ev) => {
    const v = Math.round(Number(ev.target.value));
    p.monthly_budget = ev.target.value === "" || Number.isNaN(v) ? null : Math.min(100000, Math.max(0, v));
    persist();
  });
  const tf = $("#t-from"), tt = $("#t-to");
  const closePickers = (except = null) => {
    document.querySelectorAll(".time-pick.open").forEach((b) => {
      if (b === except) return;
      b.classList.remove("open");
      b.querySelector(".tp-pop").hidden = true;
      b.querySelector(".tp-btn").setAttribute("aria-expanded", "false");
    });
  };
  if (!window._tpGlobalBound) {
    window._tpGlobalBound = true;
    document.addEventListener("click", (ev) => { if (!ev.target.closest(".time-pick")) closePickers(); });
    document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") closePickers(); });
  }
  const readTime = (box) => (box?.dataset.h && box?.dataset.m ? `${box.dataset.h}:${box.dataset.m}` : "");
  const syncWhen = () => {
    p.when.slot = "custom";
    p.when.from = readTime(tf) || "12:00";
    p.when.to = readTime(tt) || "20:00";
    document.querySelectorAll('[data-group="slot"] .chip').forEach((c) => c.setAttribute("aria-pressed", "false"));
    persist();
    document.querySelectorAll(".step-err").forEach((x) => x.remove());
    const err = stepError(); if (err) showStepError(err);
  };
  [tf, tt].forEach((box) => {
    if (!box) return;
    const btn = box.querySelector(".tp-btn"), pop = box.querySelector(".tp-pop"), valEl = box.querySelector(".tp-val");
    const wrapList = (list) => {
      const step = list._step;
      if (!step || list.scrollHeight - list.clientHeight <= step * 1.5) return;
      if (list.scrollTop < step * 0.5) {
        list.scrollTop += step * Math.ceil((step * 0.5 - list.scrollTop) / step);
      } else if (list.scrollTop > step * 1.5) {
        list.scrollTop -= step * Math.ceil((list.scrollTop - step * 1.5) / step);
      }
    };
    box.querySelectorAll(".tp-list").forEach((list) => {
      list.addEventListener("scroll", () => wrapList(list), { passive: true });
    });
    const paint = () => {
      const h = box.dataset.h, m = box.dataset.m, ok = Boolean(h && m);
      valEl.textContent = ok ? `${h}:${m}` : "-- : --";
      btn.dataset.filled = String(ok);
      box.querySelectorAll('.tp-col[data-part="h"] .tp-opt').forEach((o) => o.setAttribute("aria-selected", String(o.dataset.v === h)));
      box.querySelectorAll('.tp-col[data-part="m"] .tp-opt').forEach((o) => o.setAttribute("aria-selected", String(o.dataset.v === m)));
    };
    box._reset = () => { box.dataset.h = ""; box.dataset.m = ""; paint(); closePickers(); };
    btn.addEventListener("click", () => {
      const opening = !box.classList.contains("open");
      closePickers(opening ? box : null);
      box.classList.toggle("open", opening);
      pop.hidden = !opening;
      btn.setAttribute("aria-expanded", String(opening));
      if (opening) {
        box.querySelectorAll(".tp-list").forEach((list) => {
          const len = Number(list.dataset.len);
          if (len && list.children[len]) {
            list._step = list.children[len].offsetTop - list.children[0].offsetTop;
          }
          const sel = list.querySelector('[data-copy="1"][aria-selected="true"]') || list.children[len];
          if (sel) {
            list.scrollTop = sel.offsetTop - list.clientHeight / 2 + sel.clientHeight / 2;
            wrapList(list);
          }
        });
      }
    });
    pop.addEventListener("click", (ev) => {
      const opt = ev.target.closest(".tp-opt");
      if (opt) {
        const part = opt.closest(".tp-col").dataset.part;
        box.dataset[part] = opt.dataset.v;
        if (part === "h" && !box.dataset.m) box.dataset.m = "00";
        if (part === "m" && !box.dataset.h) box.dataset.h = box === tf ? "12" : "20";
        paint();
        syncWhen();
        return;
      }
      if (ev.target.closest(".tp-clear")) { box._reset(); syncWhen(); }
      if (ev.target.closest(".tp-ok")) closePickers();
    });
  });
  const gps = $("#gps");
  if (gps) gps.addEventListener("click", () => {
    if (!navigator.geolocation) return;
    $("#start-status").textContent = "…";
    navigator.geolocation.getCurrentPosition(
      (pos) => { p.start = { name: "📍", lat: pos.coords.latitude, lon: pos.coords.longitude }; $("#start-status").innerHTML = `${t("start")}: <b>📍 GPS</b>`; persist(); },
      () => { $("#start-status").textContent = t("notFound"); },
      { timeout: 8000 },
    );
  });
  const go = $("#addr-go");
  if (go) {
    const run = async () => {
      const q = $("#addr").value.trim();
      if (!q) return;
      $("#start-status").textContent = "…";
      try {
        const r = await api(`/api/geocode?q=${encodeURIComponent(q + ", Gdańsk")}`);
        p.start = { name: q, lat: r.lat, lon: r.lon };
        $("#start-status").innerHTML = `${t("found")}: <b>${esc(q)}</b>${r.district ? " – " + esc(r.district) : ""}`;
        persist();
      } catch { $("#start-status").textContent = t("notFound"); }
    };
    go.addEventListener("click", run);
    $("#addr").addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });
  }
  const age = $("#age"), gender = $("#gender");
  if (age) age.addEventListener("change", () => {
    const v = age.value === "" ? null : Number(age.value);
    p.age = v != null && Number.isInteger(v) && v >= AGE_MIN && v <= AGE_MAX ? v : null;
    persist();
    document.querySelectorAll(".step-err").forEach((x) => x.remove());
    const err = stepError(); if (err) showStepError(err);
  });
  if (gender) gender.addEventListener("change", () => { p.gender = gender.value || null; persist(); });
}

const toggle = (arr, v) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);

async function saveSession() {
  const p = state.profile;
  state.planDate = null; // horyzont mógł się zmienić
  p.lang = getLang();
  const { age, gender, ...sessionProfile } = p;
  const body = { ...sessionProfile, when: resolveWhen(p.when) };
  if (!p.start.lat) {
    const c = state.meta.districts.find((d) => d.name === "Śródmieście") || state.meta.districts[0];
    if (c) { p.start = { name: c.name, lat: c.lat, lon: c.lon }; body.start = p.start; }
  }
  if (state.sid) {
    try { await api(`/api/session/${state.sid}/profile`, { method: "PUT", body }); }
    catch (error) {
      if (!String(error).startsWith("Error: 404")) throw error;
      state.sid = null;
    }
  }
  if (!state.sid) {
    state.sid = (await api("/api/session", { method: "POST", body })).session_id;
    setLikedCount(0);
  }
  persist();
}

async function finishSurvey() {
  await saveSession();
  show("swipe");
}

// ---------- karta ----------
function fmtWhen(e) {
  const loc = { pl: "pl-PL", en: "en-GB" }[getLang()];
  if (e.start) {
    const d = new Date(e.start);
    let s = d.toLocaleString(loc, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    if (e.end) s += "–" + new Date(e.end).toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit" });
    return esc(s);
  }
  const df = e.date_from ? new Date(e.date_from).toLocaleDateString(loc, { day: "numeric", month: "short" }) : null;
  const dt = e.date_to && e.date_to !== e.date_from ? new Date(e.date_to).toLocaleDateString(loc, { day: "numeric", month: "short" }) : null;
  let s = df ? (dt ? `${df} – ${dt}` : df) : `<span class="nodata">${t("noData")}</span>`;
  s += e.time_text ? `, ${esc(e.time_text)}` : "";
  if (dt) s += `<br><span class="est">${t("checkDays")}</span>`;
  return s;
}

function fmtPrice(e) {
  if (e.is_free) return `<b>${t("free")}</b>`;
  const parts = [];
  if (e.price_normal != null) parts.push(`${e.price_normal} zł ${t("normal")}`);
  else if (e.price_min != null) {
    parts.push(e.price_max != null && e.price_max !== e.price_min
      ? `${e.price_min}–${e.price_max} zł` : `${e.price_min} zł`);
  }
  if (e.price_reduced != null) parts.push(`${e.price_reduced} zł ${t("reduced")}`);
  let s = parts.length ? `<b>${esc(parts.join(", "))}</b>` : `<span class="nodata">${t("noData")}</span>`;
  const mine = state.profile.discounts || [];
  if (mine.length) {
    const hit = (e.discounts || []).filter((d) => mine.includes(d.type));
    s += hit.length
      ? hit.map((d) => `<br><span class="est">${esc(t(d.type))}${d.price == null ? "" : ` · ${esc(d.price)} zł`} · „${esc(d.source_text)}”</span>`).join("")
      : `<br><span class="est">${t("discountNoData")}</span>`;
  }
  return s;
}

function fmtTravel(e) {
  if (!e.travel) return `<span class="nodata">${t("noData")}</span>`;
  const m = e.travel.mode === "pieszo" ? t("walk") : t("transit");
  return `~${e.travel.minutes} ${t("minutes")} ${m} · ${e.travel.km} km <span class="est">(${t("estimated")})</span>`;
}

function fmtAccess(e) {
  const a = e.accessibility || {};
  const keys = ["step_free", "elevator", "toilet", "induction_loop"];
  const known = [];
  const unknown = [];
  for (const k of keys) {
    if (a[k] === true) known.push(`<span class="acc-pill ok">✓ ${esc(t(`acc_${k}_yes`))}</span>`);
    else if (a[k] === false) known.push(`<span class="acc-pill bad">✗ ${esc(t(`acc_${k}_no`))}</span>`);
    else unknown.push(t(`acc_${k}_name`));
  }
  const pills = known.length ? `<div class="acc-list">${known.join("")}</div>` : "";
  const unkLine = unknown.length
    ? `<div class="nodata">${esc(t("noData"))}: ${esc(unknown.join(", "))}</div>`
    : "";
  const notes = (a.notes || []).length
    ? `<div class="est">${a.notes.map((n) => esc(n)).join(" · ")}</div>`
    : "";
  let src = "";
  if (a.source_url) {
    let host = "OpenStreetMap";
    try { host = new URL(a.source_url).hostname.replace(/^www\./, ""); } catch {}
    src = `<div class="est">${esc(t("accSource"))}: <a href="${esc(a.source_url)}" target="_blank" rel="noopener">${esc(host)}</a></div>`;
  }
  return `${pills}${unkLine}${notes}${src}`;
}

function fmtIndoorWeather(e) {
  const parts = [];
  if (e.indoor === true) {
    const src = e.indoor_source_url ? ` <a href="${esc(e.indoor_source_url)}" target="_blank" rel="noopener" class="est">(OSM)</a>` : "";
    parts.push(`<b class="ok">🏠 ${esc(t("indoorYes"))}</b>${src}`);
  } else if (e.indoor === false) {
    parts.push(`<b class="bad">🌳 ${esc(t("indoorNo"))}</b>`);
  } else {
    parts.push(`<span class="nodata">${esc(t("indoorLabel"))}: ${esc(t("noData"))}</span>`);
  }
  if (e.weather) {
    const w = e.weather;
    const temp = w.temp_c != null ? ` ${w.temp_c}°C` : "";
    const rain = w.precip_mm > 0 ? `, ${w.precip_mm} mm` : (w.precip_prob != null ? `, ${w.precip_prob}%` : "");
    parts.push(`<span class="w-chip ${w.is_rain ? "rain" : ""}">${w.icon}${temp} · ${esc(t(w.condition))}${rain}</span>`);
  }
  return parts.join(" · ");
}

function facts(e, { showVisit = false, inPlan = false } = {}) {
  const where = [e.venue_name, e.address].filter(Boolean).map(esc).join("<br>") || `<span class="nodata">${t("noData")}</span>`;
  const district = e.district ? ` <span class="est">(${esc(e.district)})</span>` : "";
  const also = (e.other_sources || []).length ? ` · ${t("alsoAt")}: ${e.other_sources.map((u) => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(new URL(u).hostname)}</a>`).join(", ")}` : "";
  return `<ul class="facts">
    <li><span class="k" title="${t("when")}">🕒</span><span>${showVisit && flexibleVisit(e) ? esc(visitWhen(e)) : fmtWhen(e)}${(e.other_times || []).length ? ` <span class="est">· ${t("alsoTimes")} ${e.other_times.map(esc).join(", ")}</span>` : ""}</span></li>
    <li><span class="k" title="${t("where")}">📍</span><span>${where}${district}</span></li>
    <li><span class="k" title="${t("price")}">🎟</span><span>${fmtPrice(e)}</span></li>
    ${inPlan ? "" : `<li><span class="k" title="${t("distance")}">🚋</span><span>${fmtTravel(e)}</span></li>`}
    <li><span class="k" title="${t("weather")}">🌦</span><span>${fmtIndoorWeather(e)}</span></li>
    <li><span class="k" title="${t("access")}">♿</span><span>${fmtAccess(e)}</span></li>
    <li><span class="k" title="${t("source")}">🔗</span><span class="src"><a href="${esc(e.source_url)}" target="_blank" rel="noopener">${t("openSource")}: ${esc(e.source)}</a>${also}</span></li>
  </ul>`;
}

function whyChips(e) {
  return (e.reasons || []).map((r) => {
    if (r.startsWith("interest:")) return `<span>${esc(t("int_" + r.slice(9)))}</span>`;
    return `<span>${esc(t("why_" + r))}</span>`;
  }).join("");
}

// Karta w talii: duże zdjęcie + tylko podstawy (co, kiedy, ile, jak daleko). Reszta w panelu z dołu po dotknięciu.
function shortWhen(e) {
  const loc = { pl: "pl-PL", en: "en-GB" }[getLang()];
  if (e.start) {
    const d = new Date(e.start);
    return `${d.toLocaleDateString(loc, { weekday: "short", day: "numeric", month: "numeric" })} · ${d.toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit" })}`;
  }
  if (flexibleVisit(e)) return visitWhen(e);
  if (e.date_from) return shortVisitDay(e.date_from);
  return t("noData");
}

function shortPrice(e) {
  const p = e.my_price || {};
  if (p.basis === "free") return t("free");
  if (p.amount == null) return t("priceNoData");
  return p.basis === "from" ? `${t("fromPrice")} ${zl(p.amount)}` : zl(p.amount);
}

function eventImageUrl(url) {
  // Podstrona Trójmiasto.pl linkuje w galerii do tego samego zdjęcia bez kadru miniatury.
  const thumb = /^https:\/\/s-trojmiasto\.pl\/zdj\/c\/n\/(\d+\/\d+)\/185x185\/(\d+)(?:__c_\d+_\d+_\d+_\d+)?__kr\.webp(?:[?#].*)?$/.exec(url);
  return thumb ? `https://s-trojmiasto.pl/zdj/c/n/${thumb[1]}/2000x0/${thumb[2]}.webp` : url;
}

function loadEventImage(img, url) {
  if (!img) return;
  img.addEventListener("error", () => {
    if (img.getAttribute("src") === url) img.remove();
    else img.src = url;
  });
  img.src = eventImageUrl(url);
}

function cardHtml(e) {
  const f = fxFor(e);
  const meta = [
    `🕒 ${esc(shortWhen(e))}`,
    `🎟 ${esc(shortPrice(e))}`,
    e.travel ? `🚋 ~${e.travel.minutes} ${t("minutes")}` : null,
    e.weather ? `${e.weather.icon}${e.weather.temp_c != null ? ` ${Math.round(e.weather.temp_c)}°C` : ""}` : null,
    e.indoor === true ? `🏠 ${esc(t("indoorYes"))}` : e.indoor === false ? `🌳 ${esc(t("indoorNo"))}` : null,
  ].filter(Boolean);
  return `<div class="photo ph-${kindOf(e) || "other"}"><span class="ph-emoji" aria-hidden="true">${f.hero}</span>
      ${e.image_url ? `<img alt="" loading="eager" decoding="async" draggable="false">` : ""}</div>
    <div class="shade" aria-hidden="true"></div>
    ${e.category ? `<span class="badge">${esc(e.category)}</span>` : ""}
    <div class="info">
      <h3>${esc(e.title)}</h3>
      <p class="meta">${meta.map((m) => `<span>${m}</span>`).join("")}</p>
      <div class="why">${whyChips(e)}</div>
    </div>
    <button type="button" class="more-btn" aria-label="${t("details")}: ${esc(e.title)}"><span aria-hidden="true">⌃</span> ${t("details")}</button>
    <div class="stamp yes">${t("yes")} ${f.hero}</div><div class="stamp no">${t("no")}</div>`;
}

// ---------- panel ze szczegółami (wysuwa się z dołu, jak w Tinderze) ----------
function openSheet(e, { canSwipe = true } = {}) {
  const dlg = $("#sheet");
  dlg.innerHTML = `<div class="sheet-panel" role="document">
      <div class="sheet-grab" aria-hidden="true"><span></span></div>
      <button type="button" class="sheet-x" aria-label="${t("close")}">✕</button>
      <div class="sheet-scroll">
        ${e.image_url ? `<img class="sheet-img" alt="" decoding="async">` : ""}
        <div class="sheet-body">
          ${e.category ? `<span class="badge static">${esc(e.category)}</span>` : ""}
          <h2 id="sheet-title">${esc(e.title)}</h2>
          <div class="why">${whyChips(e)}</div>
          ${flexibleVisit(e) ? `<p class="hint">${esc(visitWhen(e))}</p>` : ""}
          ${facts(e)}
          ${e.description ? `<p class="desc full">${esc(e.description)}</p>` : ""}
        </div>
      </div>
      ${canSwipe ? `<div class="sheet-actions">
        <button type="button" class="btn big no" data-decide="0"><span aria-hidden="true">✕</span> ${t("no")}</button>
        <button type="button" class="btn big yes" data-decide="1"><span aria-hidden="true">♥</span> ${t("yes")}</button>
      </div>` : canEditVisit(e) ? `<div class="sheet-actions">
        <button type="button" class="btn primary" data-edit-saved-visit>${t("visitChange")}</button>
      </div>` : ""}
    </div>`;
  loadEventImage(dlg.querySelector(".sheet-img"), e.image_url);
  const close = (after) => {
    dlg.classList.add("closing");
    setTimeout(() => { dlg.classList.remove("closing"); if (dlg.open) dlg.close(); if (after) after(); }, 230);
  };
  dlg.querySelector(".sheet-x").addEventListener("click", () => close());
  dlg.querySelector("[data-edit-saved-visit]")?.addEventListener("click", () => close(() => openVisitDate(e)));
  dlg.querySelectorAll("[data-decide]").forEach((b) => b.addEventListener("click", () => close(() => decide(b.dataset.decide === "1"))));
  dlg.onclick = (ev) => { if (ev.target === dlg) close(); }; // dotknięcie tła
  dlg.oncancel = (ev) => { ev.preventDefault(); close(); }; // Esc – z animacją
  // przeciągnij w dół, żeby zamknąć
  const grab = dlg.querySelector(".sheet-grab"), panel = dlg.querySelector(".sheet-panel");
  let y0 = null, dy = 0;
  grab.addEventListener("pointerdown", (ev) => { y0 = ev.clientY; dy = 0; panel.style.transition = "none"; grab.setPointerCapture(ev.pointerId); });
  grab.addEventListener("pointermove", (ev) => { if (y0 == null) return; dy = Math.max(0, ev.clientY - y0); panel.style.transform = `translateY(${dy}px)`; });
  const up = () => { if (y0 == null) return; y0 = null; panel.style.transition = ""; panel.style.transform = ""; if (dy > 90) close(); };
  grab.addEventListener("pointerup", up);
  grab.addEventListener("pointercancel", up);
  dlg.showModal();
  dlg.querySelector(".sheet-x").focus();
}

// ---------- swipe ----------
async function loadCards() {
  const r = await api(`/api/session/${state.sid}/cards?n=10`);
  state.cards = r.cards;
  renderDeck();
}

function renderPriceSeg() {
  const pp = state.profile.price_pref || "any";
  $("#price-seg").innerHTML = PRICE_PREFS.map(([v, k]) =>
    `<button type="button" class="seg-btn${pp === v ? " active" : ""}" aria-pressed="${pp === v}" data-pp="${v}">${t(k)}</button>`).join("");
}

function renderDeck(animate = false) {
  renderPriceSeg();
  const deck = $("#deck");
  const w = resolveWhen(state.profile.when);
  $("#context-line").textContent = `${w.days > 1 ? "📅 " + t("wholeWeek") : w.date}, ${w.from}–${w.to} · ${t("start")}: ${state.profile.start.name || "—"}`;
  if (!state.cards.length) {
    deck.innerHTML = `<div class="empty">${t("emptyDeck")}</div>`;
    $("#btn-yes").disabled = $("#btn-no").disabled = true;
    return;
  }
  $("#btn-yes").disabled = $("#btn-no").disabled = false;
  const e = state.cards[0];
  deck.innerHTML = `<article class="card${animate ? " enter" : ""}" tabindex="0" aria-label="${esc(e.title)}">${cardHtml(e)}</article>`;
  loadEventImage(deck.querySelector(".photo img"), e.image_url);
  deck.querySelector(".more-btn").addEventListener("click", (ev) => { ev.stopPropagation(); openSheet(e); });
  enableDrag(deck.firstElementChild);
}

// ---------- komunikaty u góry ekranu (budżet, kolizje) ----------
const zl = (v) => `${Number(v).toLocaleString({ pl: "pl-PL", en: "en-GB" }[getLang()], { maximumFractionDigits: 2 })} zł`;

function toast(html, kind = "info", ms = 5000, action = null, key = null) {
  const box = $("#toasts");
  if (key) box.querySelectorAll(`[data-key="${key}"]`).forEach((x) => x.remove()); // ten sam rodzaj: nowy zastępuje stary
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  if (key) el.dataset.key = key;
  el.setAttribute("role", kind === "info" ? "status" : "alert");
  const actions = Array.isArray(action) ? action : action ? [action] : [];
  el.innerHTML = `<div class="toast-body">${html}</div>
    ${actions.map((a) => `<button type="button" class="toast-act${a.neutral ? " neutral" : ""}">${esc(a.label)}</button>`).join("")}
    <button type="button" class="toast-x" aria-label="${t("close")}">✕</button>`;
  const close = () => { el.classList.add("out"); setTimeout(() => el.remove(), 250); };
  el.querySelector(".toast-x").addEventListener("click", close);
  el.querySelectorAll(".toast-act").forEach((button, i) => button.addEventListener("click", () => {
    if (el.classList.contains("out")) return;
    close();
    actions[i].run?.();
  }));
  box.prepend(el);
  while (box.children.length > 2) box.lastElementChild.remove();
  setTimeout(close, ms);
}

// kolizja z już wybranym (ten sam czas albo nie zdążysz dojechać) – od razu, bez blokującego okna
function showConflictToast(e, r) {
  const conflicts = r.conflicts || [];
  if (!conflicts.length) return;
  const [first] = conflicts;
  const more = conflicts.length > 1 ? ` <span class="est">(+${conflicts.length - 1})</span>` : "";
  const sid = state.sid;
  const remove = (events) => async () => {
    const removed = [];
    let last;
    try {
      for (const event of events) {
        if (state.sid !== sid) return;
        last = await api(`/api/session/${sid}/unlike`, { method: "POST", body: { event_id: event.id } });
        removed.push(event);
      }
    } catch (error) { onError(error); }
    if (!last || state.sid !== sid) return;
    likedChanged(last.liked_count);
    for (const event of removed) {
      explore.liked.delete(event.id);
      refreshPin(event.id);
    }
    if (!$("#view-explore").hidden && removed.some((event) => event.id === explore.sel)) openDetail(explore.sel);
    if (!$("#view-plan").hidden) renderPlan().catch(onError);
    const names = removed.map((event) => `„${esc(short(event.title))}”`).join(", ");
    toast(`✓ ${t("removedPick")}: ${names}`, "ok", 3000, null, "conflict");
  };
  toast(`⏰ <b>${t("conflictNow")}</b>${more}<br>${conflictReason(first)}<br><small class="est">${t("conflictPlanPicks")}</small>`,
    "bad stacked", 18000, [
      { label: t("conflictKeepNew"), run: remove(conflicts) },
      { label: t("conflictKeepEarlier"), run: remove([e]) },
      { label: t("conflictKeepAll"), neutral: true },
    ], "conflict");
}

async function afterLike(e, r) {
  announceVisit(e, r.visit_date);
  const p = r.price || {};
  let b = r.budget || {};
  const rest = () => (b.over_by ? `<b>${t("overBy")} ${zl(b.over_by)}</b>` : `${t("left")} <b>${zl(b.left)}</b> ${t("of")} ${zl(b.budget)}`);
  // 1) cena i budżet – tylko z danych źródła
  let msg;
  if (p.basis === "free") {
    msg = `🎉 <b>${t("free")}</b> – ${t("budgetSame")}${b.budget != null ? ` · ${rest()}` : ""}`;
  } else if (p.amount == null) {
    msg = `🎟 ${t("priceUnknownToast")}`;
  } else {
    const how = p.basis === "from" ? ` ${t("priceFrom")}` : p.basis === "discount" ? ` (${t("discountApplied")}: ${t(p.discount_type)})` : "";
    msg = `🎟 <b>−${zl(p.amount)}</b>${how} · ` + (b.budget != null ? rest() : `${t("spentTotal")} <b>${zl(b.spent)}</b>`);
  }
  const over = b.budget != null && b.over_by > 0;
  toast(msg, over ? "bad" : "ok", over ? 8000 : p.basis === "free" ? 2500 : 4000, over ? { label: t("whatNow"), run: () => openBudget() } : null, "price");

  // 2) Kolizja: powiadomienie z wyborem bez blokującego okna.
  showConflictToast(e, r);
  // 3) przekroczony budżet -> okno (samo tylko w chwili przekroczenia)
  const nowOver = b.budget != null && b.over_by > 0;
  if (nowOver && !state.wasOver) openBudget(b).catch(onError);
  state.wasOver = nowOver;
}

// ---------- okno „kolizja w czasie” ----------
const fmtDay = (iso) => new Date(iso).toLocaleDateString({ pl: "pl-PL", en: "en-GB" }[getLang()], { weekday: "long", day: "numeric", month: "long" });

function conflictReason(c) {
  const until = `${c.end_estimated ? "~" : ""}${hm(c.end)}`;
  if (c.kind === "overlap") return `${t("cOverlap")} „${esc(c.title)}” (${hm(c.start)}–${until})`;
  const base = `${t("travel")} ~${c.travel_min} ${t("minutes")} + ${c.buffer_min} ${t("minutes")} ${t("spare")}, ${t("youHave")} ${Math.max(0, c.gap_min)} ${t("minutes")}`;
  return c.order === "before"
    ? `${t("cNoTimeFrom")} „${esc(c.title)}” (${t("endsAt")} ${until}): ${base}`
    : `${t("cNoTimeTo")} „${esc(c.title)}” (${t("startsAt")} ${hm(c.start)}): ${base}`;
}

// Mini oś czasu: nowe wydarzenie, kolidujące i dojazd między nimi.
function conflictTimeline(span, newTitle, c) {
  const ms = (iso) => new Date(iso).getTime();
  const rows = [{ title: newTitle, s: ms(span.start), e: ms(span.end), est: span.end_estimated, cls: "new" },
                { title: c.title, s: ms(c.start), e: ms(c.end), est: c.end_estimated, cls: "old" }];
  let travel = null;
  if (c.kind === "travel") {
    const [first, second] = c.order === "before" ? [rows[1], rows[0]] : [rows[0], rows[1]];
    travel = { s: first.e, e: first.e + (c.travel_min + c.buffer_min) * 60000, deadline: second.s };
  }
  const lo = Math.min(...rows.map((r) => r.s)), hi = Math.max(...rows.map((r) => r.e), travel ? travel.e : 0);
  const pct = (v) => `${(((v - lo) / (hi - lo || 1)) * 100).toFixed(1)}%`;
  const w = (a, b) => `${(((b - a) / (hi - lo || 1)) * 100).toFixed(1)}%`;
  const hhmm = (v) => new Date(v).toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" });
  return `<div class="tline" aria-hidden="true">
    ${rows.map((r) => `<div class="tl-row"><span class="tl-name">${esc(r.title)}</span>
      <div class="tl-track"><span class="tl-bar ${r.cls}${r.est ? " est" : ""}" style="left:${pct(r.s)};width:${w(r.s, r.e)}">${hhmm(r.s)}–${r.est ? "~" : ""}${hhmm(r.e)}</span></div></div>`).join("")}
    ${travel ? `<div class="tl-row"><span class="tl-name">🚋 ${t("travel")} + ${t("spare")}</span><div class="tl-track">
      <span class="tl-bar travel" style="left:${pct(travel.s)};width:${w(travel.s, travel.e)}"></span>
      <span class="tl-deadline" style="left:${pct(travel.deadline)}"></span></div></div>` : ""}
  </div>`;
}

function openConflict(e, r) {
  return new Promise((resolve) => {
    const dlg = $("#conflict-dlg");
    const span = r.span || { start: e.start, end: e.start, end_estimated: true };
    let changed = false;
    const list = r.conflicts;
    dlg.innerHTML = `<form method="dialog" class="dlg">
      <h2 id="conflict-dlg-title">⏰ ${t("conflictTitle")}</h2>
      <p>${t("conflictLead")} <b>„${esc(e.title)}”</b><br><small class="est">${esc(fmtDay(span.start))}, ${hm(span.start)}–${span.end_estimated ? "~" : ""}${hm(span.end)}</small></p>
      ${list.map((c, i) => `<section class="conf" data-i="${i}">
        <p class="conf-why">⚠️ ${conflictReason(c)}${c.kind === "travel" && c.travel_estimated ? ` <span class="est">(${t("estimated")})</span>` : ""}</p>
        ${conflictTimeline(span, e.title, c)}
        <div class="conf-act">
          <button type="button" class="btn ghost small" data-drop="${esc(c.id)}">${t("keepNew")}: „${esc(short(e.title))}”</button>
          <button type="button" class="btn ghost small" data-drop="${esc(e.id)}">${t("keepOld")}: „${esc(short(c.title))}”</button>
        </div></section>`).join("")}
      <p class="est">${t("conflictNote")}</p>
      <div class="dlg-foot"><button class="btn primary" value="keep">${t("keepBoth")}</button></div>
    </form>`;
    dlg.querySelectorAll("[data-drop]").forEach((btn) => btn.addEventListener("click", async () => {
      dlg.querySelectorAll("[data-drop]").forEach((x) => { x.disabled = true; });
      const res = await api(`/api/session/${state.sid}/unlike`, { method: "POST", body: { event_id: btn.dataset.drop } }).catch(onError);
      if (res) {
        likedChanged(res.liked_count);
        changed = true;
        const dropped = btn.dataset.drop === e.id ? e.title : list.find((c) => c.id === btn.dataset.drop).title;
        toast(`✓ ${t("removedPick")}: „${esc(short(dropped))}”`, "ok", 3000, null, "conflict");
      }
      // nowe usunięte albo wszystkie kolizje rozwiązane -> zamknij
      if (btn.dataset.drop === e.id || list.length === 1) dlg.close();
      else {
        btn.closest(".conf").remove();
        dlg.querySelectorAll("[data-drop]").forEach((x) => { x.disabled = false; });
        if (!dlg.querySelector(".conf")) dlg.close();
      }
    }));
    dlg.onclose = () => { refreshAfterBudget(); resolve(changed); };
    dlg.showModal();
  });
}

const short = (s) => (s.length > 34 ? s.slice(0, 32) + "…" : s);

// ---------- „Twój kalendarz”: wybrane wydarzenia dzień po dniu + eksport .ics / Google ----------
const gcalStamp = (iso) => {
  // czas lokalny Gdańska (Europe/Warsaw) w formacie Google: YYYYMMDDTHHMMSS + ctz
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Warsaw", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return `${p.year}${p.month}${p.day}T${p.hour}${p.minute}${p.second}`;
};
const ymd = (d) => d.slice(0, 10).replaceAll("-", "");
function gcalLink(e) {
  let dates;
  if (e.start) dates = `${gcalStamp(e.start)}/${gcalStamp(e.end || e.start)}`; // bez końca w źródle: nie zgadujemy długości
  else {
    const to = new Date(`${(e.date_to || e.date_from).slice(0, 10)}T12:00:00`); to.setDate(to.getDate() + 1);
    dates = `${ymd(e.date_from)}/${isoDay(to).replaceAll("-", "")}`;
  }
  const q = new URLSearchParams({ action: "TEMPLATE", text: e.title, dates, ctz: "Europe/Warsaw",
    location: [e.venue_name, e.address].filter(Boolean).join(", "), details: `${t("source")}: ${e.source_url || ""}` });
  return `https://calendar.google.com/calendar/render?${q}`;
}

async function openCalendar() {
  const dlg = $("#cal-dlg");
  const evs = state.sid ? (await api(`/api/session/${state.sid}/liked`)).events.filter((e) => e.start || e.date_from) : [];
  const loc = { pl: "pl-PL", en: "en-GB" }[getLang()];
  const dayKey = (e) => (e.start ? isoDay(new Date(e.start)) : e.date_from.slice(0, 10));
  const days = new Map();
  evs.forEach((e) => { const k = dayKey(e); if (!days.has(k)) days.set(k, []); days.get(k).push(e); });
  const dayHead = (k) => {
    const d = new Date(`${k}T12:00:00`);
    return `<div class="cal-day"><b>${d.getDate()}</b><span>${esc(d.toLocaleDateString(loc, { weekday: "short" }))}<br>${esc(d.toLocaleDateString(loc, { month: "short" }))}</span></div>`;
  };
  const time = (e) => e.start
    ? new Date(e.start).toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit" }) + (e.end ? `–${new Date(e.end).toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit" })}` : "")
    : (e.date_to && e.date_to !== e.date_from ? `${t("calAllDay")} · ${t("calUntil")} ${new Date(e.date_to).toLocaleDateString(loc, { day: "numeric", month: "short" })}` : t("calAllDay"));
  dlg.innerHTML = `<form method="dialog" class="dlg cal">
    <h2 id="cal-dlg-title">📅 ${t("calTitle")}</h2>
    ${evs.length ? `<p class="est">${t("calLead")}</p>
      <ol class="cal-list">${[...days].map(([k, list]) => `<li>${dayHead(k)}<ul>${list.map((e) => `<li class="cal-ev">
        <span><b>${esc(e.title)}</b><small>🕒 ${esc(time(e))}${e.venue_name ? ` · 📍 ${esc(e.venue_name)}` : ""}</small></span>
        <a class="btn ghost small" href="${esc(gcalLink(e))}" target="_blank" rel="noopener" aria-label="${t("calGoogle")}: ${esc(e.title)}">＋ ${t("calGoogle")}</a></li>`).join("")}</ul></li>`).join("")}</ol>
      <a class="btn primary cal-ics" href="/api/session/${esc(state.sid)}/calendar.ics" download="GDApka.ics">📥 ${t("calIcs")}</a>
      <p class="est cal-hint">${t("calIcsHint")}</p>`
    : `<p>${t("calEmpty")}</p>`}
    <div class="dlg-foot">${evs.length ? "" : `<button type="button" class="btn primary" id="cal-browse">${t("calBrowse")}</button>`}<button class="btn ghost" value="close">${t("calClose")}</button></div>
  </form>`;
  dlg.querySelector("#cal-browse")?.addEventListener("click", () => { dlg.close(); $("#w-swipe").click(); });
  // klik obok okna (w przyciemnione tło) też zamyka – sam <dialog> nie ma paddingu, więc trafia tu tylko tło
  dlg.onclick = (ev) => { if (ev.target === dlg) dlg.close(); };
  if (!dlg.open) dlg.showModal();
}

// ---------- okno „przekroczony budżet” ----------
async function openBudget(given = null) {
  const b = given || await api(`/api/session/${state.sid}/budget`);
  const dlg = $("#budget-dlg");
  if (b.budget == null || !b.over_by) {
    if (dlg.open) dlg.close();
    toast(`✅ ${t("budgetOk")}${b.budget != null ? ` · ${t("left")} <b>${zl(b.left)}</b>` : ""}`, "ok", 4000);
    refreshAfterBudget();
    return;
  }
  const loc = { pl: "pl-PL", en: "en-GB" }[getLang()];
  const when = (i) => i.start ? new Date(i.start).toLocaleString(loc, { weekday: "short", day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" }) : (i.date || "");
  const suggest = Math.ceil(b.spent);
  dlg.innerHTML = `<form method="dialog" class="dlg">
    <h2 id="budget-dlg-title">💸 ${t("overTitle")}</h2>
    <p>${t("pickedFor")} ${b.horizon.days > 1 ? t("wholeWeek").toLowerCase() : t("thisDay")}: <b>${zl(b.spent)}</b> · ${t("budget")}: <b>${zl(b.budget)}</b><br>
      <b class="bad">${t("overBy")} ${zl(b.over_by)}</b>${b.unknown_count ? ` <span class="est">(+ ${b.unknown_count} ${t("unknownPrices")})</span>` : ""}</p>
    <h3>${t("fixRemove")}</h3>
    <ul class="fixes">${b.fixes.map((f) => `<li><span>✕ ${f.titles.map((x) => `„${esc(x)}”`).join(" + ")}<br><small class="ok">✓ ${t("saves")} ${zl(f.saves)} – ${t("fitsAfter")}</small></span>
      <button type="button" class="btn ghost small" data-unlike="${esc(f.ids.join(","))}">${t("unpick")}</button></li>`).join("")}</ul>
    <details><summary>${t("allPaid")} (${b.items.filter((i) => i.price).length})</summary><ul class="fixes">
      ${b.items.filter((i) => i.price).map((i) => `<li><span>${esc(i.title)}<br><small class="est">${esc(when(i))} · ${zl(i.price)}${i.basis === "from" ? " " + t("priceFrom") : ""}</small></span>
      <button type="button" class="btn ghost small" data-unlike="${esc(i.id)}">${t("unpick")}</button></li>`).join("")}</ul></details>
    <h3>${t("fixBudget")}</h3>
    <div class="row"><label class="field" style="flex:1">${t("newBudget")}<input id="dlg-budget" type="number" min="0" step="1" inputmode="numeric" value="${suggest}"></label>
      <button type="button" class="btn primary" id="dlg-set" style="align-self:flex-end">${t("save")}</button></div>
    <div class="dlg-foot"><button type="button" class="btn ghost" id="dlg-auto">🪄 ${t("autoFit")}</button><button class="btn ghost" value="close">${t("keepAsIs")}</button></div>
  </form>`;
  dlg.querySelectorAll("[data-unlike]").forEach((btn) => btn.addEventListener("click", async () => {
    btn.disabled = true;
    let last;
    for (const id of btn.dataset.unlike.split(",")) last = await api(`/api/session/${state.sid}/unlike`, { method: "POST", body: { event_id: id } });
    likedChanged(last.liked_count);
    state.wasOver = !!last.budget.over_by;
    openBudget(last.budget).catch(onError);
  }));
  dlg.querySelector("#dlg-set").addEventListener("click", async () => {
    const v = Number(dlg.querySelector("#dlg-budget").value);
    if (!(v >= 0)) return;
    state.profile.budget = v;
    persist();
    await saveSession();
    const nb = await api(`/api/session/${state.sid}/budget`);
    state.wasOver = !!nb.over_by;
    openBudget(nb).catch(onError);
  });
  dlg.querySelector("#dlg-auto").addEventListener("click", async () => {
    // planer sam zostawia to, co się mieści (wybrane zostają na liście Wybrane)
    await api(`/api/session/${state.sid}/plan/modify`, { method: "POST", body: { ops: [{ op: "fit_budget" }] } });
    dlg.close();
    show("plan");
  });
  dlg.onclose = refreshAfterBudget;
  if (!dlg.open) dlg.showModal();
}

function refreshAfterBudget() {
  if (!$("#view-plan").hidden) renderPlan().catch(onError);
  if (!$("#view-profile").hidden) renderProfile().catch(onError);
  if (!$("#view-liked").hidden) renderLiked().catch(onError);
}

// ---------- animacja po swipe: emotka pasująca do rodzaju wydarzenia ----------
// move = ruch dużej emotki, flow = jak rozlatują się małe (burst: na boki, rise: do góry falami).
const FX = {
  rozrywka:         { hero: "💃", parts: ["🕺", "🪩", "🎉", "✨", "🎊"], move: "dance", flow: "burst" },
  muzyka:           { hero: "🎸", parts: ["🎵", "🎶", "🎤", "🎷", "🎵"], move: "rock", flow: "rise" },
  teatr_film:       { hero: "🎭", parts: ["🎬", "🍿", "🎟️", "⭐", "🍿"], move: "flip", flow: "burst" },
  sztuka:           { hero: "🎨", parts: ["🔴", "🟡", "🔵", "🟢", "🖌️"], move: "spin", flow: "burst" },
  warsztaty:        { hero: "🧶", parts: ["✂️", "🧵", "🪡", "🛠️", "✨"], move: "roll", flow: "burst" },
  ruch_sport:       { hero: "🏃", parts: ["⚽", "🚴", "🏐", "💨", "🏅"], move: "run", flow: "burst" },
  dzieci_rodzina:   { hero: "🧸", parts: ["🎈", "🎈", "🎠", "🪁", "🎈"], move: "bounce", flow: "rise" },
  spotkania_ludzie: { hero: "🤝", parts: ["☕", "💬", "🎲", "😊", "💬"], move: "shake", flow: "burst" },
  nauka_wyklady:    { hero: "💡", parts: ["🎓", "📚", "🔬", "✨", "🧠"], move: "glow", flow: "burst" },
};
const FX_DEFAULT = { hero: "💖", parts: ["✨", "⭐", "💫", "✨", "💖"], move: "pop", flow: "burst" };
const kindOf = (e) => e.main_interest || (e.interests || [])[0];
const fxFor = (e) => FX[kindOf(e)] || FX_DEFAULT;
const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function playSwipeFx(e, liked) {
  const layer = $("#fx");
  if (!layer) return;
  const box = document.createElement("div");
  box.className = `fx ${liked ? "fx-yes" : "fx-no"}`;
  if (!liked) {
    box.innerHTML = `<span class="fx-hero wave">👋</span>`;
  } else {
    const f = fxFor(e), k = kindOf(e);
    const n = reduceMotion() ? 0 : 14;
    const parts = Array.from({ length: n }, (_, i) => {
      const a = (i / n) * Math.PI * 2 + Math.random() * 0.5;
      const dist = 110 + Math.random() * 90;
      const [dx, dy] = f.flow === "rise"
        ? [(Math.random() - 0.5) * 260, -(160 + Math.random() * 160)]
        : [Math.cos(a) * dist, Math.sin(a) * dist - 30];
      const style = `--dx:${dx.toFixed(0)}px;--dy:${dy.toFixed(0)}px;--r:${((Math.random() - 0.5) * 140).toFixed(0)}deg;--d:${(Math.random() * 0.18).toFixed(2)}s;--s:${(0.8 + Math.random() * 0.7).toFixed(2)}`;
      return `<span class="fx-p ${f.flow}" style="${style}">${f.parts[i % f.parts.length]}</span>`;
    }).join("");
    box.innerHTML = `${parts}<span class="fx-hero ${f.move}">${f.hero}</span>
      <span class="fx-label">♥ ${esc(k ? t("int_" + k) : t("yes"))}</span>`;
    if (navigator.vibrate) try { navigator.vibrate(18); } catch {}
  }
  layer.appendChild(box);
  setTimeout(() => box.remove(), liked ? 1500 : 800);
}

state.pendingSwipe = Promise.resolve();
state.undoable = 0; // ile swipe'ów z tej wizyty można cofnąć

async function decide(liked) {
  const e = state.cards.shift();
  if (!e) return;
  const el = $("#deck .card");
  if (el) {
    el.classList.remove("dragging", "enter");
    el.classList.add(liked ? "out-yes" : "out-no");
  }
  playSwipeFx(e, liked);
  state.pendingSwipe = api(`/api/session/${state.sid}/swipe`, { method: "POST", body: { event_id: e.id, liked } })
    .then((r) => {
      if (liked) {
        likedChanged(r.liked_count);
        afterLike(e, r);
      } else {
        setLikedCount(r.liked_count);
      }
      if (state.cards.length < 3) loadCards();
    })
    .catch(onError);
  state.undoable += 1;
  $("#btn-undo").hidden = false;
  setTimeout(() => renderDeck(true), 260);
}

// #15: cofnij ostatni swipe – karta wraca na wierzch talii, ranking zapomina ten swipe.
async function undoSwipe() {
  if (!state.undoable) return;
  await state.pendingSwipe; // najpierw musi dojść poprzedni swipe, inaczej cofnęlibyśmy wcześniejszy
  try {
    const r = await api(`/api/session/${state.sid}/undo`, { method: "POST" });
    state.undoable -= 1;
    likedChanged(r.liked_count);
    if (r.event) {
      state.cards = [r.event, ...state.cards.filter((c) => c.id !== r.event.id)];
      renderDeck();
    }
  } catch (err) {
    if (!String(err).startsWith("Error: 409")) throw err;
    state.undoable = 0;
  }
  $("#btn-undo").hidden = !state.undoable;
}

// #15: „Zacznij od nowa” – dwa kliknięcia (bez okienka systemowego), profil zostaje.
let restartArmed = false;
async function restart() {
  const btn = $("#btn-restart");
  if (!restartArmed) {
    restartArmed = true;
    btn.textContent = t("restartConfirm");
    btn.classList.add("danger");
    setTimeout(() => { restartArmed = false; btn.textContent = t("restart"); btn.classList.remove("danger"); }, 5000);
    return;
  }
  restartArmed = false;
  await api(`/api/session/${state.sid}/reset_swipes`, { method: "POST" });
  state.undoable = 0;
  state.plan = null;
  $("#btn-undo").hidden = true;
  state.liked = [];
  likedChanged(0);
  renderSavedPreview();
  btn.textContent = t("restart");
  btn.classList.remove("danger");
  $("#restart-status").textContent = t("restartDone");
  if (!$("#view-profile").hidden) renderProfile().catch(onError);
}

function enableDrag(card) {
  let x0 = null, y0 = 0, dx = 0, moved = 0;
  const yes = card.querySelector(".stamp.yes"), no = card.querySelector(".stamp.no");
  card.addEventListener("pointerdown", (ev) => {
    if (ev.target.closest("a, .more-btn")) return;
    card.classList.remove("enter"); // animacja wejścia nie może nadpisywać pozycji przy przeciąganiu
    x0 = ev.clientX; y0 = ev.clientY; dx = 0; moved = 0; card.classList.add("dragging"); card.setPointerCapture(ev.pointerId);
  });
  card.addEventListener("pointermove", (ev) => {
    if (x0 == null) return;
    dx = ev.clientX - x0;
    moved = Math.max(moved, Math.abs(dx), Math.abs(ev.clientY - y0));
    card.style.transform = `translateX(${dx}px) rotate(${dx / 20}deg)`;
    yes.style.opacity = Math.max(0, dx / 120); no.style.opacity = Math.max(0, -dx / 120);
  });
  const end = () => {
    if (x0 == null) return;
    x0 = null; card.classList.remove("dragging");
    if (Math.abs(dx) > 110) decide(dx > 0);
    else {
      card.style.transform = ""; yes.style.opacity = no.style.opacity = 0;
      if (moved < 8 && state.cards[0]) openSheet(state.cards[0]); // zwykłe dotknięcie
    }
  };
  card.addEventListener("pointerup", end);
  card.addEventListener("pointercancel", end);
}

// ---------- polubione ----------
let map = null, layer = null, mode = "list";

let likedDay = null;
let likedRequest = null;
let loadedLikedSid = null;
let failedLikedSid = null;

function setLikedCount(count) {
  $("#liked-count").textContent = count;
  $("#sidebar-liked-count").textContent = count;
}

function likedChanged(count) {
  setLikedCount(count);
  refreshLiked(true).catch(onError);
}

function refreshLiked(fresh = false) {
  const sid = state.sid;
  if (!sid) return Promise.resolve([]);
  if (!fresh && likedRequest?.sid === sid) return likedRequest.promise;
  const request = { sid };
  likedRequest = request;
  failedLikedSid = null;
  request.promise = api(`/api/session/${sid}/liked`)
    .then(({ events }) => {
      if (sid !== state.sid) return [];
      if (likedRequest !== request) return likedRequest?.promise ?? state.liked;
      loadedLikedSid = sid;
      state.liked = events;
      setLikedCount(events.length);
      renderSavedPreview();
      if (!$("#view-liked").hidden) renderLikedView();
      return events;
    })
    .catch((error) => {
      if (sid !== state.sid || likedRequest !== request) return state.liked;
      failedLikedSid = sid;
      renderSavedPreview();
      if (!$("#view-liked").hidden) renderLikedView();
      throw error;
    })
    .finally(() => { if (likedRequest === request) likedRequest = null; });
  return request.promise;
}

const savedDateParts = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/Warsaw", year: "numeric", month: "2-digit", day: "2-digit",
});

function warsawDay(date) {
  const parts = Object.fromEntries(savedDateParts.formatToParts(date).map(({ type, value }) => [type, value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function flexibleVisit(e) {
  return !e.start && e.date_from && e.date_to && e.date_from < e.date_to;
}

function shortVisitDay(day) {
  const loc = { pl: "pl-PL", en: "en-GB" }[getLang()];
  return new Date(`${day}T12:00:00Z`).toLocaleDateString(loc, { day: "numeric", month: "short", timeZone: "UTC" });
}

function visitWhen(e) {
  return e.visit_date ? `${fill("visitSuggested", shortVisitDay(e.visit_date))} · ${t("visitCheck")}`
    : `${t("visitUnscheduled")} · ${t("visitCheck")}`;
}

function canEditVisit(e) {
  return flexibleVisit(e) && e.date_to >= warsawDay(new Date());
}

function announceVisit(event, day) {
  if (!day) return;
  toast(`${esc(fill("visitSaved", shortVisitDay(day)))} · ${esc(t("visitCheck"))}`, "info", 8000, {
    label: t("visitChange"), run: () => openVisitDate({ ...event, visit_date: day }),
  }, "visit");
}

function openVisitDate(e) {
  if (!canEditVisit(e)) return;
  const dlg = $("#visit-date-dlg");
  if (dlg.open) return;
  const today = warsawDay(new Date());
  const min = e.date_from < today ? today : e.date_from;
  const initial = e.visit_date >= min && e.visit_date <= e.date_to ? e.visit_date : min;
  dlg.innerHTML = `<form class="dlg">
    <h2 id="visit-date-title">${t("visitChange")}</h2>
    <p>${esc(e.title)}</p>
    <p class="est">${esc(t("visitCheck"))} · <a href="${esc(e.source_url)}" target="_blank" rel="noopener">${t("openSource")}</a></p>
    <label class="field">${t("visitDay")}
      <input type="date" name="visit_date" required min="${esc(min)}" max="${esc(e.date_to)}" value="${esc(initial)}">
    </label>
    <p class="status" role="status" hidden></p>
    <div class="dlg-foot">
      <button type="button" class="btn ghost" data-close-visit>${t("close")}</button>
      <button type="submit" class="btn primary">${t("save")}</button>
    </div>
  </form>`;
  const form = dlg.querySelector("form");
  form.querySelector("[data-close-visit]").addEventListener("click", () => dlg.close());
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("[type=submit]");
    const status = form.querySelector("[role=status]");
    button.disabled = true;
    status.hidden = true;
    try {
      const result = await api(`/api/session/${state.sid}/liked/${encodeURIComponent(e.id)}/visit-date`, {
        method: "PUT", body: { visit_date: form.elements.visit_date.value },
      });
      dlg.close();
      announceVisit(e, result.visit_date);
      if (!$("#view-liked").hidden && likedDay !== null && likedDay !== result.visit_date) {
        likedDay = result.visit_date;
        renderLikedFilter();
      }
      if (!$("#view-profile").hidden) renderProfile(true).catch(onError);
      else refreshLiked(true).catch(onError);
    } catch (error) {
      console.error(error);
      status.textContent = t("visitSaveError");
      status.hidden = false;
    } finally {
      button.disabled = false;
    }
  });
  dlg.showModal();
}

function savedEventDay(event) {
  if (event.start && Number.isFinite(Date.parse(event.start))) {
    return warsawDay(new Date(event.start));
  }
  if (flexibleVisit(event)) return event.visit_date || "";
  return /^\d{4}-\d{2}-\d{2}$/.test(event.date_from || "") ? event.date_from : "";
}

function savedGroups(events) {
  const groups = new Map();
  for (const event of events) {
    const day = savedEventDay(event);
    if (!groups.has(day)) groups.set(day, []);
    groups.get(day).push(event);
  }
  return [...groups].sort(([a], [b]) => (a || "9999").localeCompare(b || "9999"));
}

function savedDateLabel(day, monthOnly = false) {
  if (!day) return t("savedNoDate");
  const locale = { pl: "pl-PL", en: "en-GB" }[getLang()];
  return new Date(`${day}T12:00:00Z`).toLocaleDateString(locale, {
    month: "long", year: "numeric", ...(monthOnly ? {} : { day: "numeric" }), timeZone: "UTC",
  });
}

function savedEmptyMessage(empty = "emptyLiked") {
  if (state.sid && failedLikedSid === state.sid) return t("savedLoadError");
  if (state.sid && loadedLikedSid !== state.sid) return t("savedLoading");
  return t(empty);
}

function renderSavedPreview() {
  const root = $("#saved-preview");
  const groups = savedGroups(loadedLikedSid === state.sid ? state.liked : []);
  if (!groups.length) {
    root.innerHTML = `<p class="empty">${esc(savedEmptyMessage())}</p>`;
    return;
  }
  let month = null;
  root.innerHTML = groups.map(([day, events]) => {
    const monthKey = day.slice(0, 7);
    const heading = day && monthKey !== month ? `<h2 class="saved-month">${esc(savedDateLabel(day, true))}</h2>` : "";
    month = monthKey;
    const label = savedDateLabel(day);
    const visible = events.length > 3 ? events.slice(0, 2) : events;
    const hiddenCount = events.length - visible.length;
    return `${heading}<div class="saved-day-row" role="group" aria-label="${esc(label)}">
      <span class="saved-day-num" aria-hidden="true">${day ? Number(day.slice(-2)) : "—"}</span>
      <div class="saved-thumbs">
        ${visible.map((e) => `<button type="button" class="saved-thumb" data-saved-id="${esc(e.id)}" title="${esc(e.title)}">
          <span class="saved-thumb-art" aria-hidden="true">
            <span>${(FX[kindOf(e)] || FX_DEFAULT).hero}</span>
            ${e.image_url ? `<img src="${esc(e.image_url)}" alt="" loading="lazy" decoding="async">` : ""}
          </span>
          <span class="saved-thumb-title">${esc(e.title)}</span>
        </button>`).join("")}
        ${hiddenCount ? `<button type="button" class="saved-more" data-saved-day="${esc(day)}"
          aria-label="${esc(fill("savedMore", hiddenCount))} · ${esc(label)}">+${hiddenCount}</button>` : ""}
      </div>
    </div>`;
  }).join("");
}

function likedViewEvents() {
  if (loadedLikedSid !== state.sid) return [];
  return likedDay === null ? state.liked : state.liked.filter((event) => savedEventDay(event) === likedDay);
}

function setLikedMode(next) {
  mode = next;
  document.querySelectorAll("#view-liked .seg-btn").forEach((button) => {
    const active = button.dataset.mode === mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  $("#liked-list").hidden = mode !== "list";
  $("#liked-map").hidden = mode !== "map";
}

function renderLikedFilter() {
  const filter = $("#liked-filter");
  filter.hidden = likedDay === null;
  filter.innerHTML = likedDay === null ? "" : `<strong>${esc(savedDateLabel(likedDay))}</strong>
    <button type="button" class="btn ghost small" id="liked-all-days">${t("savedAllDays")}</button>`;
}

function renderLikedView() {
  const list = $("#liked-list");
  const groups = savedGroups(likedViewEvents());
  list.innerHTML = groups.length
    ? groups.map(([day, events]) => `${likedDay === null ? `<h2 class="liked-day">${esc(savedDateLabel(day))}</h2>` : ""}
      ${events.map((e) => `<article class="item"><h3>${esc(e.title)}</h3>${facts(e, { showVisit: true })}
        ${canEditVisit(e) ? `<button type="button" class="btn ghost small" data-visit-id="${esc(e.id)}">${t("visitChange")}</button>` : ""}</article>`).join("")}`).join("")
    : `<div class="empty">${esc(savedEmptyMessage(likedDay === null ? "emptyLiked" : "savedDayEmpty"))}</div>`;
  if (mode === "map") drawMap();
}

function renderLiked() {
  renderLikedView();
  return refreshLiked();
}

function drawMap() {
  const el = $("#liked-map");
  if (!window.L) { el.textContent = t("mapUnavailable"); return; }
  if (!map) {
    map = L.map(el).setView([54.372, 18.638], 12);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(map);
  }
  if (layer) layer.remove();
  layer = L.layerGroup().addTo(map);
  const pts = [];
  const s = state.profile.start;
  if (s.lat) {
    homeMarker(s, layer, `${t("start")}: ${esc(s.name)}`);
    pts.push([s.lat, s.lon]);
  }
  likedViewEvents().filter((e) => e.lat).forEach((e) => {
    L.marker([e.lat, e.lon], { icon: eventIcon(e, "liked"), title: e.title, keyboard: true })
      .bindTooltip(esc(e.title), { direction: "top", offset: [0, -30] })
      .bindPopup(`<b>${esc(e.title)}</b><br>${flexibleVisit(e) ? esc(visitWhen(e)) : fmtWhen(e)}<br>${fmtPrice(e)}<br>${fmtTravel(e)}<br><a href="${esc(e.source_url)}" target="_blank" rel="noopener">${t("openSource")}</a>`).addTo(layer);
    pts.push([e.lat, e.lon]);
  });
  setTimeout(() => { map.invalidateSize(); if (pts.length) map.fitBounds(pts, { padding: [30, 30], maxZoom: 15 }); }, 50);
}

// ---------- plan ----------
const hm = (iso) => (iso ? iso.slice(11, 16) : "");
state.plan = null;

const QUICK = [["near", "qNear"], ["set_to", "qNoEvening", { time: "18:00" }], ["cheaper", "qCheaper"], ["free", "qFree"], ["add", "qAdd"]];

async function renderPlan(given = null, feedback = "") {
  const body = $("#plan-body");
  if (!given) body.innerHTML = `<div class="empty">…</div>`;
  const p = given || await api(`/api/session/${state.sid}/plan`, { method: "POST", body: { kind: "day", date: state.planDate || null } });
  state.planDate = p.state.date;
  state.plan = p;

  const c = p.cost;
  const costLine = `${t("cost")}: <b>${c.total_known} zł</b> <span class="est">(${t("knownPrices")})</span>`
    + (c.unknown_count ? ` · ${c.unknown_count} ${t("unknownPrices")}` : "")
    + (c.budget != null ? ` · ${t("budget")} ${c.budget} zł: ${c.within_budget === true ? `<b class="ok">${t("inBudget")}</b>`
      : c.within_budget === false ? `<b class="bad">${t("overBudget")}</b>` : `<b>${t("budgetUnknown")}</b>`}` : "");

  // „Zamiast tego możesz” (#27): wydarzenia, które przegrały z danym punktem planu.
  const altsFor = {};
  p.unscheduled.filter((u) => u.reason === "conflict" && u.conflict_with_id).forEach((u) => {
    (altsFor[u.conflict_with_id] = altsFor[u.conflict_with_id] || []).push(u.event);
  });
  const altBlock = (e) => {
    const alts = altsFor[e.id] || [];
    if (!alts.length) return "";
    return `<div class="alts"><p class="alts-h">${t("insteadYouCan")}</p><ul>${alts.map((a) => `<li>
      <span><b>${a.start ? hm(a.start) : ""}</b> ${esc(a.title)}${a.venue_name ? ` <span class="est">· ${esc(a.venue_name)}</span>` : ""}</span>
      <button type="button" class="btn ghost small" data-swap-keep="${esc(a.id)}" data-swap-drop="${esc(e.id)}">${t("pickInstead")}</button></li>`).join("")}</ul></div>`;
  };

  let n = 0;
  const rows = p.items.map((it) => {
    if (it.type === "travel") {
      const firstRide = it.transit && it.transit.legs.find((l) => l.type === "ride");
      const icon = it.mode === "pieszo" ? "🚶" : (firstRide && firstRide.vehicle === "autobus" ? "🚌" : "🚋");
      const how = it.mode ? `${it.mode === "pieszo" ? t("walk") : t("transit")} ~${it.minutes} ${t("minutes")}${it.km != null ? ` · ${it.km} km` : ""}` : `~${it.minutes} ${t("minutes")}`;
      const leave = `<span class="leave">${t("leaveAt")} ${hm(it.depart)}</span>`;
      const home = it.home ? ` <span class="home-by">· ${t("homeBy")} ${hm(it.arrive)}</span>` : "";
      return `<li class="tl travel"><time>${hm(it.depart)}</time><div>${leave}${home}<br>
        <span aria-hidden="true">${icon}</span> ${it.home ? t("travelHome") : t("travelTo")} <b>${esc(it.to || "—")}</b><br>
        ${it.transit ? transitLegs(it) : `<span class="est">${how} (${estLabel(it)})${it.unknown ? " – " + t("unknownTravel") : ""}</span>${mapLink(it)}`}</div></li>`;
    }
    if (it.type === "break") {
      return `<li class="tl brk"><time>${hm(it.start)}</time><div>${it.meal ? "🍽 " + t("meal") : "☕ " + t("breakT")} · ${it.minutes} ${t("minutes")}</div></li>`;
    }
    n += 1;
    const e = it.event;
    const planBHtml = it.needs_plan_b ? `<div class="plan-b">
      <div class="plan-b-head">${esc(t("planBTitle"))}</div>
      <p class="est">${esc(t("planBHint"))}</p>
      ${it.plan_b && it.plan_b.length ? it.plan_b.map((alt) => `<div class="plan-b-opt">
        <div><b>${esc(alt.title)}</b> · ${hm(alt.start)} · ${esc(alt.venue_name || "")} · ${fmtPrice(alt)}
          · <a href="${esc(alt.source_url)}" target="_blank" rel="noopener">${esc(t("openSource"))}</a>
          ${alt.indoor_source_url ? ` · <a href="${esc(alt.indoor_source_url)}" target="_blank" rel="noopener">OSM</a>` : ""}</div>
        <button type="button" class="btn primary small" data-swap-from="${esc(e.id)}" data-swap-to="${esc(alt.id)}">⇄ ${esc(t("usePlanB"))}</button>
      </div>`).join("") : `<p class="nodata">${esc(t("planBNone"))}</p>`}
    </div>` : "";
    return `<li class="tl ev"><time class="ev-time">${hm(it.start)}<small>– ${it.end_estimated ? "ok. " : ""}${hm(it.end)}</small></time>
      <div class="item"><h3><span class="num">${n}</span> ${esc(e.title)}</h3>${facts(e, { inPlan: true })}
      ${it.end_estimated ? `<p class="est">~ ${t("endEst")}</p>` : ""}
      ${altBlock(e)}
      ${planBHtml}
      <div class="row"><button type="button" class="btn ghost small" data-op="replace" data-target="${n}">⇄ ${t("replace")}</button>
      <button type="button" class="btn ghost small" data-op="remove" data-target="${n}">✕ ${t("remove")}</button></div></div></li>`;
  }).join("");

  const sugg = p.suggestions.length ? `<h2 class="sec">${t("fitsGap")}</h2>` + p.suggestions.map((s) => `
    <article class="item sugg"><p class="est">${hm(s.gap.from)}–${hm(s.gap.to)}</p><h3>${esc(s.event.title)}</h3>${facts(s.event)}
    <button type="button" class="btn primary small" data-add="${esc(s.event.id)}">＋ ${t("add")}</button></article>`).join("") : "";

  const nf = p.unscheduled.filter((u) => u.reason !== "other_day" && !(u.reason === "conflict" && u.conflict_with_id));
  const notFit = nf.length ? `<details class="notfit"><summary>${t("notFit")} (${nf.length})</summary><ul>
    ${nf.map((u) => `<li><b>${esc(u.event.title)}</b> – ${t("r_" + u.reason)}${u.ends_at ? ` (~${hm(u.ends_at)})` : ""}${u.conflict_with ? ` „${esc(u.conflict_with)}”` : ""}${u.reason === "no_time" ? ` · <a href="${esc(u.event.source_url)}" target="_blank" rel="noopener">${t("openSource")}</a>` : ""}</li>`).join("")}
    </ul></details>` : "";

  const o = p.state.overrides || {};
  const active = [
    o.max_travel_min != null ? `${t("qNear")} ≤ ${o.max_travel_min} ${t("minutes")}` : null,
    o.from ? `${t("from")} ${o.from}` : null,
    o.to ? `${t("to")} ${o.to}` : null,
    o.free_only ? t("qFree") : (o.budget != null ? `${t("budget")} ${o.budget} zł` : null),
    o.fit_budget ? `🪄 ${t("autoFit")}` : null,
    p.state.rain_mode ? `☔ ${t("rainModeOn")}` : null,
    ...p.state.excluded.map((x) => `✕ ${x.title}`),
  ].filter(Boolean);

  const wBar = (() => {
    const w = p.weather;
    const rainOn = !!p.state.rain_mode;
    let info = `<span class="nodata">${esc(t("weatherNoData"))}</span>`;
    if (w && w.available && w.summary) {
      const s = w.summary;
      const tr = s.temp_min != null && s.temp_max != null ? `${s.temp_min}…${s.temp_max}°C` : "";
      const status = s.rainy
        ? `<b class="bad">${esc(t("rainWarning"))}</b> (${s.max_precip_mm} mm, ${s.max_precip_prob}%)`
        : esc(t("dryForecast"));
      info = `<span class="w-ico">${s.icon}</span><div><b>${esc(t(s.condition))}</b> ${tr} · ${status}
        <div class="est"><a href="${esc(w.source_url)}" target="_blank" rel="noopener">${esc(t("weatherSource"))}</a></div></div>`;
    }
    return `<div class="weather-bar">
      <div class="weather-info">${info}</div>
      <button type="button" id="toggle-rain" class="chip" aria-pressed="${rainOn ? "true" : "false"}">☔ ${esc(t("rainMode"))}</button>
    </div>`;
  })();

  const loc = { pl: "pl-PL", en: "en-GB" }[getLang()];
  const dayName = new Date(`${p.date}T12:00:00`).toLocaleDateString(loc, { weekday: "long", day: "numeric", month: "long" });
  body.innerHTML = `${p.horizon && p.horizon.length > 1 ? `<div class="week-strip" id="week-strip" role="tablist" aria-label="${t("wholeWeek")}"></div>` : ""}<header class="plan-head"><h2>${esc(dayName.charAt(0).toUpperCase() + dayName.slice(1))}</h2>
    <p>${hm(p.window.from)}–${hm(p.window.to)} · ${t("start")}: ${esc(state.profile.start.name || "—")}</p>
    ${planSummary(p)}
    <div class="quick-edit" role="group" aria-label="${t("quickEdit")}">
      <button type="button" class="btn ghost small" data-qedit="0" aria-label="${t("qeWhen")}" title="${t("qeWhen")}">📅</button>
      <button type="button" class="btn ghost small" data-qedit="1" aria-label="${t("qeStart")}" title="${t("qeStart")}">📍</button>
      <button type="button" class="btn ghost small" data-qedit="3" aria-label="${t("qeBudget")}" title="${t("qeBudget")}">💰</button>
    </div></header>
    ${wBar}
    <form id="cmd-form" class="cmd" autocomplete="off">
      <label for="cmd" class="cmd-label">${t("cmdLabel")}</label>
      <div class="row"><input id="cmd" placeholder="${esc(t("cmdPlaceholder"))}"><button class="btn primary small" type="submit">${t("cmdGo")}</button></div>
      <div class="chips">${QUICK.map(([op, k], i) => `<button type="button" class="chip" data-quick="${i}">${t(k)}</button>`).join("")}</div>
    </form>
    ${feedback ? `<p class="feedback" role="status">${feedback}</p>` : ""}
    ${active.length ? `<p class="est">${t("activeChanges")}: ${active.map(esc).join(" · ")} · <button type="button" class="linkish" id="plan-restore">${t("restore")}</button></p>` : ""}
    <p>${costLine}</p>
    ${budgetLine(p.budget_status)}
    ${p.event_count ? `<ol class="timeline">${rows}</ol><div id="plan-map"></div><p class="map-legend" id="plan-legend"></p>` : `<div class="empty">${p.unscheduled.length || p.suggestions.length ? t("planNone") : t("planEmpty")}</div>`}
    ${sugg}${notFit}
    <p class="est">${t("planNote")}</p>`;

  const modify = async (payload) => {
    const r = await api(`/api/session/${state.sid}/plan/modify`, { method: "POST", body: payload });
    if (r.liked_count != null) $("#liked-count").textContent = r.liked_count;
    renderPlan(r.plan, r.understood ? r.applied.map(appliedText).join(" ") : esc(t("notUnderstood")));
  };
  $("#cmd-form").addEventListener("submit", (ev) => { ev.preventDefault(); const v = $("#cmd").value.trim(); if (v) modify({ command: v }).catch(onError); });
  body.querySelectorAll("[data-quick]").forEach((b) => b.addEventListener("click", () => {
    const [op, , extra] = QUICK[Number(b.dataset.quick)];
    modify({ ops: [{ op, ...(extra || {}) }] }).catch(onError);
  }));
  $("#toggle-rain")?.addEventListener("click", async () => {
    const next = await api(`/api/session/${state.sid}/plan`, {
      method: "POST", body: { kind: state.planKind, date: state.planDate || null, rain_mode: !p.state.rain_mode },
    });
    renderPlan(next);
  });
  body.querySelectorAll("[data-swap-to]").forEach((b) => b.addEventListener("click", () => {
    modify({ ops: [{ op: "swap_event", remove_id: b.dataset.swapFrom, add_id: b.dataset.swapTo }] }).catch(onError);
  }));
  body.querySelectorAll("[data-op]").forEach((b) => b.addEventListener("click", () => {
    modify({ ops: [{ op: b.dataset.op, target: b.dataset.target }] }).catch(onError);
  }));
  body.querySelectorAll("[data-swap-keep]").forEach((b) => b.addEventListener("click", () => {
    modify({ ops: [{ op: "swap", keep: b.dataset.swapKeep, drop: b.dataset.swapDrop }] }).catch(onError);
  }));
  body.querySelectorAll("[data-add]").forEach((b) => b.addEventListener("click", async () => {
    const r = await api(`/api/session/${state.sid}/swipe`, { method: "POST", body: { event_id: b.dataset.add, liked: true } });
    likedChanged(r.liked_count);
    renderPlan().catch(onError);
  }));
  const rs = $("#plan-restore");
  if (rs) rs.addEventListener("click", () => modify({ ops: [{ op: "reset" }] }).catch(onError));
  const fixBtn = $("#fix-budget");
  if (fixBtn) fixBtn.addEventListener("click", () => openBudget().catch(onError));
  if (p.horizon && p.horizon.length > 1) renderWeekStrip(p).catch(onError);
  if (p.event_count) drawPlanMap(p);
}

// Jedno zdanie na górze planu (#27): ile punktów, kiedy wyjść, kiedy wrócisz, ile to kosztuje.
function planSummary(p) {
  if (!p.event_count) return "";
  const travels = p.items.filter((it) => it.type === "travel");
  const first = travels[0], back = travels.find((it) => it.home);
  const c = p.cost;
  const parts = [`<b>${p.event_count} ${plural(p.event_count, t("evForms"))}</b>`];
  if (first) parts.push(`${t("leaveAt")} <b>${hm(first.depart)}</b>`);
  if (back) parts.push(`${t("homeBy")} <b>${hm(back.arrive)}</b>`);
  parts.push(`${t("cost")} <b>${zl(c.total_known)}</b>${c.unknown_count ? ` <span class="est">(+${c.unknown_count} ${t("unknownPrices")})</span>` : ""}`);
  return `<p class="plan-sum">${parts.join(" · ")}</p>`;
}

function monthlyLine(b) {
  if (!b || !b.monthly) return "";
  const m = b.monthly;
  return `<p class="budget-line ${m.left < 0 ? "over" : ""}">📅 ${t("monthlyBudget")}: ${zl(m.budget)} · `
    + (m.left < 0 ? `<b class="bad">${t("overBy")} ${zl(-m.left)}</b>` : `${t("monthlyLeft")} <b class="ok">${zl(m.left)}</b>`)
    + (b.unknown_count ? ` <span class="est">(+${b.unknown_count} ${t("unknownPrices")})</span>` : "") + `</p>`;
}

function budgetLine(b) {
  if (!b || b.budget == null) return monthlyLine(b);
  const scope = b.horizon.days > 1 ? t("pickedWeek") : t("pickedDay");
  return `<p class="budget-line ${b.over_by ? "over" : ""}">💰 ${scope}: <b>${zl(b.spent)}</b> / ${zl(b.budget)} · `
    + (b.over_by ? `<b class="bad">${t("overBy")} ${zl(b.over_by)}</b> <button type="button" class="btn small primary" id="fix-budget">${t("fixIt")}</button>`
      : `${t("left")} <b class="ok">${zl(b.left)}</b>`) + `</p>` + monthlyLine(b);
}

async function renderWeekStrip(p) {
  const w = await api(`/api/session/${state.sid}/week`);
  const strip = $("#week-strip");
  if (!strip) return;
  const loc = { pl: "pl-PL", en: "en-GB" }[getLang()];
  strip.innerHTML = w.days.map((d) => {
    const dt = new Date(`${d.date}T12:00:00`);
    const sel = d.date === p.state.date;
    return `<button type="button" role="tab" aria-selected="${sel}" class="day-tab${sel ? " sel" : ""}${d.event_count ? "" : " empty-day"}" data-date="${d.date}">
      <span class="dw">${d.weather ? d.weather.icon + " " : ""}${esc(dt.toLocaleDateString(loc, { weekday: "short" }))}</span><b>${dt.getDate()}</b>
      <span class="dn">${d.event_count ? `♥ ${d.event_count} · ${zl(d.cost.total_known)}` : "–"}</span></button>`;
  }).join("") + `<p class="week-total">${t("weekTotal")}: <b>${zl(w.total_known)}</b></p>`;
  strip.querySelectorAll("[data-date]").forEach((b) => b.addEventListener("click", () => {
    state.planDate = b.dataset.date;
    renderPlan().catch(onError);
  }));
}

// #41: gdy w rozkładzie nie ma połączenia – link do trasy w mapach (otwiera się w nowej karcie)
function mapLink(it) {
  return it.map_url ? ` <a class="map-route" href="${esc(it.map_url)}" target="_blank" rel="noopener">${t("mapRoute")} ↗</a>` : "";
}

function estLabel(it) {
  if (it.transit_status === "loading") return t("ttLoading");
  if (it.transit_status === "no_connection") return t("ttNone");
  return t("noTimetable");
}

// #8 etap B: dojazd z rozkładu ZTM – kolejne odcinki pieszo / tramwaj / autobus.
function transitLegs(it) {
  const tr = it.transit;
  const rows = tr.legs.map((l, i) => {
    if (l.type === "walk") {
      if (l.transfer) return `<li>🚶 ${t("transferWalk")} ${l.minutes} ${t("minutes")} → <b>${esc(l.to)}</b></li>`;
      if (!l.to) return `<li>🚶 ${l.minutes} ${t("minutes")} ${t("walkToDest")}</li>`;
      return `<li>🚶 ${l.minutes} ${t("minutes")} ${t("walkToStop")} <b>${esc(l.to)}</b></li>`;
    }
    const icon = l.vehicle === "tramwaj" ? "🚋" : "🚌";
    const veh = l.vehicle === "tramwaj" ? t("tram") : t("bus");
    return `<li class="ride ${l.vehicle === "tramwaj" ? "tram" : "bus"}">${icon} ${veh} <b class="line">${esc(l.line)}</b> ${t("dir")} ${esc(l.headsign)}<br>
      ${t("depAt")} <b>${hm(l.depart)}</b> ${t("fromStop")} ${esc(l.from_stop)} · ${l.stops} ${t("stopsN")} · ${t("getOff")} <b>${esc(l.to_stop)}</b> ${hm(l.arrive)}
      ${l.wheelchair ? `<br><span class="est">♿ ${t("lowFloor")}</span>` : ""}</li>`;
  }).join("");
  const warn = it.needs_transfer ? `<p class="warn">⚠ ${t("needsTransfer")}</p>` : "";
  return `${warn}<ol class="legs">${rows}</ol>
    <span class="est">${it.minutes} ${t("minutes")} · ${tr.transfers ? `${tr.transfers} ${t("transfersN")} · ` : ""}<a href="${esc(tr.source_url)}" target="_blank" rel="noopener">${t("byTimetable")}</a></span>`;
}

function appliedText(a) {
  const map = {
    near: () => `${t("qNear")}: ≤ ${a.value} ${t("minutes")}.`,
    set_to: () => `${t("to")} ${a.value}.`,
    set_from: () => `${t("from")} ${a.value}.`,
    cheaper: () => `${t("qCheaper")}: ${t("budget")} ${a.value} zł.`,
    free: () => `${t("qFree")}.`,
    kind: () => `${a.value === "evening" ? t("planEvening") : t("planDay")}.`,
    remove: () => `✕ ${a.title}.`,
    replace: () => `⇄ ${a.title} → ${a.new_title}.`,
    swap: () => `⇄ ${a.title} → ${a.new_title}.`,
    replace_none: () => `✕ ${a.title} – ${t("noReplacement")}.`,
    add: () => `＋ ${a.title}.`,
    add_none: () => t("noReplacement") + ".",
    not_found: () => `${t("notFoundItem")}: ${a.value ?? ""}.`,
    reset: () => `${t("restore")}.`,
    kept: () => t("kept_" + a.reason).replace("{v}", a.value ?? ""),
    fit_budget: () => `🪄 ${t("autoFit")}.`,
    rain: () => (a.value ? `☔ ${t("rainModeOn")}.` : `${t("rainMode")}: off.`),
  };
  return esc((map[a.op] || (() => ""))());
}

let planMap = null;
function drawPlanMap(p) {
  const el = $("#plan-map");
  if (!el || !window.L) return;
  if (planMap) { planMap.remove(); planMap = null; }
  planMap = L.map(el, { scrollWheelZoom: false }).setView([54.372, 18.638], 12);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(planMap);
  const s = state.profile.start;
  const home = s.lat ? [s.lat, s.lon] : null;
  const bounds = [];
  const walk = (a, b) => { if (a && b) L.polyline([a, b], { color: "#5f5a54", weight: 3, dashArray: "4 7" }).addTo(planMap); };
  if (home) {
    bounds.push(home);
    L.marker(home, { icon: homeIcon(), zIndexOffset: 1000 })
      .bindTooltip(`${t("startBack")}: ${esc(s.name || "")}`, { permanent: true, direction: "right", offset: [16, -18], className: "home-tip" })
      .addTo(planMap);
  }
  // kolejne miejsca docelowe dojazdów: wydarzenia, a na końcu dom
  const events = p.items.filter((it) => it.type === "event");
  let prev = home, n = 0, evIdx = 0;
  p.items.forEach((it) => {
    if (it.type === "event") {
      n += 1;
      const e = it.event;
      if (e.lat != null) {
        bounds.push([e.lat, e.lon]);
        L.marker([e.lat, e.lon], { icon: numIcon(n) })
          .bindPopup(`<b>${n}. ${esc(e.title)}</b><br>${hm(it.start)}–${hm(it.end)}`).addTo(planMap);
      }
      return;
    }
    if (it.type !== "travel") return;
    const target = it.home ? home : (events[evIdx] && events[evIdx].event.lat != null ? [events[evIdx].event.lat, events[evIdx].event.lon] : null);
    if (!it.home) evIdx += 1;
    if (it.transit) {
      let cur = prev;
      it.transit.legs.filter((l) => l.type === "ride").forEach((l) => {
        walk(cur, l.path[0]);
        // powrót do domu: inny kolor i przerywana linia, żeby nie zlewał się z dojazdem (#28)
        const style = it.home ? { color: "#7a4fd0", weight: 4, opacity: 0.9, dashArray: "10 6" }
          : { color: l.vehicle === "tramwaj" ? "#a3122a" : "#1a5fd0", weight: 5, opacity: 0.85 };
        L.polyline(l.path, style)
          .bindPopup(`${l.vehicle === "tramwaj" ? "🚋" : "🚌"} <b>${esc(l.line)}</b> ${esc(l.from_stop)} ${hm(l.depart)} → ${esc(l.to_stop)} ${hm(l.arrive)}`).addTo(planMap);
        L.circleMarker(l.path[0], { radius: 5, color: "#1d1b19", fillColor: "#ffd98a", fillOpacity: 1 }).bindPopup(`${esc(l.from_stop)} – ${t("depAt")} ${hm(l.depart)}`).addTo(planMap);
        bounds.push(...l.path);
        cur = l.path[l.path.length - 1];
      });
      walk(cur, target);
    } else {
      if (prev && target) L.polyline([prev, target], { color: it.home ? "#7a4fd0" : "#1f5f7a", weight: 3, dashArray: "6 8" }).addTo(planMap);
    }
    prev = target || prev;
  });
  const legend = $("#plan-legend");
  if (legend) legend.innerHTML = home
    ? `<span>🏠 ${t("startBack")}</span><span><i class="lg go"></i>${t("lgGo")}</span><span><i class="lg back"></i>${t("lgBack")}</span><span><i class="lg walk"></i>${t("lgWalk")}</span>`
    : `<span class="est">${t("noStartOnMap")}</span>`;
  setTimeout(() => { planMap.invalidateSize(); if (bounds.length) planMap.fitBounds(bounds, { padding: [30, 30], maxZoom: 15 }); }, 50);
}

// ---------- powitanie ----------
const fill = (key, n) => t(key).replace("{n}", n);

async function renderWelcome() {
  welcomeFx.last = -1; welcomeFx.panChecked = 0;
  requestAnimationFrame(welcomeFrame); // stan efektów + sprawdzenie, czy ekran 2 mieści się w oknie
  // Tytuł słowo po słowie (animacja w CSS), data dnia i liczba prawdziwych wydarzeń na dziś.
  $("#hero-title").innerHTML = t("heroTitle").split(" ").map((w, i) => `<span style="--i:${i}">${esc(w)}</span>`).join(" ");
  const loc = { pl: "pl-PL", en: "en-GB" }[getLang()];
  $("#hero-date").textContent = `Gdańsk · ${new Date().toLocaleDateString(loc, { weekday: "long", day: "numeric", month: "long" })}`;
  const planLink = $("#w-plan");
  planLink.hidden = true;
  if (state.sid) {
    api(`/api/session/${state.sid}`).then((r) => {
      setLikedCount(r.liked.length);
      if (r.liked.length) { planLink.textContent = fill("yourPlan", r.liked.length); planLink.hidden = false; }
      const cc = $("#w-cal-count");
      cc.textContent = r.liked.length; cc.hidden = !r.liked.length;
    }).catch(() => {});
  }
  try {
    if (state.todayCount == null) state.todayCount = (await api("/api/events?days=1")).count;
  } catch { state.todayCount = 0; }
  const n = state.todayCount;
  $("#hero-lead").textContent = n ? fill("heroLead", `${n} ${plural(n, t("evForms"))}`) : t("heroLead0");
}

// ---------- mapa „Odkrywaj” (wszystkie wydarzenia z pinezkami) ----------
const PIN = { muzyka: "🎵", teatr_film: "🎭", sztuka: "🎨", warsztaty: "🧶", ruch_sport: "🏃", dzieci_rodzina: "🧸", spotkania_ludzie: "☕", nauka_wyklady: "🎓", rozrywka: "🎉" };
const explore = { map: null, layer: null, offset: 0, request: 0, events: [], liked: new Set(), markers: new Map(), sel: null };

function renderExploreDays() {
  $("#explore-days").innerHTML = Array.from({ length: 7 }, (_, offset) => {
    const label = offset === 0 ? t("today") : offset === 1 ? t("tomorrow") : dayLabel(offset);
    return chip(label, offset === explore.offset, `data-offset="${offset}"`);
  }).join("");
}

// wspólne pinezki dla wszystkich map (Mapa, Wybrane, Plan, asystent): kropla z emoji kategorii, 🏠 start, numer w planie
const pinEmoji = (e) => PIN[e.main_interest || (e.interests || [])[0]] || "📍";
const dropIcon = (inner, cls = "") => L.divIcon({ className: "", html: `<div class="ev-pin ${cls}"><span>${inner}</span></div>`, iconSize: [34, 34], iconAnchor: [17, 34] });
const homeIcon = () => dropIcon("🏠", "home");
const eventIcon = (e, cls = "") => dropIcon(pinEmoji(e), cls);
const numIcon = (n) => dropIcon(String(n), "num");
function homeMarker(s, layer, label) {
  return L.marker([s.lat, s.lon], { icon: homeIcon(), zIndexOffset: 1000, title: label })
    .bindTooltip(label, { direction: "top", offset: [0, -32], className: "home-tip" }).addTo(layer);
}
const pinIcon = (e) => L.divIcon({
  className: "",
  html: `<div class="ev-pin${explore.liked.has(e.id) ? " liked" : ""}${explore.sel === e.id ? " sel" : ""}"><span>${PIN[e.main_interest || (e.interests || [])[0]] || "📍"}</span></div>`,
  iconSize: [34, 34], iconAnchor: [17, 34],
});

async function renderExplore() {
  const el = $("#explore-map");
  if (!window.L) { el.textContent = t("mapUnavailable"); return; }
  if (!explore.map) {
    explore.map = L.map(el).setView([54.372, 18.638], 12);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(explore.map);
  }
  const status = $("#explore-status");
  status.textContent = "…";
  const request = ++explore.request;
  const isCurrent = () => request === explore.request && !$("#view-explore").hidden;
  const q = `/api/events?days=1&offset=${explore.offset}${state.sid ? `&sid=${state.sid}` : ""}`;
  const [r, sess] = await Promise.all([
    api(q).catch((error) => {
      if (isCurrent()) status.textContent = t("exploreLoadError");
      console.error(error);
      return null;
    }),
    state.sid ? api(`/api/session/${state.sid}`).catch(() => null) : null,
  ]);
  if (!r || !isCurrent()) return;
  explore.events = r.events;
  explore.liked = new Set(sess ? sess.liked : []);
  drawExplore();
  const missing = r.count - r.with_location;
  status.textContent = [fill("exploreStatus", r.with_location), missing ? fill("exploreNoLoc", missing) : "", t("exploreHint")].filter(Boolean).join(" · ");
}

function drawExplore() {
  const m = explore.map;
  if (explore.layer) explore.layer.remove();
  explore.layer = (L.markerClusterGroup ? L.markerClusterGroup({ showCoverageOnHover: false, maxClusterRadius: 45 }) : L.layerGroup()).addTo(m);
  explore.markers.clear();
  const pts = [];
  const s = state.profile.start;
  if (explore.home) explore.home.remove(); // poza klastrami – start zawsze widoczny, bez duplikatów po odświeżeniu
  explore.home = s.lat ? homeMarker(s, m, `${t("start")}: ${esc(s.name)}`) : null;
  explore.events.filter((e) => e.lat != null).forEach((e) => {
    const mk = L.marker([e.lat, e.lon], { icon: pinIcon(e), title: e.title, keyboard: true })
      .bindTooltip(esc(e.title), { direction: "top", offset: [0, -30] })
      .on("click", () => openDetail(e.id));
    mk.addTo(explore.layer);
    explore.markers.set(e.id, mk);
    pts.push([e.lat, e.lon]);
  });
  setTimeout(() => { m.invalidateSize(); if (pts.length) m.fitBounds(pts, { padding: [30, 30], maxZoom: 14 }); }, 50);
}

function refreshPin(id) {
  const e = explore.events.find((x) => x.id === id), mk = explore.markers.get(id);
  if (e && mk) mk.setIcon(pinIcon(e));
}

function openDetail(id) {
  const e = explore.events.find((x) => x.id === id);
  if (!e) return;
  const prev = explore.sel;
  explore.sel = id;
  if (prev) refreshPin(prev);
  refreshPin(id);
  const liked = explore.liked.has(id);
  const box = $("#explore-detail");
  box.innerHTML = `<article class="item">
      ${e.image_url ? `<img class="img" alt="" decoding="async">` : ""}
      <h3>${esc(e.title)}</h3>
      ${facts(e, { showVisit: true })}
      ${e.description ? `<p class="desc">${esc(e.description.slice(0, 260))}${e.description.length > 260 ? "…" : ""}</p>` : ""}
      <div class="detail-actions">
        <button type="button" class="btn big yes" id="d-like" ${liked ? "disabled" : ""}>${liked ? "✓ " + t("addedLiked") : "♥ " + t("addLiked")}</button>
        <button type="button" class="btn ghost" id="d-close">${t("close")}</button>
      </div>
    </article>`;
  loadEventImage(box.querySelector("img.img"), e.image_url);
  box.hidden = false;
  box.scrollIntoView({ behavior: "smooth", block: "start" });
  $("#d-close").addEventListener("click", () => { box.hidden = true; explore.sel = null; refreshPin(id); });
  $("#d-like").addEventListener("click", async (ev) => {
    const b = ev.currentTarget;
    b.disabled = true;
    try {
      if (!state.sid) await saveSession();
      const r = await api(`/api/session/${state.sid}/swipe`, {
        method: "POST", body: { event_id: id, liked: true, visit_date: e.visit_date || null },
      });
      likedChanged(r.liked_count);
      announceVisit(e, r.visit_date);
      showConflictToast(e, r);
      explore.liked.add(id);
      b.textContent = "✓ " + t("addedLiked");
      $("#tabbar").hidden = false;
      syncLayout();
      refreshPin(id);
    } catch (error) { b.disabled = false; onError(error); }
  });
}

// ---------- profil ----------
function profileRows() {
  const p = state.profile, w = p.when, n = p.needs;
  const slot = { now: "slotNow", afternoon: "slotAfternoon", evening: "slotEvening", all: "slotAll" }[w.slot];
  const dayTxt = w.day === "week" ? "📅 " + t("wholeWeek") : w.day === "tomorrow" ? t("tomorrow") : /^d[2-6]$/.test(w.day || "") ? dayLabel(dayOffset(w.day)) : t("today");
  const when = `${dayTxt}, ${slot ? t(slot) : `${esc(w.from || "")}–${esc(w.to || "")}`}`;
  const tags = (arr) => arr.length ? `<span class="tags">${arr.map((x) => `<span>${esc(x)}</span>`).join("")}</span>` : null;
  const needs = [n.mobility === "cane" && t("cane"), n.mobility === "wheelchair" && t("wheelchair"), n.step_free && t("stepFree"), n.no_transfers && t("noTransfers"), n.kids && t("kids"), n.senior && t("seniorNeed")].filter(Boolean);
  const budget = p.budget == null ? t("noLimit") : p.budget === 0 ? "0 zł" : `${t("upTo")} ${p.budget} zł`;
  const gender = { f: "genderF", m: "genderM", o: "genderO" }[p.gender];
  const about = [p.age ? t("ageYears").replace("{n}", p.age) : null, gender ? t(gender) : null].filter(Boolean);
  return [
    ["🕒", "pWhen", 0, when],
    ["📍", "pStart", 1, p.start.name ? esc(p.start.name) : `<span class="nodata">${t("notGiven")}</span>`],
    ["❤️", "pInterests", 2, tags(p.interests.map((k) => t("int_" + k))) || t("anything")],
    ["💰", "pBudget", 3, `${budget} · ${t((PRICE_PREFS.find(([v]) => v === (p.price_pref || "any")) || PRICE_PREFS[0])[1])}${p.discounts.length ? tags(p.discounts.map((k) => t(k))) : ""}`],
    ["♿", "pNeeds", 4, tags(needs) || t("none")],
    ["👤", "pAbout", 4, about.length ? esc(about.join(" · ")) : `<span class="nodata">${t("notGiven")}</span>`],
  ];
}

async function renderProfile(fresh = false) {
  const body = $("#profile-body");
  if (!state.sid) {
    body.innerHTML = `<div class="empty"><div class="avatar" aria-hidden="true">🙂</div><p>${t("noProfile")}</p>
      <button type="button" class="btn primary" id="p-create">${t("createProfile")}</button></div>`;
    $("#p-create").addEventListener("click", () => show("survey"));
    return;
  }
  const events = await refreshLiked(fresh);
  if ($("#view-profile").hidden) return;
  body.innerHTML = `
    <div class="profile-card">
      <div class="avatar" aria-hidden="true">🙂</div>
      <div><h1>${t("profileTitle")}</h1><p class="hint">${t("profileLocal")}</p></div>
    </div>
    <ul class="prof-rows">
      ${profileRows().map(([ico, key, step, val]) => `<li>
        <span class="ico" aria-hidden="true">${ico}</span>
        <div><b>${t(key)}</b><div class="val">${val}</div></div>
        <button type="button" class="btn ghost small" data-step="${step}" aria-label="${t("edit")}: ${t(key)}">${t("edit")}</button>
      </li>`).join("")}
    </ul>
    <h2 class="sec">♥ ${t("myPicks")} <span class="count">${events.length}</span></h2>
    ${events.length ? `<ul class="picks">${events.map((e) => `<li>
        <div><b>${esc(e.title)}</b><div class="est">${flexibleVisit(e) ? esc(visitWhen(e)) : fmtWhen(e)}${e.venue_name ? " · " + esc(e.venue_name) : ""}</div>
          <a href="${esc(e.source_url)}" target="_blank" rel="noopener">${t("openSource")}</a></div>
        <button type="button" class="btn ghost small" data-unlike="${esc(e.id)}">${t("unpick")}</button>
      </li>`).join("")}</ul>
      <button type="button" class="btn primary wide" id="p-plan">🗓 ${t("goPlan")}</button>`
    : `<p class="empty">${t("noPicks")}</p>`}`;
  body.querySelectorAll("[data-step]").forEach((b) => b.addEventListener("click", () => editProfile(Number(b.dataset.step))));
  body.querySelectorAll("[data-unlike]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    const result = await api(`/api/session/${state.sid}/swipe`, { method: "POST", body: { event_id: b.dataset.unlike, liked: false } }).catch(onError);
    if (result) likedChanged(result.liked_count);
    renderProfile().catch(onError);
  }));
  const plan = $("#p-plan");
  if (plan) plan.addEventListener("click", () => show("plan"));
}

// ---------- nawigacja ----------
const VIEWS = ["welcome", "survey", "swipe", "explore", "liked", "plan", "profile"];
// Rzeczywista wysokość paska górnego i dolnego menu (zależy od szerokości ekranu i trybu „Duży tekst”),
// żeby talia kart z przyciskami „Nie / Chcę” zawsze mieściła się na ekranie.
function syncLayout() {
  const root = document.documentElement.style;
  const bar = $("#tabbar");
  const side = !bar.hidden && matchMedia("(min-width: 900px)").matches;
  document.body.classList.toggle("has-side", side);
  root.setProperty("--top-h", `${$(".topbar").offsetHeight}px`);
  root.setProperty("--tab-h", `${bar.hidden || side ? 0 : bar.offsetHeight}px`);
}
if ("ResizeObserver" in window) new ResizeObserver(syncLayout).observe(document.body);
addEventListener("resize", syncLayout);

function show(view, { day = null } = {}) {
  if (view === "swipe") window.scrollTo(0, 0);
  VIEWS.forEach((v) => { $(`#view-${v}`).hidden = v !== view; });
  $("#tabbar").hidden = view === "welcome" || (!state.sid && (view === "survey" || view === "explore"));
  document.body.classList.toggle("on-welcome", view === "welcome");
  document.body.dataset.view = view;
  syncLayout();
  document.querySelectorAll(".tab").forEach((b) => {
    const active = b.dataset.view === view;
    b.classList.toggle("active", active);
    if (active) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  renderSavedPreview();
  if (view === "welcome") renderWelcome();
  if (view === "explore") {
    renderExploreDays();
    renderExplore().catch(onError);
  }
  if (view === "survey") { state.step = 0; state.editing = false; renderSurvey(); }
  if (view === "profile") {
    renderProfile().catch(onError);
    $("#restart-box").hidden = !state.sid;
    $("#restart-status").textContent = "";
  }
  if (view === "swipe") {
    loadCards().catch(onError);
    refreshLiked().catch(onError);
  }
  if (view === "liked") {
    likedDay = day;
    if (day !== null) setLikedMode("list");
    renderLikedFilter();
    renderLiked().catch(onError);
  }
  if (view === "plan") renderPlan().catch(onError);
  window.scrollTo(0, 0);
  if (view === "welcome") syncWelcomeScroll();
}

function syncWelcomeScroll() {
  document.body.classList.toggle("scrolled", window.scrollY > 40);
  const cue = $("#scroll-cue"), hideCue = window.scrollY > 0;
  if (cue.hidden !== hideCue) cue.hidden = hideCue;
  if (document.body.dataset.view !== "welcome" || welcomeFx.queued) return;
  welcomeFx.queued = true;
  requestAnimationFrame(welcomeFrame); // najwyżej raz na klatkę
}

// Przejście ekran 1 -> ekran 2: tylko transform i opacity (kompozytor GPU, bez przeliczania stylów całej strony).
const welcomeFx = { queued: false, last: -1, els: null, reduce: matchMedia("(prefers-reduced-motion: reduce)") };
function welcomeFrame() {
  welcomeFx.queued = false;
  const h = welcomeFx.h || (welcomeFx.h = $(".hero")?.offsetHeight || innerHeight);
  const p = Math.min(1, Math.max(0, window.scrollY / h));
  // przyciski ekranu 2 wjeżdżają po kolei za każdym razem, gdy na niego wchodzimy
  $("#welcome-choose").classList.toggle("in", p > 0.55);
  $("#view-welcome").classList.toggle("on2", p > 0.5); // ekran 1 niewidoczny -> zatrzymaj jego animacje
  if (welcomeFx.panChecked !== innerHeight) { // ekran 2 wyższy niż okno (np. duży tekst) -> pozwól przewijać palcem
    welcomeFx.panChecked = innerHeight;
    const ch = $("#welcome-choose");
    ch.classList.toggle("can-pan", ch.querySelector(".choose-inner").offsetHeight > innerHeight + 4);
  }
  if (welcomeFx.reduce.matches || Math.abs(p - welcomeFx.last) < 0.002) return;
  welcomeFx.last = p;
  const e = welcomeFx.els || (welcomeFx.els = {
    slides: $(".hero .slides"), content: $(".hero-content"), cue: $("#scroll-cue"), credit: $(".hero .credit"),
    bg: $(".choose-bg"), inner: $(".choose-inner"),
  });
  e.slides.style.transform = `translate3d(0, ${(p * 30).toFixed(2)}%, 0) scale(${(1 + p * 0.08).toFixed(4)})`;
  e.content.style.transform = `translate3d(0, ${(-p * 90).toFixed(1)}px, 0) scale(${(1 - p * 0.06).toFixed(4)})`;
  e.content.style.opacity = Math.max(0, 1 - p * 1.8).toFixed(3);
  if (e.cue) e.cue.style.opacity = Math.max(0, 1 - p * 3).toFixed(3);
  if (e.credit) e.credit.style.opacity = Math.max(0, 1 - p * 3).toFixed(3);
  e.bg.style.transform = `translate3d(0, ${(-(1 - p) * 14).toFixed(2)}%, 0)`;
  e.inner.style.transform = `translate3d(0, ${((1 - p) * 70).toFixed(1)}px, 0)`;
  e.inner.style.opacity = Math.min(1, Math.max(0, p * 1.6 - 0.3)).toFixed(3);
}
addEventListener("resize", () => { welcomeFx.h = 0; welcomeFx.last = -1; welcomeFx.panChecked = 0; });

function onError(err) {
  console.error(err);
  if (String(err).startsWith("Error: 404")) {
    state.sid = null;
    setLikedCount(0);
    persist();
    show("survey");
  }
}

function applyLang(requested) {
  setLang(requested);
  const lang = getLang();
  state.profile.lang = lang;
  $("#lang").value = lang;
  applyStatic();
  renderSavedPreview();
  persist();
}

async function init() {
  applyLang(state.profile.lang || "pl");
  const big = !!state.profile.simple_mode;
  document.body.classList.toggle("big", big);
  $("#toggle-big").setAttribute("aria-pressed", String(big));

  state.meta = await api("/api/meta");
  $("#foot").innerHTML = `${t("data")}: ${state.meta.sources.map(esc).join(", ")} · ${state.meta.events} · ${esc((state.meta.generated_at || "").slice(0, 16).replace("T", " "))}`;
  $("#welcome-foot").innerHTML = $("#foot").innerHTML; // na ekranie 2 strony głównej (stopka strony jest tam ukryta)

  const next = $("#btn-next");
  next.addEventListener("click", async () => {
    if (state.editing) {
      next.disabled = true;
      const err = stepError();
      if (err) { showStepError(err); next.disabled = false; return; }
      try { await saveSession(); state.editing = false; show(state.editBack || "profile"); state.editBack = null; }
      catch (error) { onError(error); }
      finally { next.disabled = false; }
      return;
    }
    const err = stepError();
    if (err) { showStepError(err); return; }
    if (state.step < STEPS.length - 1) { state.step++; renderSurvey(); }
    else {
      next.disabled = true;
      try { await finishSurvey(); }
      catch (error) { onError(error); }
      finally { next.disabled = false; }
    }
  });
  $("#price-seg").addEventListener("click", async (ev) => {
    const b = ev.target.closest("[data-pp]");
    if (!b || b.dataset.pp === (state.profile.price_pref || "any")) return;
    state.profile.price_pref = b.dataset.pp;
    persist();
    renderPriceSeg();
    try { await saveSession(); await loadCards(); } catch (error) { onError(error); }
  });
  $("#btn-skip").addEventListener("click", () => finishSurvey().catch(onError));
  $("#btn-back").addEventListener("click", () => { if (state.step > 0) { state.step--; renderSurvey(); } });
  $("#btn-yes").addEventListener("click", () => decide(true));
  $("#btn-no").addEventListener("click", () => decide(false));
  document.addEventListener("keydown", (e) => {
    if ($("#view-swipe").hidden || e.target.closest?.("#tabbar") || document.querySelector("dialog[open]")) return;
    if ((e.key === "ArrowUp" || (e.key === "Enter" && e.target.classList?.contains("card"))) && state.cards[0]) { e.preventDefault(); openSheet(state.cards[0]); return; }
    if (e.key === "ArrowRight") decide(true);
    if (e.key === "ArrowLeft") decide(false);
    if (e.key === "Backspace" || (e.key.toLowerCase() === "z" && (e.ctrlKey || e.metaKey))) { e.preventDefault(); undoSwipe().catch(onError); }
  });
  $("#btn-undo").addEventListener("click", () => undoSwipe().catch(onError));
  $("#btn-restart").addEventListener("click", () => restart().catch(onError));
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));
  $("#go-home").addEventListener("click", () => show("welcome"));
  // szybka zmiana planu bez wchodzenia w Profil (📅 kiedy · 📍 skąd · 💰 budżet) – po „Zapisz” wracamy tu
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-qedit]");
    if (b) editProfile(Number(b.dataset.qedit), document.body.dataset.view || "swipe");
  });
  const toChoose = () => pageTo($(".hero").offsetHeight); // pageTo – niżej (wywoływane dopiero po kliknięciu)
  $("#hero-go").addEventListener("click", toChoose);
  // Dwa ekrany strony głównej: małe przewinięcie / przesunięcie palcem / ↓ przenosi na ekran 2, w górę – na ekran 1.
  const welcomeOn = () => document.body.dataset.view === "welcome";
  const heroH = () => $(".hero").offsetHeight;
  let paging = false;
  // płynne przewinięcie z łagodnym startem i hamowaniem (zamiast szybkiego „smooth” przeglądarki)
  const ease = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
  let anim = 0;
  const pageTo = (top) => {
    cancelAnimationFrame(anim);
    const from = window.scrollY, dist = top - from;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || Math.abs(dist) < 2) { window.scrollTo(0, top); return; }
    paging = true;
    const dur = Math.min(1100, 650 + Math.abs(dist) * 0.35), t0 = performance.now();
    const step = (now) => {
      const k = Math.min(1, (now - t0) / dur);
      window.scrollTo(0, from + dist * ease(k));
      if (k < 1) anim = requestAnimationFrame(step);
      else paging = false;
    };
    anim = requestAnimationFrame(step);
  };
  const flip = (dir, ev) => {
    if (!welcomeOn() || document.querySelector("dialog[open], .voice-overlay:not([hidden])")) return;
    const y = window.scrollY, h = heroH();
    if (dir > 0 && y < h - 4) { ev?.preventDefault(); if (!paging) pageTo(h); }          // ekran 1 -> 2
    else if (dir < 0 && y > 4 && y <= h + 4) { ev?.preventDefault(); if (!paging) pageTo(0); } // góra ekranu 2 -> 1
  };
  addEventListener("wheel", (ev) => { if (Math.abs(ev.deltaY) >= 4 && !ev.ctrlKey) flip(Math.sign(ev.deltaY), ev); }, { passive: false });
  // Dotyk: na ekranach startowych palec NIE przewija strony natywnie (CSS touch-action: pinch-zoom) – natywne
  // przewijanie idzie innym wątkiem niż efekty i rozjeżdżało się z nimi. Krótkie przesunięcie (~30 px) od razu
  // uruchamia to samo płynne przejście co przycisk. Nasłuchiwanie pasywne – nie spowalnia przewijania gdzie indziej.
  let touchY = null;
  addEventListener("touchstart", (ev) => { touchY = welcomeOn() && ev.touches.length === 1 ? ev.touches[0].clientY : null; }, { passive: true });
  addEventListener("touchmove", (ev) => {
    if (touchY == null || paging || !welcomeOn() || ev.touches.length !== 1) return;
    if (ev.target.closest?.(".welcome-choose.can-pan")) return; // ekran 2 wyższy niż telefon – zwykłe przewijanie
    const dy = touchY - ev.touches[0].clientY;
    if (Math.abs(dy) > 30) { touchY = null; flip(Math.sign(dy)); }
  }, { passive: true });
  addEventListener("touchend", () => { touchY = null; }, { passive: true });
  addEventListener("keydown", (ev) => {
    if (!welcomeOn() || /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) return;
    if (["ArrowDown", "PageDown"].includes(ev.key)) flip(1, ev);
    if (["ArrowUp", "PageUp"].includes(ev.key)) flip(-1, ev);
  });
  $("#scroll-up").addEventListener("click", () => pageTo(0));
  $("#scroll-cue").addEventListener("click", toChoose);
  addEventListener("scroll", syncWelcomeScroll, { passive: true });
  // Opcje wjeżdżają, gdy użytkownik przewinie do nich.
  const choose = $("#welcome-choose");
  if ("IntersectionObserver" in window) {
    new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting && document.body.dataset.view !== "welcome") choose.classList.add("in"); }), { threshold: 0.25 }).observe(choose);
  } else choose.classList.add("in");
  $("#w-swipe").addEventListener("click", () => show(state.sid ? "swipe" : "survey"));
  $("#w-map").addEventListener("click", () => show("explore"));
  $("#w-cal").addEventListener("click", () => openCalendar().catch(onError));
  $("#w-plan").addEventListener("click", () => show("liked"));
  $("#explore-days").addEventListener("click", (ev) => {
    const b = ev.target.closest(".chip[data-offset]");
    if (!b) return;
    const offset = Number(b.dataset.offset);
    if (offset !== explore.offset) {
      explore.offset = offset;
      document.querySelectorAll("#explore-days .chip").forEach((c) => c.setAttribute("aria-pressed", String(c === b)));
      $("#explore-detail").hidden = true;
      explore.sel = null;
      explore.layer?.clearLayers();
    }
    renderExplore().catch(onError);
  });
  document.querySelectorAll("#view-liked .seg-btn").forEach((b) => b.addEventListener("click", () => {
    setLikedMode(b.dataset.mode);
    if (mode === "map") drawMap();
  }));
  $("#liked-filter").addEventListener("click", (event) => {
    if (!event.target.closest("#liked-all-days")) return;
    likedDay = null;
    renderLikedFilter();
    renderLikedView();
    $(mode === "list" ? "#liked-list" : "#liked-map").focus({ preventScroll: true });
  });
  $("#liked-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-visit-id]");
    const savedEvent = button && state.liked.find((e) => e.id === button.dataset.visitId);
    if (savedEvent) openVisitDate(savedEvent);
  });
  $("#saved-preview").addEventListener("click", (event) => {
    const more = event.target.closest("[data-saved-day]");
    if (more) {
      show("liked", { day: more.dataset.savedDay });
      $("#liked-list").focus({ preventScroll: true });
      return;
    }
    const thumbnail = event.target.closest("[data-saved-id]");
    const savedEvent = thumbnail && state.liked.find((e) => e.id === thumbnail.dataset.savedId);
    if (savedEvent) openSheet(savedEvent, { canSwipe: false });
  });
  $("#saved-preview").addEventListener("error", (event) => {
    if (event.target.tagName === "IMG") event.target.hidden = true;
  }, true);
  $("#lang").addEventListener("change", (e) => {
    applyLang(e.target.value);
    const visible = VIEWS.find((v) => !$(`#view-${v}`).hidden);
    if (visible === "welcome") renderWelcome();
    else if (visible === "explore") {
      $("#explore-detail").hidden = true;
      renderExploreDays();
      renderExplore().catch(onError);
    }
    else if (visible === "profile") renderProfile().catch(onError);
    else if (visible === "survey") renderSurvey(); else if (visible === "swipe") renderDeck();
    else if (visible === "plan") renderPlan().catch(onError);
    else if (visible === "liked") { renderLikedFilter(); renderLikedView(); }
  });
  $("#toggle-big").addEventListener("click", () => {
    state.profile.simple_mode = !state.profile.simple_mode;
    document.body.classList.toggle("big", state.profile.simple_mode);
    $("#toggle-big").setAttribute("aria-pressed", String(state.profile.simple_mode));
    syncLayout();
    if (!$("#view-explore").hidden && explore.map) setTimeout(() => explore.map.invalidateSize(), 50);
    persist();
  });

  if (state.sid) {
    refreshLiked().catch(onError);
  }
  show(location.hash === "#mapa" ? "explore" : "welcome");
  initVoice(voiceCtx());
}

// ---------- most dla asystenta głosowego: te same akcje co w UI, więc ekran zmienia się w trakcie rozmowy ----------
function voiceCtx() {
  const dayFromDate = (v) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(v)) return v;
    const off = Math.round((new Date(`${v}T12:00:00`) - new Date(`${isoDay(new Date())}T12:00:00`)) / 864e5);
    return off <= 0 ? "today" : off === 1 ? "tomorrow" : off <= 6 ? `d${off}` : "week";
  };
  return {
    t, api, $, lang: getLang,
    getSid: () => state.sid,
    getProfile: () => state.profile,
    async ensureSession() { if (!state.sid) { await saveSession(); $("#tabbar").hidden = false; } },
    show, esc, shortWhen, shortPrice, openSheet, openCalendar, gcalLink, loadEventImage, homeIcon, eventIcon, numIcon,
    cardFor: (id) => state.cards.find((c) => c.id === id) || null,
    // wydarzenie, o którym mówi agent, wskakuje na wierzch talii (jeśli jest w kartach)
    focusCard(id) {
      const i = state.cards.findIndex((c) => c.id === id);
      if (i > 0) { state.cards.unshift(...state.cards.splice(i, 1)); if (!$("#view-swipe").hidden) renderDeck(true); }
      return i >= 0;
    },
    async updateProfile(patch) {
      const p = state.profile;
      if (patch.interests) p.interests = patch.interests.filter((k) => (state.meta.interests || []).includes(k));
      if ("budget" in patch) p.budget = Number.isFinite(patch.budget) ? patch.budget : null;
      if (patch.price_pref && ["any", "free", "paid"].includes(patch.price_pref)) p.price_pref = patch.price_pref;
      if (patch.discounts) p.discounts = patch.discounts.filter((d) => ["student", "kmg", "senior"].includes(d));
      if (patch.when) {
        if (patch.when.day) p.when.day = dayFromDate(patch.when.day);
        if (patch.when.slot && ["now", "afternoon", "evening", "all"].includes(patch.when.slot)) p.when.slot = patch.when.slot;
      }
      if (patch.needs) {
        const n = patch.needs;
        if (n.cane) p.needs.mobility = "cane";
        if (n.wheelchair) p.needs.mobility = "wheelchair";
        ["step_free", "no_transfers", "kids", "senior"].forEach((k) => { if (k in n) p.needs[k] = !!n[k]; });
      }
      let startFound = null;
      if (patch.start) {
        startFound = false;
        const q = String(patch.start).trim().toLowerCase();
        const d = (state.meta.districts || []).find((x) => x.name.toLowerCase() === q) || (state.meta.districts || []).find((x) => x.name.toLowerCase().includes(q));
        if (d) { p.start = { name: d.name, lat: d.lat, lon: d.lon }; startFound = true; }
        else {
          const g = await api(`/api/geocode?q=${encodeURIComponent(patch.start + ", Gdańsk")}`).catch(() => null);
          if (g) { p.start = { name: String(patch.start).trim(), lat: g.lat, lon: g.lon }; startFound = true; }
        }
      }
      persist();
      await saveSession();
      if (!$("#view-swipe").hidden) await loadCards();
      const w = resolveWhen(p.when);
      return { interests: p.interests, budget: p.budget, price_pref: p.price_pref, date: w.date, days: w.days, from: w.from, to: w.to, start: p.start.name, start_found: startFound, needs: p.needs, discounts: p.discounts };
    },
    async like(eventId, liked) {
      const r = await api(`/api/session/${state.sid}/swipe`, { method: "POST", body: { event_id: eventId, liked } });
      $("#liked-count").textContent = r.liked_count;
      const i = state.cards.findIndex((c) => c.id === eventId);
      if (i >= 0) { const [e] = state.cards.splice(i, 1); if (i === 0 && !$("#view-swipe").hidden) { playSwipeFx(e, liked); setTimeout(() => renderDeck(true), 260); } }
      if (liked && r.budget) {
        const b = r.budget;
        toast(`🎙 ♥ ${b.budget != null ? (b.over_by ? `${t("overBy")} ${zl(b.over_by)}` : `${t("left")} ${zl(b.left)}`) : `${t("spentTotal")} ${zl(b.spent)}`}`, b.over_by ? "bad" : "ok", 4000, null, "price");
      }
      return r;
    },
    async showPlan(kind, date) {
      state.planKind = kind;
      if (date) state.planDate = date;
      const p = await api(`/api/session/${state.sid}/plan`, { method: "POST", body: { kind, date: state.planDate || null } });
      show("plan");
      return p;
    },
    async modifyPlan(command) {
      const r = await api(`/api/session/${state.sid}/plan/modify`, { method: "POST", body: { command } });
      if ($("#view-plan").hidden) show("plan"); else renderPlan(r.plan, r.understood ? r.applied.map(appliedText).join(" ") : esc(t("notUnderstood")));
      return r;
    },
  };
}

init().catch((e) => { console.error(e); $("#app").innerHTML = `<p class="empty">${t("serverError")}: ${esc(e.message)}</p>`; });
