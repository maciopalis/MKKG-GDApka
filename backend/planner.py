"""Deterministyczny planer wieczoru / dnia z polubionych wydarzeń.

- Punkty się nie nakładają: wybór to ważone planowanie przedziałów (DP) z uwzględnieniem dojazdu.
- Dojazd między punktami: szacunek z odległości (backend.geo.travel_estimate), oznaczony jako szacunkowy.
- Czas trwania: z pola `end` źródła, a jeśli go brak – szacunek wg kategorii (oznaczony `end_estimated`).
- Przerwy: każda luka >= 20 min jest jawnym punktem planu; dłuższa luka w porze posiłku = „przerwa na posiłek”.
- Budżet: suma cen użytkownika (scoring.price_for – tylko ze źródła); nieznane ceny NIE są zgadywane, tylko liczone osobno.
  Domyślnie planer NIE wyrzuca niczego po cichu przez budżet – zwraca `cost.over_by`, a użytkownik decyduje
  (zmienia budżet albo usuwa punkt). Automatyczne dopasowanie tylko na życzenie (fit_budget, np. polecenie „taniej”).
- Wydarzenia bez godziny w źródle nie trafiają do harmonogramu – lądują w „sprawdź godziny w źródle”.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from backend import scoring, transit, weather
from backend.geo import travel_estimate
from scrapers.base import TZ

# Szacowany czas trwania (min) wg słów kluczowych w kategorii/tytule. Kolejność ma znaczenie.
DURATIONS = [
    (("mecz", "sport"), 120),
    (("koncert", "muzyk", "filharmon", "opera"), 120),
    (("spektakl", "teatr", "kabaret", "stand-up"), 120),
    (("film", "kino", "seans"), 120),
    (("warsztat",), 120),
    (("wystaw", "muzeum", "galeri"), 75),  # przed „spotkania”: kategoria „wystawy, spotkania” to wystawa
    (("wykład", "konferenc", "spotkan", "rozmow"), 90),
    (("jarmark", "targi", "okolicznościowe"), 90),
]
DEFAULT_DURATION = 90
MIN_BREAK = 20
END_TOLERANCE = 30  # o ile szacowany koniec może wyjść poza okno (min)
MEALS = [(13, 0), (18, 30)]


def estimate_duration(e: dict) -> int:
    """Najpierw kategoria ze źródła, dopiero potem tytuł – „Wystawa … Teatr …” to wystawa, nie spektakl (#27)."""
    for text in ((e.get("category") or "").lower(), (e.get("title") or "").lower()):
        if not text:
            continue
        for kws, minutes in DURATIONS:
            if any(k in text for k in kws):
                return minutes
    return DEFAULT_DURATION


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s).astimezone(TZ)


def _fmt(d: datetime) -> str:
    return d.isoformat(timespec="minutes")


def window_for(profile: dict, kind: str) -> tuple[date, datetime, datetime]:
    day, w_start, w_end = scoring._window(profile)
    if kind == "evening":
        evening = w_start.replace(hour=17, minute=0)
        w_start = max(w_start, evening)
    now = datetime.now(TZ)
    if day == now.date() and w_start < now:
        w_start = now.replace(second=0, microsecond=0)
    return day, min(w_start, w_end), w_end


def _travel(a: dict | None, b: dict | None, slow: bool) -> dict | None:
    if not a or not b or a.get("lat") is None or b.get("lat") is None:
        return None
    return travel_estimate(a["lat"], a["lon"], b["lat"], b["lon"], slow_walker=slow)


def _travel_minutes(tr: dict | None) -> int:
    # Brak współrzędnych -> zakładamy ostrożnie 30 min i oznaczamy w planie jako nieznane.
    return tr["minutes"] if tr else 30


def build_plan(events: list[dict], profile: dict, prefs: dict, kind: str = "day",
               exclude_ids: set[str] | None = None, extra_pool: list[dict] | None = None,
               fit_budget: bool = False, summary_only: bool = False,
               pinned_ids: set[str] | None = None, rain_mode: bool = False) -> dict:
    """events = polubione; extra_pool = nieoglądane wydarzenia, z których podpowiadamy wypełnienie luk.
    pinned_ids = wydarzenia wybrane przez użytkownika „zamiast” innych – mają pierwszeństwo, jeśli się mieszczą.
    rain_mode = plan na deszcz (C4): punkty nie pod dachem dostają zamienniki pod dachem."""
    exclude_ids = exclude_ids or set()
    pinned_ids = pinned_ids or set()
    needs = profile.get("needs") or {}
    slow = needs.get("mobility") in ("cane", "wheelchair")
    buffer_min = 15 if slow else 10
    day, w_start, w_end = window_for(profile, kind)
    home = profile.get("start") or {}
    home_pt = {"lat": home.get("lat"), "lon": home.get("lon"), "name": home.get("name")}
    w_day = weather.get_day(day.isoformat(), home_pt.get("lat"), home_pt.get("lon"))
    unscheduled: list[dict] = []
    cands: list[dict] = []
    for e in events:
        if e["id"] in exclude_ids:
            continue
        if not scoring.occurs_on(e, day):
            unscheduled.append({"event": e, "reason": "other_day"})
            continue
        if not e.get("start"):
            unscheduled.append({"event": e, "reason": "no_time"})
            continue
        st = _dt(e["start"])
        if e.get("end"):
            en, est = _dt(e["end"]), False
        else:
            en, est = st + timedelta(minutes=estimate_duration(e)), True
        tr_home = _travel(home_pt, e, slow)
        arrive_by = st - timedelta(minutes=buffer_min)
        if st > w_end - timedelta(minutes=30) or st < w_start:
            unscheduled.append({"event": e, "reason": "outside_window"})
            continue
        # Koniec po oknie (#8): nie przycinamy go po cichu. Znany koniec musi się zmieścić;
        # szacowany może wyjść najwyżej END_TOLERANCE min (to tylko szacunek).
        if en > w_end + timedelta(minutes=0 if not est else END_TOLERANCE):
            unscheduled.append({"event": e, "reason": "ends_too_late", "ends_at": _fmt(en)})
            continue
        if arrive_by - timedelta(minutes=_travel_minutes(tr_home)) < w_start:
            unscheduled.append({"event": e, "reason": "too_early"})
            continue
        max_travel = profile.get("max_travel_min")
        if max_travel is not None and _travel_minutes(tr_home) > max_travel:
            unscheduled.append({"event": e, "reason": "too_far"})
            continue
        if profile.get("free_only") and not e.get("is_free"):
            unscheduled.append({"event": e, "reason": "not_free"})
            continue
        sc = scoring.score(e, profile, prefs)
        value = 10.0 + (sc[0] if sc else 0.0)  # polubione = wysoka wartość bazowa
        if e.get("multi_slot"):
            value -= 3.0  # to samo miejsce w kilku godzinach tego dnia (np. park 5:00 i 20:00) – łatwiej przyjść kiedy indziej
        if e["id"] in pinned_ids:
            value += 100.0  # wybór użytkownika z „Zamiast tego możesz” wygrywa z automatem
        cands.append({"e": e, "start": st, "end": en, "est": est,
                      "value": value, "price": scoring.price_for(e, profile)["amount"]})

    cands.sort(key=lambda c: c["start"])

    def feasible(prev: dict, nxt: dict) -> bool:
        tr = _travel(prev["e"], nxt["e"], slow)
        return prev["end"] + timedelta(minutes=_travel_minutes(tr) + buffer_min) <= nxt["start"]

    def solve(items: list[dict]) -> list[dict]:
        """Maksymalna wartość zbioru niekolidujących punktów (DP po czasie startu)."""
        n = len(items)
        best = [0.0] * n
        prev_idx = [-1] * n
        for i in range(n):
            best[i] = items[i]["value"]
            for j in range(i):
                if feasible(items[j], items[i]) and best[j] + items[i]["value"] > best[i]:
                    best[i], prev_idx[i] = best[j] + items[i]["value"], j
        if not n:
            return []
        i = max(range(n), key=lambda k: best[k])
        chain = []
        while i != -1:
            chain.append(items[i])
            i = prev_idx[i]
        return chain[::-1]

    budget = profile.get("budget")
    pool = list(cands)
    chosen = solve(pool)
    dropped_budget: list[dict] = []
    while fit_budget and budget is not None and sum(c["price"] or 0 for c in chosen) > budget:
        # Usuń najdroższy punkt (przy remisie: o najniższej wartości) i ułóż plan od nowa.
        worst = max((c for c in chosen if c["price"]), key=lambda c: (c["price"], -c["value"]))
        pool.remove(worst)
        dropped_budget.append(worst)
        chosen = solve(pool)

    chosen_ids = {c["e"]["id"] for c in chosen}
    for c in cands:
        if c["e"]["id"] in chosen_ids:
            continue
        reason = "over_budget" if c in dropped_budget else "conflict"
        conflict_with = conflict_with_id = None
        if reason == "conflict":
            for ch in chosen:
                if not (feasible(ch, c) or feasible(c, ch)):
                    conflict_with, conflict_with_id = ch["e"]["title"], ch["e"]["id"]
                    break
        unscheduled.append({"event": c["e"], "reason": reason, "conflict_with": conflict_with,
                            "conflict_with_id": conflict_with_id})

    if summary_only:  # przegląd tygodnia: bez rozkładów jazdy i podpowiedzi (szybko)
        known = [c["price"] for c in chosen if c["price"] is not None]
        return {"date": day.isoformat(), "event_count": len(chosen),
                "weather": w_day.get("summary") if w_day.get("available") else None,
                "events": [{"id": c["e"]["id"], "title": c["e"]["title"], "start": _fmt(c["start"]),
                            "price": c["price"]} for c in chosen],
                "cost": {"total_known": sum(known), "unknown_count": sum(1 for c in chosen if c["price"] is None)}}

    # ----- harmonogram z dojazdami i przerwami -----
    # Wybór punktów (DP wyżej) liczy na szacunkach – jest szybki i stabilny. Gotowy harmonogram
    # dostaje prawdziwe odjazdy z rozkładu ZTM, gdy jest wczytany (#8, etap B).
    items: list[dict] = []
    pos = home_pt
    clock = None
    for idx, c in enumerate(chosen):
        e = c["e"]
        arrive_by = c["start"] - timedelta(minutes=buffer_min)
        leg = _leg(pos, e, depart_after=clock or w_start, arrive_by=arrive_by, profile=profile, slow=slow)
        depart = _dt(leg["depart"])
        if clock is not None:
            gap = int((depart - clock).total_seconds() // 60)
            if gap >= MIN_BREAK:
                items.append(_break(clock, depart, gap))
        items.append({"type": "travel", "from": pos.get("name") or pos.get("venue_name") or pos.get("title"),
                      "to": e.get("venue_name") or e.get("title"), **leg})

        a = scoring.annotate(e, profile)
        w_ev = a.get("weather")
        needs_plan_b = bool((rain_mode or (w_ev and w_ev.get("is_rain"))) and e.get("indoor") is not True)
        plan_b = (
            _plan_b_for(idx, chosen, (extra_pool or []) + [u["event"] for u in unscheduled],
                        profile, prefs, home_pt, day, w_start, w_end, slow, buffer_min,
                        exclude_ids | chosen_ids)
            if needs_plan_b else []
        )
        items.append({
            "type": "event", "event": a, "start": _fmt(c["start"]), "end": _fmt(c["end"]),
            "end_estimated": c["est"], "weather": w_ev,
            "needs_plan_b": needs_plan_b, "plan_b": plan_b,
        })
        
        pos = {**e, "name": e.get("venue_name") or e.get("title")}
        clock = c["end"]

    if chosen and home_pt.get("lat") is not None:
        leg = _leg(pos, home_pt, depart_after=clock, arrive_by=None, profile=profile, slow=slow)
        items.append({"type": "travel", "from": pos.get("name"), "to": home_pt.get("name"), "home": True, **leg})

    suggestions = _gap_suggestions(chosen, extra_pool or [], profile, prefs, home_pt, day, w_start, w_end,
                                   slow, buffer_min, exclude_ids, rain_mode=rain_mode)

    known = [c["price"] for c in chosen if c["price"] is not None]
    unknown_cost = sum(1 for c in chosen if c["price"] is None)
    total = sum(known)
    return {
        "kind": kind,
        "date": day.isoformat(),
        "window": {"from": _fmt(w_start), "to": _fmt(w_end)},
        "items": items,
        "event_count": len(chosen),
        "unscheduled": [{"event": scoring.annotate(u["event"], profile), "reason": u["reason"],
                         "conflict_with": u.get("conflict_with"), "conflict_with_id": u.get("conflict_with_id"),
                         "ends_at": u.get("ends_at")}
                        for u in unscheduled],
        "suggestions": suggestions,
        "weather": w_day,
        "rain_mode": rain_mode,
        "cost": {"total_known": total, "unknown_count": unknown_cost, "budget": budget,
                 "over_by": round(total - budget, 2) if budget is not None and total > budget else 0,
                 # False = znane ceny już przekraczają budżet; None = nie wiadomo (brak budżetu albo brak cen w źródle)
                 "within_budget": None if budget is None else (False if total > budget else (None if unknown_cost else True))},
        "assumptions": {"buffer_min": buffer_min, "travel": "szacunek z odległości",
                        "duration": "z godziny końca w źródle lub szacunek wg kategorii"},
    }


def map_url(a: dict, b: dict) -> str:
    """Link do trasy komunikacją w Mapach Google (start i cel jako współrzędne, bez danych osobowych)."""
    return ("https://www.google.com/maps/dir/?api=1"
            f"&origin={a['lat']:.5f},{a['lon']:.5f}&destination={b['lat']:.5f},{b['lon']:.5f}&travelmode=transit")


def _leg(a: dict, b: dict, *, depart_after: datetime, arrive_by: datetime | None, profile: dict, slow: bool) -> dict:
    """Dojazd a -> b: rozkład ZTM, jeśli się opłaca i jest dostępny; inaczej szacunek z odległości.

    arrive_by: trzeba być na miejscu o tej godzinie (dojazd na wydarzenie).
    arrive_by=None: wychodzimy o depart_after (powrót do domu).
    """
    est = _travel(a, b, slow)
    tmin = _travel_minutes(est)
    if arrive_by is not None:
        dep_est = arrive_by - timedelta(minutes=tmin)
        arr_est = arrive_by
    else:
        dep_est, arr_est = depart_after, depart_after + timedelta(minutes=tmin)
    leg = {"depart": _fmt(dep_est), "arrive": _fmt(arr_est), "minutes": tmin,
           "mode": est["mode"] if est else None, "km": est["km"] if est else None,
           "estimated": True, "unknown": est is None, "transit": None, "transit_status": None}
    if est is None or est["mode"] == "pieszo":
        return leg
    needs = profile.get("needs") or {}
    no_transfers = bool(needs.get("no_transfers"))
    kw = dict(depart_after=depart_after, arrive_by=arrive_by, slow=slow)
    it = transit.find(a["lat"], a["lon"], b["lat"], b["lon"], max_transfers=0 if no_transfers else 1, **kw)
    needs_transfer = False
    if it is None and no_transfers:
        it = transit.find(a["lat"], a["lon"], b["lat"], b["lon"], max_transfers=1, **kw)
        needs_transfer = it is not None
    if it is None:
        day = depart_after.astimezone(TZ).date().isoformat()
        leg["transit_status"] = "loading" if day in transit.status()["loading"] else "no_connection"
        leg["map_url"] = map_url(a, b)  # #41: bez rozkładu – link do wyszukiwarki połączeń
        return leg
    walk_min = round(est["km"] / (3.0 if slow else 4.5) * 60)
    if walk_min <= it["minutes"]:  # pieszo szybciej niż komunikacją
        leg.update(mode="pieszo", minutes=walk_min)
        if arrive_by is not None:
            leg["depart"] = _fmt(arrive_by - timedelta(minutes=walk_min))
        else:
            leg["arrive"] = _fmt(depart_after + timedelta(minutes=walk_min))
        return leg
    leg.update(depart=it["depart"], arrive=it["arrive"], minutes=it["minutes"], mode="komunikacja",
               estimated=False, transit=it, transit_status="ok", needs_transfer=needs_transfer)
    return leg


def _break(start: datetime, end: datetime, minutes: int) -> dict:
    meal = False
    for h, m in MEALS:
        t = start.replace(hour=h, minute=m)
        if start <= t <= end and minutes >= 45:
            meal = True
    return {"type": "break", "start": _fmt(start), "end": _fmt(end), "minutes": minutes, "meal": meal}


def _gap_suggestions(chosen, pool, profile, prefs, home_pt, day, w_start, w_end, slow, buffer_min,
                     exclude_ids, per_gap: int = 2, min_gap: int = 75, rain_mode: bool = False) -> list[dict]:
    """Dla każdej luki >= min_gap min: najlepiej ocenione nieoglądane wydarzenia, które się w niej zmieszczą."""
    budget = profile.get("budget")
    spent = sum(c["price"] or 0 for c in chosen)
    # Luka = (punkt poprzedni, czas wolny od, punkt następny, czas, do którego trzeba wyjść)
    bounds = [(home_pt, w_start)] + [(c["e"], c["end"]) for c in chosen]
    nexts = [(c["e"], c["start"]) for c in chosen] + [(home_pt, w_end)]
    out, used = [], set()
    for (prev, free_from), (nxt, busy_from) in zip(bounds, nexts):
        if (busy_from - free_from).total_seconds() / 60 < min_gap:
            continue
        found = []
        for e in pool:
            if e["id"] in exclude_ids or e["id"] in used or not e.get("start") or not scoring.occurs_on(e, day):
                continue
            sc = scoring.score(e, profile, prefs)
            if sc is None:
                continue
            if profile.get("free_only") and not e.get("is_free"):
                continue
            if not scoring.price_pref_ok(e, profile):  # podpowiedzi w luki też wg „za darmo / płatne”
                continue
            if rain_mode and e.get("indoor") is not True:
                continue
            limit = profile.get("max_travel_min")
            if limit is not None and _travel_minutes(_travel(home_pt, e, slow)) > limit:
                continue
            if budget is not None and (scoring.price_for(e, profile)["amount"] or 0) + spent > budget:
                continue
            st = _dt(e["start"])
            en = _dt(e["end"]) if e.get("end") else st + timedelta(minutes=estimate_duration(e))
            t_in = _travel_minutes(_travel(prev, e, slow))
            t_out = _travel_minutes(_travel(e, nxt, slow)) if nxt is not home_pt else 0
            if free_from + timedelta(minutes=t_in + buffer_min) > st:
                continue
            if en + timedelta(minutes=t_out + (buffer_min if nxt is not home_pt else 0)) > busy_from:
                continue
            found.append((sc[0], e))
        found.sort(key=lambda x: -x[0])
        for _, e in found[:per_gap]:
            used.add(e["id"])
            out.append({"gap": {"from": _fmt(free_from), "to": _fmt(busy_from)},
                        "event": scoring.annotate(e, profile)})
    return out

def _plan_b_for(idx, chosen, pool, profile, prefs, home_pt, day, w_start, w_end,
                slow, buffer_min, skip_ids, limit: int = 2) -> list[dict]:
    """Zamienniki pod dachem (indoor=True) pasujące w lukę czasową punktu chosen[idx]."""
    cur = chosen[idx]
    prev_pt, free_from = (home_pt, w_start) if idx == 0 else (chosen[idx - 1]["e"], chosen[idx - 1]["end"])
    next_pt, busy_from = (home_pt, w_end) if idx == len(chosen) - 1 else (chosen[idx + 1]["e"], chosen[idx + 1]["start"])
    budget = profile.get("budget")
    spent_other = sum((c["price"] or 0) for i, c in enumerate(chosen) if i != idx)
    seen: set[str] = set()
    cands = []
    for e in pool:
        eid = e["id"]
        if eid in skip_ids or eid in seen or e.get("indoor") is not True:
            continue
        seen.add(eid)
        if not e.get("start") or not scoring.occurs_on(e, day):
            continue
        if profile.get("free_only") and not e.get("is_free"):
            continue
        if not scoring.price_pref_ok(e, profile):
            continue
        max_tr = profile.get("max_travel_min")
        if max_tr is not None and _travel_minutes(_travel(home_pt, e, slow)) > max_tr:
            continue
        price_amt = scoring.price_for(e, profile)["amount"]
        if budget is not None and (price_amt or 0) + spent_other > budget:
            continue
        sc = scoring.score(e, profile, prefs, rain_mode=True)
        if sc is None:
            continue
        st = _dt(e["start"])
        en = _dt(e["end"]) if e.get("end") else st + timedelta(minutes=estimate_duration(e))
        t_in = _travel_minutes(_travel(prev_pt, e, slow))
        t_out = _travel_minutes(_travel(e, next_pt, slow)) if next_pt is not home_pt else 0
        if free_from + timedelta(minutes=t_in + buffer_min) > st:
            continue
        if en + timedelta(minutes=t_out + (buffer_min if next_pt is not home_pt else 0)) > busy_from:
            continue
        diff_h = abs((st - cur["start"]).total_seconds()) / 3600.0
        cands.append((sc[0] - 0.5 * diff_h, e))
    cands.sort(key=lambda x: -x[0])
    return [scoring.annotate(e, profile) for _, e in cands[:limit]]