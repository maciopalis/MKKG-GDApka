"""Deterministyczny ranking kart. Żadnego LLM – tylko reguły na danych ze źródeł."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from backend.geo import travel_estimate
from scrapers.base import TZ

INTERESTS: dict[str, list[str]] = {
    "muzyka": ["koncert", "muzyk", "jazz", "rock", "pop", "chór", "filharmon", "piosenk", "orkiestr", "dj", "rap", "hip-hop", "metal", "kolęd"],
    "teatr_film": ["teatr", "spektakl", "film", "kino", "seans", "pokaz", "czytanie"],
    "sztuka": ["wystaw", "sztuk", "galeri", "muzeum", "wernisaż", "ilustrac", "fotograf"],
    "warsztaty": ["warsztat", "rękodzie", "pracowni", "szyci", "haft", "dekorowan", "ceramik"],
    "ruch_sport": ["sport", "rekreac", "mecz", "bieg", "taniec", "tańc", "joga", "siatk", "cyrk", "spacer", "potańców", "country"],
    "dzieci_rodzina": ["dzieci", "rodzin", "familij", "mikołaj", "bajk", "dziecię"],
    "spotkania_ludzie": ["spotkan", "klub", "sąsiedz", "gry", "planszów", "mafia", "rozmow", "integrac", "slam"],
    "nauka_wyklady": ["wykład", "konferenc", "nauk", "prelekcj", "talks", "ai "],
    "rozrywka": ["stand-up", "kabaret", "jarmark", "sylwester", "impreza", "komedi", "show"],
}


def event_text(e: dict) -> str:
    return " ".join(filter(None, [e.get("title"), e.get("category"), " ".join(e.get("tags") or []), (e.get("description") or "")[:300]])).lower()


def interests_of(e: dict) -> list[str]:
    t = event_text(e)
    return [k for k, kws in INTERESTS.items() if any(kw in t for kw in kws)]


def _parse_dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def occurs_on(e: dict, day: date) -> bool:
    df, dt = e.get("date_from"), e.get("date_to") or e.get("date_from")
    if not df:
        return False
    return date.fromisoformat(df) <= day <= date.fromisoformat(dt)


def _window(profile: dict) -> tuple[date, datetime, datetime]:
    when = profile.get("when") or {}
    day = date.fromisoformat(when["date"]) if when.get("date") else datetime.now(TZ).date()
    h1, m1 = map(int, (when.get("from") or "08:00").split(":"))
    h2, m2 = map(int, (when.get("to") or "23:30").split(":"))
    start = datetime(day.year, day.month, day.day, h1, m1, tzinfo=TZ)
    end = datetime(day.year, day.month, day.day, h2, m2, tzinfo=TZ)
    if end <= start:
        end += timedelta(days=1)
    return day, start, end


def annotate(e: dict, profile: dict) -> dict:
    """Pola liczone dla użytkownika: dystans, dojazd, czy mieści się w budżecie."""
    out = dict(e)
    start = profile.get("start") or {}
    needs = profile.get("needs") or {}
    if start.get("lat") and e.get("lat"):
        out["travel"] = travel_estimate(start["lat"], start["lon"], e["lat"], e["lon"],
                                        slow_walker=needs.get("mobility") in ("cane", "wheelchair"))
    else:
        out["travel"] = None
    budget = profile.get("budget")
    if budget is None or e.get("price_min") is None:
        out["fits_budget"] = None  # brak danych
    else:
        out["fits_budget"] = e["price_min"] <= budget
    out["interests"] = interests_of(e)
    return out


def score(e: dict, profile: dict, prefs: dict) -> tuple[float, list[str]] | None:
    """Zwraca (wynik, powody) albo None, jeśli wydarzenie nie spełnia twardych warunków."""
    day, w_start, w_end = _window(profile)
    if not occurs_on(e, day):
        return None
    reasons: list[str] = []
    s = 0.0
    now = datetime.now(TZ)

    st = _parse_dt(e.get("start"))
    if st:
        if st < now - timedelta(minutes=10) or not (w_start <= st <= w_end - timedelta(minutes=30)):
            return None
        s += 1.0
        reasons.append("time_ok")
    else:
        s -= 0.5  # termin/godziny trzeba sprawdzić w źródle

    budget = profile.get("budget")
    pmin = e.get("price_min")
    if budget is not None:
        if pmin is not None and pmin > budget:
            return None
        if budget == 0 and not e.get("is_free"):
            s -= 2.0  # cena nieznana – pokaż dalej w kolejce
    if e.get("is_free"):
        s += 0.8
        reasons.append("free")

    ints = set(interests_of(e))
    chosen = set(profile.get("interests") or [])
    match = ints & chosen
    if match:
        s += 3.0 + 0.5 * (len(match) - 1)
        reasons.extend(f"interest:{m}" for m in sorted(match))
    elif chosen:
        s -= 0.5

    needs = profile.get("needs") or {}
    if needs.get("kids"):
        if "dzieci_rodzina" in ints or "dzieci" in (e.get("tags") or []):
            s += 2.0
            reasons.append("kids")
        elif st and st.hour >= 20:
            s -= 1.5
    if needs.get("senior") and "seniorzy" in (e.get("tags") or []):
        s += 1.5
        reasons.append("senior")

    acc = e.get("accessibility") or {}
    want_step_free = bool(needs.get("step_free") or needs.get("mobility") in ("cane", "wheelchair"))
    if want_step_free:
        if acc.get("step_free") is False:
            if needs.get("step_free") or needs.get("mobility") == "wheelchair":
                return None
            s -= 3.5
        elif acc.get("step_free") is True:
            s += 2.0
            reasons.append("step_free")
        if acc.get("elevator") is True:
            s += 0.5
        if acc.get("toilet") is True:
            s += 0.5

    a = annotate(e, profile)
    tr = a.get("travel")
    if tr:
        m = tr["minutes"]
        limit = 25 if needs.get("mobility") in ("cane", "wheelchair") or needs.get("no_transfers") else 45
        s += max(-2.0, 2.0 - 2.0 * m / limit)
        if m <= limit:
            reasons.append("near")
    else:
        s -= 0.7

    # Uczenie z swipe'ów: kategorie/zainteresowania polubione i odrzucone.
    for k in ints:
        s += 0.6 * prefs.get("like", {}).get(k, 0) - 0.4 * prefs.get("dislike", {}).get(k, 0)
    cat = (e.get("category") or "").lower()
    s += 0.4 * prefs.get("like_cat", {}).get(cat, 0) - 0.3 * prefs.get("dislike_cat", {}).get(cat, 0)
    return s, reasons


def learn(prefs: dict, e: dict, liked: bool, delta: int = 1) -> None:
    """Aktualizuje preferencje po swipe. delta=-1 cofa wcześniejszy swipe (#15)."""
    bucket = "like" if liked else "dislike"
    keys = [(bucket, k) for k in interests_of(e)]
    cat = (e.get("category") or "").lower()
    if cat:
        keys.append((bucket + "_cat", cat))
    for b, k in keys:
        value = prefs.get(b, {}).get(k, 0) + delta
        if value > 0:
            prefs.setdefault(b, {})[k] = value
        else:
            prefs.get(b, {}).pop(k, None)
