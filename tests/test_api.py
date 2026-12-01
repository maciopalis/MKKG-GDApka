"""Cały przepływ przez API na prawdziwym snapshocie: profil → karty → swipe → plan → zmiana planu.

Sprawdza też zasady z zadania: każde wydarzenie ma link do źródła, ID musi istnieć w bazie.
"""
from collections import Counter
from datetime import datetime

import pytest

from scrapers.base import TZ


@pytest.fixture
def busy_day(api):
    """Dzień ze snapshotu z największą liczbą wydarzeń z godziną (najlepiej od jutra)."""
    _, m = api
    today = datetime.now(TZ).date().isoformat()
    days = Counter(e["date_from"] for e in m.EVENTS.values() if e.get("start") and e["date_from"] and e["date_from"] > today)
    if not days:
        pytest.skip("snapshot nie ma wydarzeń w przyszłości – odśwież dane: python -m scrapers.run_all")
    return days.most_common(1)[0][0]


def make_session(client, m, day, **extra):
    d = next(x for x in m.DISTRICTS if x["name"] == "Wrzeszcz")
    prof = {"interests": ["muzyka", "spotkania_ludzie"], "when": {"date": day, "from": "10:00", "to": "23:00"},
            "start": {"name": d["name"], "lat": d["lat"], "lon": d["lon"]}, "budget": None, "needs": {}}
    prof.update(extra)
    return client.post("/api/session", json=prof).json()["session_id"]


def test_meta_and_frontend(api):
    client, m = api
    assert client.get("/").status_code == 200
    meta = client.get("/api/meta").json()
    assert meta["events"] > 0 and len(meta["sources"]) >= 3  # B1: co najmniej 3 źródła


def test_every_event_has_source_link(api):
    _, m = api
    assert all(e.get("source_url", "").startswith("http") for e in m.EVENTS.values())


def test_full_flow(api, busy_day):
    client, m = api
    sid = make_session(client, m, busy_day)
    cards = client.get(f"/api/session/{sid}/cards?n=6").json()["cards"]
    assert cards, "brak propozycji na wybrany dzień"
    for c in cards:
        assert c["source_url"] and c["date_from"] <= busy_day <= (c["date_to"] or c["date_from"])
        assert client.post(f"/api/session/{sid}/swipe", json={"event_id": c["id"], "liked": True}).status_code == 200

    liked = client.get(f"/api/session/{sid}/liked").json()["events"]
    assert len(liked) == len(cards)

    plan = client.post(f"/api/session/{sid}/plan", json={"kind": "day"}).json()
    assert plan["event_count"] >= 1
    events = [it for it in plan["items"] if it["type"] == "event"]
    for a, b in zip(events, events[1:]):
        assert a["end"] <= b["start"], "plan bez nakładania"

    r = client.post(f"/api/session/{sid}/plan/modify", json={"command": "bez wieczoru"}).json()
    assert r["understood"] and r["plan"]["window"]["to"][11:16] == "18:00"
    r = client.post(f"/api/session/{sid}/plan/modify", json={"command": "od nowa"}).json()
    assert r["understood"] and not r["plan"]["state"]["excluded"]


def test_swap_alternative(api, busy_day):
    client, m = api
    sid = make_session(client, m, busy_day)
    for c in client.get(f"/api/session/{sid}/cards?n=10").json()["cards"]:
        client.post(f"/api/session/{sid}/swipe", json={"event_id": c["id"], "liked": True})
    plan = client.post(f"/api/session/{sid}/plan", json={"kind": "day"}).json()
    alts = [u for u in plan["unscheduled"] if u["reason"] == "conflict" and u.get("conflict_with_id")]
    if not alts:
        pytest.skip("w tym dniu brak kolidujących propozycji")
    keep, drop = alts[0]["event"]["id"], alts[0]["conflict_with_id"]
    r = client.post(f"/api/session/{sid}/plan/modify", json={"ops": [{"op": "swap", "keep": keep, "drop": drop}]}).json()
    planned = [it["event"]["id"] for it in r["plan"]["items"] if it["type"] == "event"]
    assert keep in planned and drop not in planned


def test_undo_and_unknown_id(api, busy_day):
    client, m = api
    sid = make_session(client, m, busy_day)
    card = client.get(f"/api/session/{sid}/cards?n=1").json()["cards"][0]
    client.post(f"/api/session/{sid}/swipe", json={"event_id": card["id"], "liked": True})
    assert client.post(f"/api/session/{sid}/undo").json()["event_id"] == card["id"]
    assert client.post(f"/api/session/{sid}/undo").status_code == 409  # nie ma czego cofnąć
    # ID spoza bazy jest odrzucane (zasada: AI/klient nie może wskazać wymyślonego wydarzenia)
    assert client.post(f"/api/session/{sid}/swipe", json={"event_id": "zmyslone:1", "liked": True}).status_code == 404


def test_custom_budget_is_accepted(api, busy_day):
    client, m = api
    sid = make_session(client, m, busy_day, budget=35)
    assert m.SESSIONS[sid]["profile"]["budget"] == 35
