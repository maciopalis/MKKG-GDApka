"""API „Gdańsk na dziś”. Te same endpointy posłużą jako narzędzia agenta ElevenLabs.

Uruchom:  uvicorn backend.main:app --reload   ->  http://localhost:8000
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import commands, geo, planner, scoring, transit

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE = DATA / "state"
FRONTEND = ROOT / "frontend"

app = FastAPI(title="Gdańsk na dziś – API")

# ---------- dane (snapshot + automatyczne odświeżanie w tle) ----------
EVENTS: dict[str, dict] = {}
DISTRICTS: list[dict] = []
_snapshot: dict = {"events": []}
_data_lock = threading.Lock()
REFRESH = {"running": False, "last_error": None, "last_run": None}
# Co ile godzin pobierać świeże dane ze źródeł (0 = wyłączone, np. na demo bez internetu).
REFRESH_HOURS = float(os.getenv("REFRESH_HOURS", "6"))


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
    budget: Optional[float] = None  # na jedno wyjście; None = bez limitu
    monthly_budget: Optional[float] = None
    discounts: list[str] = []  # student | kmg | senior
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


@app.get("/api/session/{sid}/cards")
def next_cards(sid: str, n: int = 8):
    """search / next_cards – najlepiej dopasowane, jeszcze nieoglądane wydarzenia."""
    s = _session(sid)
    prof, prefs = s["profile"], s["prefs"]
    ranked = []
    for e in EVENTS.values():
        if e["id"] in s["swipes"]:
            continue
        r = scoring.score(e, prof, prefs)
        if r is None:
            continue
        ranked.append((r[0], r[1], e))
    ranked.sort(key=lambda x: -x[0])
    cards = []
    for sc, reasons, e in ranked[:n]:
        a = scoring.annotate(e, prof)
        a["score"] = round(sc, 2)
        a["reasons"] = reasons
        cards.append(a)
    return {"cards": cards, "remaining": max(0, len(ranked) - n)}


class SwipeIn(BaseModel):
    event_id: str
    liked: bool


@app.post("/api/session/{sid}/swipe")
def swipe(sid: str, body: SwipeIn):
    s = _session(sid)
    e = _event(body.event_id)  # walidacja: ID musi istnieć w bazie
    with _lock:
        prev = s["swipes"].pop(e["id"], None)  # pop + wstawienie: ostatni swipe zawsze na końcu (dla „cofnij”)
        if prev is not None:
            scoring.learn(s["prefs"], e, prev, delta=-1)
        s["swipes"][e["id"]] = body.liked
        scoring.learn(s["prefs"], e, body.liked)
        _persist()
    return {"ok": True, "liked_count": sum(1 for v in s["swipes"].values() if v)}


@app.post("/api/session/{sid}/reset_swipes")
def reset_swipes(sid: str):
    """„Zacznij od nowa” – czyści swipe'y, wyuczone preferencje i zmiany planu. Profil zostaje."""
    s = _session(sid)
    with _lock:
        s["swipes"], s["prefs"] = {}, {}
        s.pop("plan", None)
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
        if eid in EVENTS:
            scoring.learn(s["prefs"], EVENTS[eid], liked, delta=-1)
        _persist()
    event = scoring.annotate(EVENTS[eid], s["profile"]) if eid in EVENTS else None
    return {"event_id": eid, "liked": liked, "event": event,
            "liked_count": sum(1 for v in s["swipes"].values() if v)}


@app.get("/api/session/{sid}/liked")
def liked(sid: str):
    s = _session(sid)
    items = [scoring.annotate(EVENTS[eid], s["profile"]) for eid, v in s["swipes"].items() if v and eid in EVENTS]
    items.sort(key=lambda e: (e.get("start") or e.get("date_from") or "9999"))
    return {"events": items}


# ---------- plan (stan po stronie serwera, żeby UI i agent głosowy widzieli to samo) ----------

def _plan_state(s: dict) -> dict:
    st = s.get("plan") or {}
    st.setdefault("kind", "day")
    st.setdefault("exclude_ids", [])
    st.setdefault("overrides", {})
    s["plan"] = st
    return st


def _effective_profile(s: dict) -> dict:
    prof = copy.deepcopy(s["profile"])
    o = _plan_state(s)["overrides"]
    when = prof.setdefault("when", {})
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
    plan = planner.build_plan(liked_events, _effective_profile(s), s["prefs"], kind=st["kind"],
                              exclude_ids=set(st["exclude_ids"]), extra_pool=unseen)
    plan["state"] = {
        "kind": st["kind"], "overrides": st["overrides"],
        "excluded": [{"id": i, "title": EVENTS[i]["title"]} for i in st["exclude_ids"] if i in EVENTS],
    }
    return plan


class PlanIn(BaseModel):
    kind: Optional[str] = None  # day | evening; None = bez zmiany


@app.post("/api/session/{sid}/plan")
def make_plan(sid: str, body: PlanIn = PlanIn()):
    """plan_day / plan_evening – harmonogram z polubionych: bez nakładania, z dojazdem i przerwami."""
    s = _session(sid)
    if body.kind is not None:
        if body.kind not in ("day", "evening"):
            raise HTTPException(400, "kind musi być 'day' albo 'evening'")
        _plan_state(s)["kind"] = body.kind
    plan = _build(s)
    with _lock:
        _persist()
    return plan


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
            if kind == "reset":
                st["exclude_ids"], st["overrides"] = [], {}
                applied.append({"op": "reset"})
            elif kind == "near":
                travels = [e["travel"]["minutes"] for e in _planned_events(plan) if e.get("travel")]
                current = o.get("max_travel_min") or (max(travels) if travels else 25)
                o["max_travel_min"] = max(8, current - 5)
                applied.append({"op": "near", "value": o["max_travel_min"]})
            elif kind == "set_to":
                o["to"] = op["time"]
                applied.append({"op": "set_to", "value": op["time"]})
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
                if e["id"] not in st["exclude_ids"]:
                    st["exclude_ids"].append(e["id"])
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
            elif kind == "add":
                if plan["suggestions"]:
                    new = plan["suggestions"][0]["event"]
                    _like(s, new["id"])
                    applied.append({"op": "add", "title": new["title"]})
                else:
                    applied.append({"op": "add_none"})
        _persist()
    return {"understood": True, "applied": applied, "plan": _build(s)}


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
