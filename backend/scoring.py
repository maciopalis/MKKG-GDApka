"""Deterministyczny ranking kart. Żadnego LLM – tylko reguły na danych ze źródeł."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from backend.geo import travel_estimate
from scrapers.base import TZ
from backend import weather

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


def main_interest(e: dict) -> str | None:
    """Główny rodzaj wydarzenia (do ikonki/animacji): najpierw tytuł, potem kategoria i tagi, na końcu opis."""
    for text in (e.get("title") or "", " ".join(filter(None, [e.get("category"), " ".join(e.get("tags") or [])])), event_text(e)):
        text = text.lower()
        for k, kws in INTERESTS.items():
            if any(kw in text for kw in kws):
                return k
    return None


def _parse_dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def occurs_on(e: dict, day: date) -> bool:
    df, dt = e.get("date_from"), e.get("date_to") or e.get("date_from")
    if not df:
        return False
    return date.fromisoformat(df) <= day <= date.fromisoformat(dt)


def flexible_visit(e: dict) -> bool:
    """Wielodniowy okres bez dokładnego terminu wizyty."""
    return bool(not e.get("start") and e.get("date_from") and e.get("date_to")
                and e["date_from"] < e["date_to"])


def suggest_visit_date(e: dict, days: list[date]) -> str | None:
    if not flexible_visit(e):
        return None
    today = datetime.now(TZ).date()
    return next((d.isoformat() for d in days if d >= today and occurs_on(e, d)), None)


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


MAX_HORIZON_DAYS = 7


def horizon_days(profile: dict) -> list[date]:
    """Dni, które obejmuje planowanie: od when.date przez when.days dni (1 = jeden dzień, 7 = tydzień)."""
    day = _window(profile)[0]
    n = int((profile.get("when") or {}).get("days") or 1)
    return [day + timedelta(days=i) for i in range(max(1, min(n, MAX_HORIZON_DAYS)))]


def day_window(profile: dict, day: date) -> tuple[datetime, datetime]:
    """Godziny okna (from–to z profilu) przyłożone do konkretnego dnia z horyzontu."""
    when = profile.get("when") or {}
    frm = when.get("from") or "08:00"
    if when.get("slot") == "now" and day != datetime.now(TZ).date():
        frm = "08:00"  # „od teraz” = dziś od tej godziny; kolejne dni od rana
    h1, m1 = map(int, frm.split(":"))
    h2, m2 = map(int, (when.get("to") or "23:30").split(":"))
    start = datetime(day.year, day.month, day.day, h1, m1, tzinfo=TZ)
    end = datetime(day.year, day.month, day.day, h2, m2, tzinfo=TZ)
    if end <= start:
        end += timedelta(days=1)
    return start, end


def in_horizon(e: dict, profile: dict) -> bool:
    days = horizon_days(profile)
    st = _parse_dt(e.get("start"))
    if st:
        return st.astimezone(TZ).date() in days
    return any(occurs_on(e, d) for d in days)


def price_for(e: dict, profile: dict) -> dict:
    """Ile to wydarzenie kosztuje TEGO użytkownika – wyłącznie z danych źródła, bez zgadywania.

    basis: free | discount (zniżka ze źródła pasująca do statusu) | normal | from (przedział – liczymy dolną granicę)
           | None (źródło nie podaje ceny -> amount None, do budżetu nie liczymy).
    """
    if e.get("is_free"):
        return {"amount": 0.0, "basis": "free"}
    mine = set(profile.get("discounts") or [])
    hits = [d for d in (e.get("discounts") or []) if d.get("type") in mine and d.get("price") is not None]
    if hits:
        best = min(hits, key=lambda d: d["price"])
        return {"amount": float(best["price"]), "basis": "discount", "discount_type": best["type"]}
    if e.get("price_normal") is not None:
        return {"amount": float(e["price_normal"]), "basis": "normal"}
    if e.get("price_min") is not None:
        return {"amount": float(e["price_min"]), "basis": "from", "max": e.get("price_max")}
    return {"amount": None, "basis": None}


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
    out["main_interest"] = main_interest(e)
    out["my_price"] = price_for(e, profile)
    out["weather"] = weather.at_time(e.get("start"), start.get("lat"), start.get("lon"))
    return out


def price_pref_ok(e: dict, profile: dict) -> bool:
    """Filtr „za darmo / płatne / wszystkie”. Tylko jawne dane ze źródła: nieznana cena nie przechodzi żadnego filtra."""
    pref = profile.get("price_pref") or "any"
    if pref == "free":
        return e.get("is_free") is True
    if pref == "paid":
        return e.get("is_free") is False
    return True

REACH_BUFFER_MIN = 5  # chwila na wyjście z domu / znalezienie wejścia


def reachable(e: dict, profile: dict, st: datetime, w_start: datetime, now: datetime) -> bool:
    """Czy da się dojechać na start wydarzenia, wychodząc najwcześniej na początku okna (albo teraz)?

    Czas dojazdu = szacunek z odległości od punktu startu (ten sam co na karcie). Bez punktu startu albo
    bez współrzędnych wydarzenia nie odrzucamy (brak danych ≠ „nie zdążysz”). Wydarzenia trwające
    (podany koniec) wystarczy złapać na co najmniej 30 min przed końcem.
    """
    start = profile.get("start") or {}
    if start.get("lat") is None or e.get("lat") is None:
        return True
    needs = profile.get("needs") or {}
    tr = travel_estimate(start["lat"], start["lon"], e["lat"], e["lon"],
                         slow_walker=needs.get("mobility") in ("cane", "wheelchair"))
    earliest = max(w_start, now) + timedelta(minutes=tr["minutes"] + REACH_BUFFER_MIN)
    if st >= earliest:
        return True
    end = _parse_dt(e.get("end"))
    return bool(end and end - timedelta(minutes=30) >= earliest)


def score(e: dict, profile: dict, prefs: dict, *, rain_mode: bool = False) -> tuple[float, list[str]] | None:
    """Zwraca (wynik, powody) albo None, jeśli wydarzenie nie spełnia twardych warunków."""
    if not price_pref_ok(e, profile):
        return None
    days = horizon_days(profile)
    reasons: list[str] = []
    s = 0.0
    now = datetime.now(TZ)

    st = _parse_dt(e.get("start"))
    if st:
        st_day = st.astimezone(TZ).date()
        if st_day not in days:
            return None
        w_start, w_end = day_window(profile, st_day)
        if st < now - timedelta(minutes=10) or not (w_start <= st <= w_end - timedelta(minutes=30)):
            return None
        if not reachable(e, profile, st, w_start, now):
            return None  # nie zdążysz dojechać (np. okno od 22:00, a wydarzenie o 22:00 na drugim końcu miasta)
        s += 1.0
        reasons.append("time_ok")
    else:
        if not any(occurs_on(e, d) for d in days):
            return None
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
    w_ev = a.get("weather")
    if rain_mode or (w_ev and w_ev.get("is_rain")):
        if e.get("indoor") is True:
            s += 1.5
            reasons.append("indoor")
        elif e.get("indoor") is False:
            s -= 3.0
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
