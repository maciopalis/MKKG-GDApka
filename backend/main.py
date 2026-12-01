"""API „Gdańsk na dziś”. Te same endpointy posłużą jako narzędzia agenta ElevenLabs.

Uruchom:  uvicorn backend.main:app --reload   ->  http://localhost:8000
"""
from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import geo, planner, scoring

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE = DATA / "state"
FRONTEND = ROOT / "frontend"

app = FastAPI(title="Gdańsk na dziś – API")

# ---------- dane ----------
_snapshot = json.loads((DATA / "snapshot.json").read_text(encoding="utf-8")) if (DATA / "snapshot.json").exists() else {"events": []}
EVENTS: dict[str, dict] = {e["id"]: e for e in _snapshot["events"]}
DISTRICTS = json.loads((DATA / "districts.json").read_text(encoding="utf-8")) if (DATA / "districts.json").exists() else []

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
    with _lock:
        s["profile"] = _profile_dict(profile)
        _persist()
    return {"ok": True}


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
        s["swipes"][e["id"]] = body.liked
        scoring.learn(s["prefs"], e, body.liked)
        _persist()
    return {"ok": True, "liked_count": sum(1 for v in s["swipes"].values() if v)}


@app.post("/api/session/{sid}/reset_swipes")
def reset_swipes(sid: str):
    s = _session(sid)
    with _lock:
        s["swipes"], s["prefs"] = {}, {}
        _persist()
    return {"ok": True}


@app.get("/api/session/{sid}/liked")
def liked(sid: str):
    s = _session(sid)
    items = [scoring.annotate(EVENTS[eid], s["profile"]) for eid, v in s["swipes"].items() if v and eid in EVENTS]
    items.sort(key=lambda e: (e.get("start") or e.get("date_from") or "9999"))
    return {"events": items}


class PlanIn(BaseModel):
    kind: str = "day"  # day | evening
    exclude_ids: list[str] = []


@app.post("/api/session/{sid}/plan")
def make_plan(sid: str, body: PlanIn):
    """plan_day / plan_evening – harmonogram z polubionych: bez nakładania, z dojazdem i przerwami."""
    if body.kind not in ("day", "evening"):
        raise HTTPException(400, "kind musi być 'day' albo 'evening'")
    s = _session(sid)
    for eid in body.exclude_ids:
        _event(eid)  # walidacja ID
    liked_events = [EVENTS[eid] for eid, v in s["swipes"].items() if v and eid in EVENTS]
    unseen = [e for eid, e in EVENTS.items() if eid not in s["swipes"]]
    plan = planner.build_plan(liked_events, s["profile"], s["prefs"], kind=body.kind,
                              exclude_ids=set(body.exclude_ids), extra_pool=unseen)
    with _lock:
        s["plan"] = {"kind": body.kind, "exclude_ids": body.exclude_ids}
        _persist()
    return plan


@app.post("/api/plan_evening/{sid}")
def plan_evening(sid: str):
    return make_plan(sid, PlanIn(kind="evening"))


@app.post("/api/plan_day/{sid}")
def plan_day(sid: str):
    return make_plan(sid, PlanIn(kind="day"))


@app.get("/api/events/{eid}")
def event(eid: str):
    return _event(eid)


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
