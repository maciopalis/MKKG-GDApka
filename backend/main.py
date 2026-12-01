"""API „GDApka”. Te same endpointy posłużą jako narzędzia agenta ElevenLabs.

Uruchom:  uvicorn backend.main:app --reload   ->  http://localhost:8000
"""
from __future__ import annotations

import copy
import itertools
import json
import os
import re
import secrets
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import commands, geo, planner, scoring, streets, transit, weather

ROOT = Path(__file__).resolve().parent.parent
# .env zawsze z głównego folderu projektu (niezależnie od tego, skąd uruchomiono uvicorn)
load_dotenv(ROOT / ".env")
_k, _a = (os.getenv("ELEVENLABS_API_KEY") or "").strip(), (os.getenv("ELEVENLABS_AGENT_ID") or "").strip()
print(f"[ElevenLabs] .env: {'znaleziony' if (ROOT / '.env').is_file() else 'BRAK pliku ' + str(ROOT / '.env')}"
      f" · ELEVENLABS_AGENT_ID: {'OK' if _a else 'BRAK'} · ELEVENLABS_API_KEY: {'OK' if _k else 'BRAK'}", flush=True)
DATA = ROOT / "data"
STATE = DATA / "state"
FRONTEND = ROOT / "frontend"

app = FastAPI(title="GDApka – API")

# ---------- dane (snapshot + automatyczne odświeżanie w tle) ----------
EVENTS: dict[str, dict] = {}
DISTRICTS: list[dict] = []
_snapshot: dict = {"events": []}
_data_lock = threading.Lock()
REFRESH = {"running": False, "last_error": None, "last_run": None}
# Co ile godzin pobierać świeże dane ze źródeł (0 = wyłączone, np. na demo bez internetu).
REFRESH_HOURS = float(os.getenv("REFRESH_HOURS") or "6")


def _load_snapshot() -> None:
    """Wczytuje data/snapshot.json i podmienia dane w pamięci (w miejscu, bez restartu serwera)."""
    global _snapshot, EVENTS, DISTRICTS
    snap_file, dist_file = DATA / "snapshot.json", DATA / "districts.json"
    snap = json.loads(snap_file.read_text(encoding="utf-8")) if snap_file.exists() else {"events": []}
    dists = json.loads(dist_file.read_text(encoding="utf-8")) if dist_file.exists() else []
    with _data_lock:
        # Podmiana przez przypisanie: trwające zapytania dokończą na starym słowniku.
        _snapshot, EVENTS, DISTRICTS = snap, {e["id"]: e for e in snap["events"]}, dists


def _snapshot_is_stale() -> bool:
    gen = _snapshot.get("generated_at")
    if not gen:
        return True
    age_h = (datetime.now(datetime.fromisoformat(gen).tzinfo) - datetime.fromisoformat(gen)).total_seconds() / 3600
    return age_h >= REFRESH_HOURS


def refresh_now() -> None:
    """Scrapery -> nowy snapshot -> podmiana w pamięci. Błąd źródła nie psuje działającej aplikacji."""
    from scrapers import run_all  # import tutaj: scrapery są potrzebne tylko przy odświeżaniu

    if REFRESH["running"]:
        return
    REFRESH["running"] = True
    try:
        run_all.main(days=7)
        _load_snapshot()
        REFRESH["last_error"] = None
    except Exception as ex:  # zostajemy na poprzednim snapshocie
        REFRESH["last_error"] = str(ex)
        print(f"[refresh] błąd: {ex}")
    finally:
        REFRESH["running"] = False
        REFRESH["last_run"] = datetime.now().isoformat(timespec="seconds")


def _refresh_loop() -> None:
    while True:
        if _snapshot_is_stale():
            refresh_now()
        _preload_transit()
        time.sleep(600)


def _preload_transit() -> None:
    """Rozkład ZTM: pobranie raz na dobę + wczytanie dziś i jutro w tle (planer działa też bez niego)."""
    try:
        if transit.ensure_zip():
            today = datetime.now(transit.TZ).date()
            for d in (today, today + timedelta(days=1)):
                transit.get_day(d.isoformat())
    except Exception as ex:
        print(f"[gtfs] {ex}")


_load_snapshot()


@app.on_event("startup")
def _start_refresher() -> None:
    if REFRESH_HOURS > 0:
        threading.Thread(target=_refresh_loop, name="refresh", daemon=True).start()
    elif transit.GTFS_ZIP.exists():  # tryb offline: korzystamy z rozkładu, który już jest na dysku
        threading.Thread(target=_preload_transit, name="gtfs", daemon=True).start()

# ---------- sesje (lokalnie, w pamięci + plik; dane osobowe minimalne i opcjonalne) ----------
_lock = threading.Lock()
STATE.mkdir(parents=True, exist_ok=True)
_sessions_file = STATE / "sessions.json"
SESSIONS: dict[str, dict] = json.loads(_sessions_file.read_text(encoding="utf-8")) if _sessions_file.exists() else {}


def _persist() -> None:
    _sessions_file.write_text(json.dumps(SESSIONS, ensure_ascii=False), encoding="utf-8")


class Start(BaseModel):
    name: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None


class When(BaseModel):
    date: Optional[str] = None  # YYYY-MM-DD, domyślnie dziś
    from_: Optional[str] = Field(None, alias="from")
    to: Optional[str] = None
    days: int = 1  # horyzont planowania: 1 = jeden dzień, do 7 = tydzień naprzód
    slot: Optional[str] = None  # now | afternoon | evening | all | custom („now” dotyczy tylko dzisiaj)

    model_config = {"populate_by_name": True}


class Needs(BaseModel):
    mobility: Optional[str] = None  # none | cane | wheelchair
    no_transfers: bool = False
    step_free: bool = False
    kids: bool = False
    senior: bool = False


class Profile(BaseModel):
    interests: list[str] = []
    when: When = When()
    start: Start = Start()
    budget: Optional[float] = None  # na cały horyzont planowania (dzień albo tydzień); None = bez limitu
    monthly_budget: Optional[float] = None
    discounts: list[str] = []  # student | kmg | senior
    price_pref: str = "any"  # any | free (tylko darmowe) | paid (tylko płatne) – wg danych źródła
    needs: Needs = Needs()
    lang: str = "pl"
    simple_mode: bool = False
    age: Optional[int] = None
    gender: Optional[str] = None


def _profile_dict(p: Profile) -> dict:
    d = p.model_dump(by_alias=True)
    return d


def _session(sid: str) -> dict:
    s = SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "Nieznana sesja")
    return s


def _event(eid: str) -> dict:
    e = EVENTS.get(eid)
    if not e:
        raise HTTPException(404, f"Brak wydarzenia o id {eid}")
    return e


# ---------- endpointy ----------

@app.get("/api/meta")
def meta():
    sources = sorted({e["source"] for e in EVENTS.values()})
    return {
        "generated_at": _snapshot.get("generated_at"),
        "refreshing": REFRESH["running"],
        "refresh_every_hours": REFRESH_HOURS,
        "transit": transit.status(),
        "events": len(EVENTS),
        "sources": sources,
        "districts": DISTRICTS,
        "interests": list(scoring.INTERESTS.keys()),
    }


@app.post("/api/session")
def create_session(profile: Profile):
    """save_profile – tworzy sesję z profilem."""
    sid = uuid.uuid4().hex[:12]
    with _lock:
        SESSIONS[sid] = {"profile": _profile_dict(profile), "swipes": {}, "prefs": {}}
        _persist()
    return {"session_id": sid}


@app.put("/api/session/{sid}/profile")
def update_profile(sid: str, profile: Profile):
    s = _session(sid)
    new = _profile_dict(profile)
    when_keys = ("date", "from", "to")
    old_when = {k: (s["profile"].get("when") or {}).get(k) for k in when_keys}
    new_when = {k: (new.get("when") or {}).get(k) for k in when_keys}
    restored = 0
    with _lock:
        if old_when != new_when:
            # Nowy termin (#15): odrzucone wcześniej karty mogą znów pasować – wracają do talii.
            # Polubione zostają (żeby nie zgubić wybranych wydarzeń i planu).
            restored = sum(1 for v in s["swipes"].values() if not v)
            s["swipes"] = {k: v for k, v in s["swipes"].items() if v}
        s["profile"] = new
        _persist()
    return {"ok": True, "restored_dislikes": restored}


@app.get("/api/session/{sid}")
def get_session(sid: str):
    s = _session(sid)
    return {"profile": s["profile"], "liked": [k for k, v in s["swipes"].items() if v], "swiped": len(s["swipes"])}


def _series(e: dict) -> tuple:
    """Klucz „to samo wydarzenie, inny termin”: tytuł + miejsce."""
    return ((e.get("title") or "").strip().lower(), (e.get("venue_name") or e.get("address") or "").strip().lower())


@app.get("/api/session/{sid}/cards")
def next_cards(sid: str, n: int = 8):
    """search / next_cards – najlepiej dopasowane, jeszcze nieoglądane wydarzenia."""
    s = _session(sid)
    prof, prefs = s["profile"], s["prefs"]
    # To samo wydarzenie w kilku terminach (np. wystawa codziennie) = jedna karta: najlepiej pasujący termin,
    # a po swipe jednego terminu pozostałe znikają z talii (w trybie tygodnia nie oglądasz 7 razy tego samego).
    seen_series = {_series(EVENTS[eid]) for eid in s["swipes"] if eid in EVENTS}
    ranked = []
    rain_mode = bool((s.get("plan") or {}).get("rain_mode"))
    for e in EVENTS.values():
        if e["id"] in s["swipes"] or _series(e) in seen_series:
            continue
        r = scoring.score(e, prof, prefs, rain_mode=rain_mode)
        if r is None:
            continue
        ranked.append((r[0], r[1], e))
    ranked.sort(key=lambda x: -x[0])
    best, used = [], set()
    for item in ranked:
        k = _series(item[2])
        if k not in used:
            used.add(k)
            best.append(item)
    ranked = best
    cards = []
    days = scoring.horizon_days(prof)
    for sc, reasons, e in ranked[:n]:
        a = scoring.annotate(e, prof)
        a["visit_date"] = scoring.suggest_visit_date(e, days)
        a["score"] = round(sc, 2)
        a["reasons"] = reasons
        cards.append(a)
    return {"cards": cards, "remaining": max(0, len(ranked) - n)}


def _liked_visit_date(s: dict, e: dict) -> str | None:
    if not scoring.flexible_visit(e):
        return None
    saved = s.get("visit_dates", {}).get(e["id"])
    if saved and e["date_from"] <= saved <= e["date_to"]:
        return saved
    return scoring.suggest_visit_date(e, scoring.horizon_days(s["profile"]))


def _validate_visit_date(e: dict, day: date) -> str:
    if (not scoring.flexible_visit(e) or day < datetime.now(scoring.TZ).date()
            or not scoring.occurs_on(e, day)):
        raise HTTPException(422, "Data wizyty musi być przyszła lub dzisiejsza i mieścić się w okresie wydarzenia")
    return day.isoformat()


class SwipeIn(BaseModel):
    event_id: str
    liked: bool
    visit_date: Optional[date] = None


@app.post("/api/session/{sid}/swipe")
def swipe(sid: str, body: SwipeIn):
    s = _session(sid)
    e = _event(body.event_id)  # walidacja: ID musi istnieć w bazie
    with _lock:
        visit_day = None
        if body.liked:
            visit_day = (_validate_visit_date(e, body.visit_date) if body.visit_date
                         else _liked_visit_date(s, e))
        if visit_day:
            s.setdefault("visit_dates", {})[e["id"]] = visit_day
        else:
            s.get("visit_dates", {}).pop(e["id"], None)
        prev = s["swipes"].pop(e["id"], None)  # pop + wstawienie: ostatni swipe zawsze na końcu (dla „cofnij”)
        if prev is not None:
            scoring.learn(s["prefs"], e, prev, delta=-1)
        s["swipes"][e["id"]] = body.liked
        scoring.learn(s["prefs"], e, body.liked)
        _persist()
    out = {"ok": True, "liked_count": sum(1 for v in s["swipes"].values() if v)}
    if body.liked:
        # Dla „Chcę”: ile to kosztuje użytkownika, ile zostaje z budżetu i czy koliduje z innymi wybranymi.
        out["visit_date"] = visit_day
        out["price"] = scoring.price_for(e, s["profile"])
        out["budget"] = _budget_status(s)
        out["conflicts"] = _conflicts(s, e)
        out["matches"] = [{"nickname": n} for n in _friends_liking(s, e["id"])]  # #9: znajomy też chce iść
        if e.get("start"):
            st = planner._dt(e["start"])
            en = planner._dt(e["end"]) if e.get("end") else st + timedelta(minutes=planner.estimate_duration(e))
            out["span"] = {"start": planner._fmt(st), "end": planner._fmt(en), "end_estimated": not e.get("end")}
    return out


class UnlikeIn(BaseModel):
    event_id: str


@app.post("/api/session/{sid}/unlike")
def unlike(sid: str, body: UnlikeIn):
    """Usuwa wydarzenie z wybranych (np. żeby zmieścić się w budżecie) – bez uczenia „nie lubię”."""
    s = _session(sid)
    e = _event(body.event_id)
    with _lock:
        if s["swipes"].pop(e["id"], None):
            scoring.learn(s["prefs"], e, True, delta=-1)
        s.get("visit_dates", {}).pop(e["id"], None)
        _persist()
    return {"ok": True, "liked_count": sum(1 for v in s["swipes"].values() if v), "budget": _budget_status(s)}


# ---------- budżet i kolizje wybranych ----------

def _liked_in_horizon(s: dict) -> list[dict]:
    prof = s["profile"]
    days = {d.isoformat() for d in scoring.horizon_days(prof)}
    picked = []
    for eid, liked in s["swipes"].items():
        if not liked or eid not in EVENTS:
            continue
        event = EVENTS[eid]
        if scoring.flexible_visit(event):
            visit_day = _liked_visit_date(s, event)
            if visit_day in days:
                picked.append({**event, "visit_date": visit_day})
        elif scoring.in_horizon(event, prof):
            picked.append(event)
    return picked


def _budget_status(s: dict) -> dict:
    """Budżet na horyzont (dzień/tydzień) vs. suma cen wybranych w tym czasie + jak wrócić do budżetu."""
    prof = s["profile"]
    budget = prof.get("budget")
    items = []
    for e in _liked_in_horizon(s):
        p = scoring.price_for(e, prof)
        items.append({"id": e["id"], "title": e["title"], "start": e.get("start"), "date": e.get("visit_date") or e.get("date_from"),
                      "price": p["amount"], "basis": p["basis"]})
    spent = round(sum(i["price"] for i in items if i["price"]), 2)
    unknown = sum(1 for i in items if i["price"] is None)
    over_by = round(spent - budget, 2) if budget is not None and spent > budget else 0
    fixes = []
    if over_by:
        # Najmniejsze zestawy (1–3 wydarzenia) do usunięcia, które wystarczą; preferuj mniej punktów i najmniejszą stratę.
        paid = [i for i in items if i["price"]][:20]
        options = []
        for size in (1, 2, 3):
            for combo in itertools.combinations(paid, size):
                saved = round(sum(i["price"] for i in combo), 2)
                if saved >= over_by:
                    options.append((size, saved, combo))
            if options:
                break
        options.sort(key=lambda o: (o[0], o[1]))
        fixes = [{"ids": [i["id"] for i in c], "titles": [i["title"] for i in c], "saves": sv} for _, sv, c in options[:3]]
    days = scoring.horizon_days(prof)
    monthly = prof.get("monthly_budget")
    return {"budget": budget, "spent": spent, "left": None if budget is None else round(budget - spent, 2),
            # #13: bez historii poprzednich wyjść – „zostaje” = budżet miesięczny minus obecne wybory (znane ceny)
            "monthly": None if monthly is None else {"budget": monthly, "left": round(monthly - spent, 2)},
            "over_by": over_by, "unknown_count": unknown, "currency": "PLN",
            "horizon": {"from": days[0].isoformat(), "to": days[-1].isoformat(), "days": len(days)},
            "items": sorted(items, key=lambda i: -(i["price"] or 0)), "fixes": fixes}


def _conflicts(s: dict, e: dict) -> list[dict]:
    """Czy nowe wydarzenie nakłada się z innymi wybranymi tego samego dnia – z dojazdem i zapasem jak w planerze."""
    if not e.get("start"):
        return []
    prof = s["profile"]
    slow = (prof.get("needs") or {}).get("mobility") in ("cane", "wheelchair")
    buffer_min = 15 if slow else 10

    def span(x: dict):
        st = planner._dt(x["start"])
        if x.get("end"):
            return st, planner._dt(x["end"]), False
        return st, st + timedelta(minutes=planner.estimate_duration(x)), True

    a_st, a_en, a_est = span(e)
    out = []
    for eid, v in s["swipes"].items():
        o = EVENTS.get(eid)
        if not v or not o or eid == e["id"] or not o.get("start"):
            continue
        b_st, b_en, b_est = span(o)
        if b_st.date() != a_st.date():
            continue
        tr = planner._travel(o, e, slow)
        travel = planner._travel_minutes(tr)
        info = {"id": o["id"], "title": o["title"], "start": planner._fmt(b_st), "end": planner._fmt(b_en),
                "end_estimated": b_est, "travel_min": travel, "travel_estimated": tr is None, "buffer_min": buffer_min}
        if a_st < b_en and b_st < a_en:
            out.append({**info, "kind": "overlap"})
        elif b_en <= a_st:  # tamto wcześniej -> trzeba zdążyć z niego na nowe
            gap = int((a_st - b_en).total_seconds() // 60)
            if gap < travel + buffer_min:
                out.append({**info, "kind": "travel", "order": "before", "gap_min": gap})
        else:  # nowe wcześniej -> z nowego trzeba zdążyć na tamto
            gap = int((b_st - a_en).total_seconds() // 60)
            if gap < travel + buffer_min:
                out.append({**info, "kind": "travel", "order": "after", "gap_min": gap, "new_end_estimated": a_est})
    return sorted(out, key=lambda c: c["start"])


@app.get("/api/session/{sid}/budget")
def budget_status(sid: str):
    return _budget_status(_session(sid))


@app.post("/api/session/{sid}/reset_swipes")
def reset_swipes(sid: str):
    """„Zacznij od nowa” – czyści swipe'y, wyuczone preferencje i zmiany planu. Profil zostaje."""
    s = _session(sid)
    with _lock:
        s["swipes"], s["prefs"] = {}, {}
        s.pop("plan", None)
        s.pop("visit_dates", None)
        _persist()
    return {"ok": True}


@app.post("/api/session/{sid}/undo")
def undo_swipe(sid: str):
    """Cofa ostatni swipe (#15): usuwa go z historii i wycofuje jego wpływ na ranking."""
    s = _session(sid)
    with _lock:
        if not s["swipes"]:
            raise HTTPException(409, "Nie ma czego cofnąć")
        eid, liked = list(s["swipes"].items())[-1]  # dict zachowuje kolejność dodawania
        del s["swipes"][eid]
        s.get("visit_dates", {}).pop(eid, None)
        if eid in EVENTS:
            scoring.learn(s["prefs"], EVENTS[eid], liked, delta=-1)
        _persist()
    event = scoring.annotate(EVENTS[eid], s["profile"]) if eid in EVENTS else None
    if event:
        event["visit_date"] = scoring.suggest_visit_date(event, scoring.horizon_days(s["profile"]))
    return {"event_id": eid, "liked": liked, "event": event,
            "liked_count": sum(1 for v in s["swipes"].values() if v)}


@app.get("/api/session/{sid}/liked")
def liked(sid: str):
    s = _session(sid)
    with _lock:
        items = []
        for eid, selected in s["swipes"].items():
            if selected and eid in EVENTS:
                item = scoring.annotate(EVENTS[eid], s["profile"])
                item["visit_date"] = _liked_visit_date(s, item)
                item["friends_too"] = _friends_liking(s, eid)
                items.append(item)
    items.sort(key=lambda e: e.get("start") or e.get("visit_date")
               or (e.get("date_from") if not scoring.flexible_visit(e) else None) or "9999")
    return {"events": items}


# ---------- #9: znajomi – zaproszenie kodem i „match”, gdy obie osoby chcą iść na to samo ----------
# Znajomy widzi tylko pseudonim i wspólne wybrane wydarzenia; ID sesji nigdy nie wychodzi poza właściciela
# (działa jak hasło), dlatego zaproszenie ma osobny kod.

_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # bez 0/O i 1/I – łatwiej przepisać


def _friends_liking(s: dict, eid: str) -> list[Optional[str]]:
    """Pseudonimy znajomych, którzy też wybrali to wydarzenie (None = bez pseudonimu)."""
    return [SESSIONS[f].get("nickname") for f in s.get("friends", [])
            if f in SESSIONS and SESSIONS[f]["swipes"].get(eid)]


class NicknameIn(BaseModel):
    nickname: Optional[str] = None


class FriendIn(BaseModel):
    code: str


@app.put("/api/session/{sid}/nickname")
def set_nickname(sid: str, body: NicknameIn):
    s = _session(sid)
    with _lock:
        s["nickname"] = (body.nickname or "").strip()[:20] or None
        _persist()
    return {"nickname": s["nickname"]}


@app.get("/api/session/{sid}/invite")
def invite(sid: str):
    s = _session(sid)
    with _lock:
        if not s.get("invite"):
            used = {v.get("invite") for v in SESSIONS.values()}
            code = None
            while not code or code in used:
                code = "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(6))
            s["invite"] = code
            _persist()
    return {"code": s["invite"]}


@app.post("/api/session/{sid}/friends")
def add_friend(sid: str, body: FriendIn):
    s = _session(sid)
    code = body.code.strip().upper()
    other = next((k for k, v in SESSIONS.items() if code and v.get("invite") == code), None)
    if not other:
        raise HTTPException(404, "Nieznany kod zaproszenia")
    if other == sid:
        raise HTTPException(400, "To Twój własny kod zaproszenia")
    with _lock:
        for a, b in ((sid, other), (other, sid)):
            fr = SESSIONS[a].setdefault("friends", [])
            if b not in fr:
                fr.append(b)
        _persist()
    return {"ok": True, "friend": SESSIONS[other].get("nickname")}


@app.get("/api/session/{sid}/friends")
def friends(sid: str):
    s = _session(sid)
    mine = {k for k, v in s["swipes"].items() if v}
    out = []
    for f in s.get("friends", []):
        o = SESSIONS.get(f)
        if o:
            common = [eid for eid, v in o["swipes"].items() if v and eid in mine and eid in EVENTS]
            out.append({"nickname": o.get("nickname"),
                        "common": [{"id": eid, "title": EVENTS[eid]["title"]} for eid in common]})
    return {"nickname": s.get("nickname"), "friends": out}


# ---------- kalendarz: wybrane wydarzenia jako plik .ics (Google / Apple / Outlook) ----------

def _ics_text(v) -> str:
    return str(v or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _ics_fold(line: str) -> list[str]:
    """RFC 5545: linie max 75 bajtów, kontynuacja zaczyna się spacją."""
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode()) > (75 if not out else 74):
            out.append(cur)
            cur = ch
        else:
            cur += ch
    out.append(cur)
    return [out[0]] + [" " + x for x in out[1:]]


def _ics_dt(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(transit.TZ).strftime("%Y%m%dT%H%M%S")


def _ics_event(e: dict, stamp: str) -> list[str]:
    lines = ["BEGIN:VEVENT", f"UID:{e['id']}@gdansk-na-dzis", f"DTSTAMP:{stamp}", f"SUMMARY:{_ics_text(e.get('title'))}"]
    if e.get("start"):
        lines.append(f"DTSTART;TZID=Europe/Warsaw:{_ics_dt(e['start'])}")
        if e.get("end"):  # koniec tylko, gdy podaje go źródło – nie zgadujemy długości
            lines.append(f"DTEND;TZID=Europe/Warsaw:{_ics_dt(e['end'])}")
    else:  # wystawy itp.: całe dni od–do
        d0 = datetime.fromisoformat(e["date_from"][:10])
        d1 = datetime.fromisoformat((e.get("date_to") or e["date_from"])[:10]) + timedelta(days=1)
        lines += [f"DTSTART;VALUE=DATE:{d0:%Y%m%d}", f"DTEND;VALUE=DATE:{d1:%Y%m%d}"]
    where = ", ".join(x for x in (e.get("venue_name"), e.get("address")) if x)
    if where:
        lines.append(f"LOCATION:{_ics_text(where)}")
    if e.get("lat") is not None and e.get("lon") is not None:
        lines.append(f"GEO:{e['lat']};{e['lon']}")
    desc = (e.get("description") or "")[:600]
    lines.append(f"DESCRIPTION:{_ics_text((desc + chr(10) + chr(10) if desc else '') + 'Źródło: ' + (e.get('source_url') or ''))}")
    if e.get("source_url"):
        lines.append(f"URL:{e['source_url']}")
    lines.append("END:VEVENT")
    return lines


@app.get("/api/session/{sid}/calendar.ics")
def calendar_ics(sid: str, ids: Optional[str] = None):
    """Wybrane („Chcę”) wydarzenia jako kalendarz do zaimportowania w telefonie / Google / Outlook.
    ids=a,b – tylko te (np. asystent dodaje jedno wydarzenie)."""
    s = _session(sid)
    only = set(ids.split(",")) if ids else None
    evs = [EVENTS[eid] for eid, v in s["swipes"].items() if v and eid in EVENTS and (only is None or eid in only)
           and (EVENTS[eid].get("start") or EVENTS[eid].get("date_from"))]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//GDApka//PL", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:GDApka", "X-WR-TIMEZONE:Europe/Warsaw",
             "BEGIN:VTIMEZONE", "TZID:Europe/Warsaw",
             "BEGIN:STANDARD", "DTSTART:19701025T030000", "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU", "TZOFFSETFROM:+0200", "TZOFFSETTO:+0100", "TZNAME:CET", "END:STANDARD",
             "BEGIN:DAYLIGHT", "DTSTART:19700329T020000", "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU", "TZOFFSETFROM:+0100", "TZOFFSETTO:+0200", "TZNAME:CEST", "END:DAYLIGHT",
             "END:VTIMEZONE"]
    for e in evs:
        lines += _ics_event(e, stamp)
    lines.append("END:VCALENDAR")
    body = "\r\n".join(x for ln in lines for x in _ics_fold(ln)) + "\r\n"
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="GDApka.ics"'})


class VisitDateIn(BaseModel):
    visit_date: date


@app.put("/api/session/{sid}/liked/{eid}/visit-date")
def set_visit_date(sid: str, eid: str, body: VisitDateIn):
    s = _session(sid)
    with _lock:
        if not s["swipes"].get(eid):
            raise HTTPException(409, "Wydarzenie nie jest zapisane")
        day = _validate_visit_date(_event(eid), body.visit_date)
        s.setdefault("visit_dates", {})[eid] = day
        _persist()
    return {"visit_date": day}


# ---------- plan (stan po stronie serwera, żeby UI i agent głosowy widzieli to samo) ----------

def _plan_state(s: dict) -> dict:
    st = s.get("plan") or {}
    st.setdefault("kind", "day")
    st.setdefault("overrides", {})  # godziny, budżet, „bliżej” – wspólne dla wszystkich dni
    st.setdefault("rain_mode", False)
    st.setdefault("date", None)  # dzień z horyzontu, dla którego układamy plan (None = pierwszy)
    # #43: wykluczenia i wybory „Zamiast tego możesz” (#27) są osobne dla każdego dnia,
    # żeby punkt usunięty z planu na środę nie znikał z propozycji na czwartek.
    st.setdefault("exclude_by_day", {})
    st.setdefault("pinned_by_day", {})
    for old, new in (("exclude_ids", "exclude_by_day"), ("pinned_ids", "pinned_by_day")):
        legacy = st.pop(old, None)  # sesje sprzed #43: przenosimy do dnia, który był wybrany
        if legacy and st.get("date"):
            st[new].setdefault(st["date"], legacy)
    s["plan"] = st
    return st


def _excluded(s: dict, day: Optional[str] = None) -> list[str]:
    """Wykluczenia z planu dla danego dnia (domyślnie: dnia, który jest teraz planowany)."""
    return _plan_state(s)["exclude_by_day"].setdefault(day or _plan_day(s), [])


def _pinned(s: dict, day: Optional[str] = None) -> list[str]:
    """Wydarzenia wybrane przez „Zamiast tego możesz” dla danego dnia."""
    return _plan_state(s)["pinned_by_day"].setdefault(day or _plan_day(s), [])


def _plan_day(s: dict) -> str:
    days = [d.isoformat() for d in scoring.horizon_days(s["profile"])]
    sel = _plan_state(s).get("date")
    return sel if sel in days else days[0]


def _effective_profile(s: dict) -> dict:
    prof = copy.deepcopy(s["profile"])
    o = _plan_state(s)["overrides"]
    when = prof.setdefault("when", {})
    sel = _plan_day(s)
    if sel != when.get("date"):
        # inny dzień niż pierwszy: „od teraz” dotyczy tylko dzisiaj
        if when.get("from") and sel != datetime.now(scoring.TZ).date().isoformat() and when.get("slot") == "now":
            when["from"] = "08:00"
    when["date"], when["days"] = sel, 1
    if o.get("from"):
        when["from"] = o["from"]
    if o.get("to"):
        when["to"] = o["to"]
    if "budget" in o:
        prof["budget"] = o["budget"]
    if o.get("free_only"):
        prof["free_only"] = True
    if o.get("max_travel_min") is not None:
        prof["max_travel_min"] = o["max_travel_min"]
    return prof


def _build(s: dict) -> dict:
    st = _plan_state(s)
    liked_events = [EVENTS[eid] for eid, v in s["swipes"].items() if v and eid in EVENTS]
    unseen = [e for eid, e in EVENTS.items() if eid not in s["swipes"]]
    o = st["overrides"]
    # Budżet z profilu: tylko informujemy (użytkownik decyduje). „Taniej”/„za darmo”/„dopasuj”: planer sam dopasowuje.
    fit = bool(o.get("fit_budget") or "budget" in o or o.get("free_only"))
    plan = planner.build_plan(liked_events, _effective_profile(s), s["prefs"], kind=st["kind"],
                              exclude_ids=set(_excluded(s)), extra_pool=unseen, fit_budget=fit,
                              pinned_ids=set(_pinned(s)), rain_mode=bool(st.get("rain_mode")))
    plan["horizon"] = [d.isoformat() for d in scoring.horizon_days(s["profile"])]
    plan["budget_status"] = _budget_status(s)
    plan["state"] = {
        "kind": st["kind"], "overrides": st["overrides"], "date": _plan_day(s), "rain_mode": bool(st.get("rain_mode")),
        "excluded": [{"id": i, "title": EVENTS[i]["title"]} for i in _excluded(s) if i in EVENTS],
    }
    return plan


class PlanIn(BaseModel):
    kind: Optional[str] = None  # day | evening; None = bez zmiany
    date: Optional[str] = None  # YYYY-MM-DD z horyzontu; None = bez zmiany
    rain_mode: Optional[bool] = None

@app.post("/api/session/{sid}/plan")
def make_plan(sid: str, body: PlanIn = PlanIn()):
    """plan_day / plan_evening – harmonogram z polubionych: bez nakładania, z dojazdem i przerwami."""
    s = _session(sid)
    if body.kind is not None:
        if body.kind not in ("day", "evening"):
            raise HTTPException(400, "kind musi być 'day' albo 'evening'")
        _plan_state(s)["kind"] = body.kind
    if body.date is not None:
        if body.rain_mode is not None:
            _plan_state(s)["rain_mode"] = body.rain_mode
        if body.date not in [d.isoformat() for d in scoring.horizon_days(s["profile"])]:
            raise HTTPException(400, "Dzień spoza horyzontu planowania")
        _plan_state(s)["date"] = body.date
    plan = _build(s)
    with _lock:
        _persist()
    return plan


@app.get("/api/session/{sid}/week")
def plan_week(sid: str):
    """plan_week – przegląd horyzontu: dla każdego dnia ile punktów zmieści się w planie i za ile."""
    s = _session(sid)
    st = _plan_state(s)
    liked_events = [EVENTS[eid] for eid, v in s["swipes"].items() if v and eid in EVENTS]
    days = []
    saved = st.get("date")
    for d in scoring.horizon_days(s["profile"]):
        st["date"] = d.isoformat()
        summary = planner.build_plan(liked_events, _effective_profile(s), s["prefs"], kind=st["kind"],
                                     exclude_ids=set(_excluded(s, d.isoformat())), summary_only=True,
                                     pinned_ids=set(_pinned(s, d.isoformat())))
        days.append(summary)
    st["date"] = saved
    total = round(sum(d["cost"]["total_known"] for d in days), 2)
    return {"days": days, "total_known": total, "budget_status": _budget_status(s)}


@app.post("/api/plan_evening/{sid}")
def plan_evening(sid: str):
    return make_plan(sid, PlanIn(kind="evening"))


@app.post("/api/plan_day/{sid}")
def plan_day(sid: str):
    return make_plan(sid, PlanIn(kind="day"))


class ModifyIn(BaseModel):
    command: Optional[str] = None  # np. „coś bliżej”, „bez wieczoru”, „taniej”, „zamień 2”
    ops: Optional[list[dict]] = None  # albo gotowe operacje (format: backend/commands.py)


def _planned_events(plan: dict) -> list[dict]:
    return [it["event"] for it in plan["items"] if it["type"] == "event"]


def _resolve_target(s: dict, plan: dict, target: Optional[str]) -> Optional[dict]:
    """Numer punktu w planie (1, 2, -1 = ostatni) albo fragment tytułu -> wydarzenie z bazy."""
    evs = _planned_events(plan)
    if target is None:
        return evs[-1] if len(evs) == 1 else None
    if re.fullmatch(r"-?\d+", target):
        i = int(target)
        if evs and (1 <= i <= len(evs) or i == -1):
            return evs[i - 1] if i > 0 else evs[-1]
        return None
    words = [w for w in commands.norm(target).split() if len(w) > 2]
    pool = evs + [EVENTS[eid] for eid, v in s["swipes"].items() if v and eid in EVENTS]
    best, best_hits = None, 0
    for e in pool:
        title = commands.norm(e["title"])
        hits = sum(1 for w in words if w in title)
        if hits > best_hits:
            best, best_hits = e, hits
    return best


def _like(s: dict, eid: str) -> None:
    e = _event(eid)
    s["swipes"][eid] = True
    scoring.learn(s["prefs"], e, True)


_KEPT_MSG = {
    "near": "Nic nie pasuje z dojazdem do {v} min – zostawiam dotychczasowy plan.",
    "cheaper": "Nie da się ułożyć planu za maks. {v} zł – zostawiam dotychczasowy plan.",
    "free": "Żadne darmowe wydarzenie się nie mieści – zostawiam dotychczasowy plan.",
    "set_to": "Twój wolny czas nie zaczyna się przed {v} – zostawiam dotychczasowy plan.",
}


@app.post("/api/session/{sid}/plan/modify")
def modify_plan(sid: str, body: ModifyIn):
    """modify_plan – zmiana planu prostym poleceniem albo listą operacji. Zwraca nowy plan i co zmieniono."""
    s = _session(sid)
    st = _plan_state(s)
    ops = body.ops if body.ops is not None else commands.parse(body.command or "")
    if not ops:
        return {"understood": False, "applied": [], "plan": _build(s)}
    applied = []
    with _lock:
        for op in ops:
            kind = op.get("op")
            plan = _build(s)
            o = st["overrides"]
            ex, pins = _excluded(s), _pinned(s)  # listy dnia, który jest teraz planowany (#43)
            before = copy.deepcopy(o)
            if kind == "reset":
                st["exclude_by_day"], st["pinned_by_day"], st["overrides"], st["rain_mode"] = {}, {}, {}, False
                applied.append({"op": "reset"})
            elif kind == "swap":
                # „Zamiast tego możesz: X” (#27): X dostaje pierwszeństwo, a punkt, z którym koliduje, wypada
                keep, drop = _event(op["keep"]), _event(op["drop"])
                if keep["id"] in ex:
                    ex.remove(keep["id"])
                if drop["id"] not in ex:
                    ex.append(drop["id"])
                pins[:] = [i for i in pins if i not in (drop["id"], keep["id"])] + [keep["id"]]
                applied.append({"op": "swap", "title": drop["title"], "new_title": keep["title"]})
            elif kind == "near":
                travels = [e["travel"]["minutes"] for e in _planned_events(plan) if e.get("travel")]
                current = o.get("max_travel_min") or (max(travels) if travels else 25)
                o["max_travel_min"] = max(8, current - 5)
                applied.append({"op": "near", "value": o["max_travel_min"]})
            elif kind == "set_to":
                t = op["time"]
                if "06:00" <= t <= plan["window"]["from"][11:16]:
                    # np. „bez wieczoru” przy wolnym od 18:00 – nie zamieniamy tego w okno przez północ;
                    # nocne godziny („do 2:00”) dalej oznaczają koniec po północy
                    applied.append({"op": "kept", "reason": "set_to", "value": t,
                                    "message": _KEPT_MSG["set_to"].format(v=t)})
                else:
                    o["to"] = t
                    applied.append({"op": "set_to", "value": t})
            elif kind == "set_from":
                t = op["time"]
                if t.startswith("+"):
                    base = datetime.fromisoformat(plan["window"]["from"]) + timedelta(minutes=int(t[1:]))
                    t = base.strftime("%H:%M")
                o["from"] = t
                applied.append({"op": "set_from", "value": t})
            elif kind == "cheaper":
                total = plan["cost"]["total_known"]
                if total > 0:
                    o["budget"] = max(0.0, float(int(total)) - 1)
                    applied.append({"op": "cheaper", "value": o["budget"]})
                else:
                    o["free_only"], o["budget"] = True, 0.0
                    applied.append({"op": "free"})
            elif kind == "free":
                o["free_only"], o["budget"] = True, 0.0
                applied.append({"op": "free"})
            elif kind == "kind" and op.get("kind") in ("day", "evening"):
                st["kind"] = op["kind"]
                applied.append({"op": "kind", "value": op["kind"]})
            elif kind in ("remove", "replace"):
                e = _resolve_target(s, plan, op.get("target"))
                if not e:
                    applied.append({"op": "not_found", "value": op.get("target")})
                    continue
                if e["id"] not in ex:
                    ex.append(e["id"])
                if kind == "remove":
                    applied.append({"op": "remove", "title": e["title"]})
                    continue
                # zamiennik: najlepsza propozycja z luki, w której był usunięty punkt
                after = _build(s)
                start = e.get("start") or ""
                sugg = [x for x in after["suggestions"] if x["gap"]["from"] <= start <= x["gap"]["to"]] or after["suggestions"]
                if sugg:
                    new = sugg[0]["event"]
                    _like(s, new["id"])
                    applied.append({"op": "replace", "title": e["title"], "new_title": new["title"]})
                else:
                    applied.append({"op": "replace_none", "title": e["title"]})
            elif kind == "fit_budget":
                o["fit_budget"] = True
                applied.append({"op": "fit_budget"})
            elif kind == "add":
                if plan["suggestions"]:
                    new = plan["suggestions"][0]["event"]
                    _like(s, new["id"])
                    applied.append({"op": "add", "title": new["title"]})
                else:
                    applied.append({"op": "add_none"})
            elif kind == "rain":
                st["rain_mode"] = bool(op.get("value", True))
                applied.append({"op": "rain", "value": st["rain_mode"]})
            elif kind == "swap_event":
                rem_id, add_id = op.get("remove_id"), op.get("add_id")
                if rem_id and rem_id in EVENTS and rem_id not in ex:
                    ex.append(rem_id)
                if add_id and add_id in EVENTS:
                    if add_id in ex:
                        ex.remove(add_id)
                    _like(s, add_id)
                    applied.append({
                        "op": "replace",
                        "title": EVENTS[rem_id]["title"] if rem_id in EVENTS else "",
                        "new_title": EVENTS[add_id]["title"],
                    })
                else:
                    applied.append({"op": "not_found", "value": add_id})
            if kind in ("near", "cheaper", "free") and plan["event_count"] and not _build(s)["event_count"]:
                # #43: po zawężeniu nic by się nie zmieściło – cofamy ustawienia i mówimy dlaczego
                st["overrides"] = before
                tried = applied[-1]
                applied[-1] = {"op": "kept", "reason": tried["op"], "value": tried.get("value"),
                               "message": _KEPT_MSG[tried["op"]].format(v=tried.get("value"))}
        _persist()
    return {
        "understood": True,
        "applied": applied,
        "plan": _build(s),
        "liked_count": sum(1 for v in s["swipes"].values() if v),
    }

@app.get("/api/venues")
def venue_catalog():
    return {"venues": list(_snapshot.get("venues", {}).values())}


@app.get("/api/events")
def events_on_map(days: int = 1, offset: int = 0, sid: Optional[str] = None):
    """Mapa „Odkrywaj”: wydarzenia z ostatniego snapshotu w oknie dni [dziś+offset, +days).

    Bez sesji też działa. Z sesją dolicza dojazd z punktu startowego użytkownika.
    """
    prof = SESSIONS.get(sid, {}).get("profile", {}) if sid else {}
    first = datetime.now(scoring.TZ).date() + timedelta(days=max(0, offset))
    span = [first + timedelta(days=i) for i in range(max(1, min(days, 14)))]
    out = []
    for e in EVENTS.values():
        if not any(scoring.occurs_on(e, d) for d in span):
            continue
        a = scoring.annotate(e, prof)
        a["visit_date"] = scoring.suggest_visit_date(e, span)
        if a.get("description"):
            a["description"] = a["description"][:400]
        out.append(a)
    out.sort(key=lambda e: (e.get("start") or e.get("date_from") or "9999"))
    return {"from": first.isoformat(), "days": len(span), "count": len(out),
            "with_location": sum(1 for e in out if e.get("lat") is not None), "events": out}


@app.get("/api/events/{eid}")
def event(eid: str):
    return _event(eid)


@app.get("/api/travel_time")
def travel_time(from_lat: float, from_lon: float, to_lat: float, to_lon: float,
                arrive_by: Optional[str] = None, depart_at: Optional[str] = None,
                no_transfers: bool = False, slow: bool = False):
    """travel_time – połączenie z rozkładu ZTM (GTFS) albo szacunek z odległości, gdy rozkładu brak.

    Podaj arrive_by (ISO, „na którą”) albo depart_at (ISO, „wychodzę o”). Narzędzie także dla agenta głosowego.
    """
    now = datetime.now(transit.TZ)
    arr = datetime.fromisoformat(arrive_by) if arrive_by else None
    dep = datetime.fromisoformat(depart_at) if depart_at else (arr - timedelta(hours=2) if arr else now)
    if dep.tzinfo is None:
        dep = dep.replace(tzinfo=transit.TZ)
    if arr is not None and arr.tzinfo is None:
        arr = arr.replace(tzinfo=transit.TZ)
    a = {"lat": from_lat, "lon": from_lon}
    b = {"lat": to_lat, "lon": to_lon}
    leg = planner._leg(a, b, depart_after=dep, arrive_by=arr,
                       profile={"needs": {"no_transfers": no_transfers}}, slow=slow)
    if leg["transit_status"] == "loading":  # zapytanie z zewnątrz może chwilę poczekać na rozkład
        transit.get_day(dep.date().isoformat(), wait=True)
        leg = planner._leg(a, b, depart_after=dep, arrive_by=arr,
                           profile={"needs": {"no_transfers": no_transfers}}, slow=slow)
    return leg


@app.get("/api/street")
def street(from_lat: float, from_lon: float, to_lat: float, to_lon: float, mode: str = "foot"):
    """Jeden odcinek po ulicach (pieszo / autem) – do rysowania; None -> 404 i UI zostawia linię szacunkową."""
    if mode not in ("foot", "car"):
        raise HTTPException(400, "mode: foot | car")
    r = streets.route(mode, (from_lat, from_lon), (to_lat, to_lon))
    if not r:
        raise HTTPException(404, "Serwer tras niedostępny")
    return r


@app.get("/api/live_route")
def live_route(from_lat: float, from_lon: float, to_lat: float, to_lon: float,
               arrive_by: Optional[str] = None, no_transfers: bool = False, slow: bool = False):
    """Trasa do pokazania na mapie na żywo (asystent głosowy): przejazd z rozkładu ZTM po kształtach tras,
    dojścia pieszo po ulicach (OSRM/OSM) i dla porównania trasa autem. Nic nie jest linią prostą, chyba że
    serwer tras nie odpowie – wtedy odcinek ma street=False i UI rysuje go jako szacunek."""
    from concurrent.futures import ThreadPoolExecutor

    leg = copy.deepcopy(travel_time(from_lat, from_lon, to_lat, to_lon, arrive_by=arrive_by,
                                    no_transfers=no_transfers, slow=slow))
    A, B = (from_lat, from_lon), (to_lat, to_lon)
    jobs = []  # (miejsce do wpisania ścieżki, tryb, od, do)
    if leg.get("transit"):
        legs = leg["transit"]["legs"]
        cur = A
        for i, l in enumerate(legs):
            if l["type"] == "ride":
                cur = tuple(l["path"][-1])
                continue
            nxt = next((x for x in legs[i + 1:] if x["type"] == "ride"), None)
            end = tuple(nxt["path"][0]) if nxt else B
            jobs.append((l, "foot", cur, end))
            cur = end
    else:
        jobs.append((leg, "foot", A, B))  # pieszo albo szacunek bez rozkładu: pokaż drogę pieszą
    car: dict = {}
    jobs.append((car, "car", A, B))
    with ThreadPoolExecutor(max_workers=6) as ex:
        res = list(ex.map(lambda j: streets.route(j[1], j[2], j[3]), jobs))
    for (target, mode, a, b), r in zip(jobs, res):
        target["street"] = r is not None
        target["path"] = r["path"] if r else [list(a), list(b)]
        if target is car:
            car.update(mode="auto", km=r["km"] if r else None, minutes=r["minutes"] if r else None,
                       estimated=True, source="OSRM / OpenStreetMap")
    leg["car"] = car
    leg["from"], leg["to"] = list(A), list(B)
    return leg


# ---------- asystent głosowy ElevenLabs ----------
# Klucz API zostaje na serwerze. Przeglądarka dostaje tylko jednorazowy podpisany adres rozmowy
# (agent prywatny) albo samo ID agenta (agent publiczny, gdy nie ma klucza).
ELEVEN_API = "https://api.elevenlabs.io/v1/convai/conversation/get-signed-url"


def _eleven_env() -> tuple[str, str]:
    return (os.getenv("ELEVENLABS_API_KEY") or "").strip(), (os.getenv("ELEVENLABS_AGENT_ID") or "").strip()


@app.get("/api/voice/config")
def voice_config():
    key, agent = _eleven_env()
    return {"configured": bool(agent), "auth": "signed" if key and agent else ("public" if agent else None)}


@app.get("/api/voice/session")
def voice_session():
    key, agent = _eleven_env()
    if not agent:
        raise HTTPException(503, "Asystent nieskonfigurowany: brak ELEVENLABS_AGENT_ID w .env")
    if not key:
        return {"agent_id": agent}
    try:
        r = httpx.get(ELEVEN_API, params={"agent_id": agent}, headers={"xi-api-key": key}, timeout=10)
    except httpx.HTTPError as ex:
        raise HTTPException(502, f"ElevenLabs niedostępny: {ex.__class__.__name__}")
    if r.status_code != 200:
        # nie przekazujemy dalej szczegółów odpowiedzi (mogą zawierać dane konta)
        raise HTTPException(502, f"ElevenLabs odrzucił żądanie (HTTP {r.status_code}) – sprawdź klucz i ID agenta")
    return {"signed_url": r.json().get("signed_url")}


@app.get("/api/geocode")
def geocode(q: str):
    """Punkt startowy wpisany ręcznie (przystanek / adres) -> współrzędne z Nominatim (tylko Gdańsk)."""
    res = geo.geocode(q)
    if not res:
        raise HTTPException(404, "Nie znaleziono w Gdańsku")
    geo.save_cache()
    return res


# ---------- frontend ----------
@app.middleware("http")
async def no_stale_frontend(request, call_next):
    """Przeglądarka zawsze sprawdza świeżość plików frontendu (szybkie iteracje bez twardego odświeżania)."""
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")

@app.get("/api/weather")
def weather_endpoint(date: Optional[str] = None, lat: Optional[float] = None, lon: Optional[float] = None,
                     from_hour: Optional[int] = None, to_hour: Optional[int] = None):
    """weather – prognoza godzinowa (Open-Meteo) dla Gdańska. Narzędzie dla UI i agenta ElevenLabs."""
    day = date or datetime.now(transit.TZ).date().isoformat()
    w = weather.get_day(day, lat=lat, lon=lon)
    if w.get("available") and (from_hour is not None or to_hour is not None):
        lo = 0 if from_hour is None else from_hour
        hi = 23 if to_hour is None else to_hour
        w = {**w, "hours": {k: v for k, v in w["hours"].items() if lo <= int(k) <= hi}}
    return w