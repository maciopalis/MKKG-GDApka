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


# ---------- #43: nieudana zmiana planu i wykluczenia per dzień ----------

def _planned_ids(plan):
    return [it["event"]["id"] for it in plan["items"] if it["type"] == "event"]


def test_failed_near_keeps_plan(api, busy_day):
    """„Coś bliżej” do skutku: gdy nic by się nie zmieściło, plan i ustawienia zostają, jest komunikat."""
    client, m = api
    d = next(x for x in m.DISTRICTS if x["name"] == "Wyspa Sobieszewska")  # daleko od większości wydarzeń
    prof = {"interests": ["muzyka"], "when": {"date": busy_day, "from": "10:00", "to": "23:00"},
            "start": {"name": d["name"], "lat": d["lat"], "lon": d["lon"]}, "budget": None, "needs": {}}
    sid = client.post("/api/session", json=prof).json()["session_id"]
    for c in client.get(f"/api/session/{sid}/cards?n=6").json()["cards"]:
        client.post(f"/api/session/{sid}/swipe", json={"event_id": c["id"], "liked": True})
    plan = client.post(f"/api/session/{sid}/plan", json={"kind": "day"}).json()
    if not plan["event_count"]:
        pytest.skip("brak planu do zawężania w tym dniu")
    for _ in range(30):  # limit spada o 5 min, od ok. 110 min do min. 8
        before_ids, before_limit = _planned_ids(plan), plan["state"]["overrides"].get("max_travel_min")
        r = client.post(f"/api/session/{sid}/plan/modify", json={"command": "coś bliżej"}).json()
        if r["applied"][0]["op"] == "kept":
            assert r["applied"][0]["reason"] == "near" and "plan" in r["applied"][0]["message"]
            assert _planned_ids(r["plan"]) == before_ids, "plan zostaje bez zmian"
            assert r["plan"]["state"]["overrides"].get("max_travel_min") == before_limit
            return
        plan = r["plan"]
        if r["plan"]["state"]["overrides"].get("max_travel_min") == 8:
            pytest.skip("plan mieści się nawet przy 8 min – nie da się zawęzić do pustego")
    pytest.fail("„coś bliżej” nigdy nie trafiło na pusty plan")


def test_free_with_only_paid_events_keeps_plan(api, busy_day):
    client, m = api
    paid = [e for e in m.EVENTS.values() if e["date_from"] == busy_day == e.get("date_to") and e.get("start")
            and (e.get("price_min") or 0) > 0 and e.get("lat")][:3]
    if not paid:
        pytest.skip("brak płatnych wydarzeń z godziną w tym dniu")
    sid = make_session(client, m, busy_day)
    for e in paid:
        client.post(f"/api/session/{sid}/swipe", json={"event_id": e["id"], "liked": True})
    plan = client.post(f"/api/session/{sid}/plan", json={"kind": "day"}).json()
    if not plan["event_count"]:
        pytest.skip("płatne wydarzenia nie mieszczą się w oknie")
    r = client.post(f"/api/session/{sid}/plan/modify", json={"command": "za darmo"}).json()
    assert r["applied"][0]["op"] == "kept" and r["applied"][0]["reason"] == "free"
    assert _planned_ids(r["plan"]) == _planned_ids(plan)
    assert not r["plan"]["state"]["overrides"].get("free_only")


def test_exclusions_are_per_day_but_settings_are_shared(api, busy_day):
    client, m = api
    sid = make_session(client, m, busy_day, when={"date": busy_day, "from": "10:00", "to": "23:00", "days": 2})
    for c in client.get(f"/api/session/{sid}/cards?n=6").json()["cards"]:
        client.post(f"/api/session/{sid}/swipe", json={"event_id": c["id"], "liked": True})
    plan = client.post(f"/api/session/{sid}/plan", json={"kind": "day", "date": busy_day}).json()
    if not plan["event_count"]:
        pytest.skip("brak planu w tym dniu")
    removed = client.post(f"/api/session/{sid}/plan/modify", json={"command": "usuń pierwszy"}).json()
    removed_id = removed["plan"]["state"]["excluded"][0]["id"]
    client.post(f"/api/session/{sid}/plan/modify", json={"command": "do 21:00"})

    day2 = plan["horizon"][1]
    p2 = client.post(f"/api/session/{sid}/plan", json={"date": day2}).json()
    assert p2["state"]["excluded"] == [], "wykluczenia z poprzedniego dnia nie przechodzą na nowy dzień"
    assert p2["window"]["to"][11:16] == "21:00", "godziny ustawione poleceniem są wspólne dla dni"

    p1 = client.post(f"/api/session/{sid}/plan", json={"date": busy_day}).json()
    assert [x["id"] for x in p1["state"]["excluded"]] == [removed_id], "wykluczenie zostaje w swoim dniu"


# ---------- #13: budżet miesięczny ----------

def test_monthly_budget_left_after_picks(api, busy_day):
    client, m = api
    paid = [e for e in m.EVENTS.values() if e["date_from"] == busy_day and (e.get("price_min") or 0) > 0][:2]
    if not paid:
        pytest.skip("brak płatnych wydarzeń w tym dniu")
    sid = make_session(client, m, busy_day, monthly_budget=300)
    for e in paid:
        client.post(f"/api/session/{sid}/swipe", json={"event_id": e["id"], "liked": True})
    b = client.get(f"/api/session/{sid}/budget").json()
    assert b["spent"] > 0
    assert b["monthly"] == {"budget": 300, "left": round(300 - b["spent"], 2)}


def test_no_monthly_budget_by_default(api, busy_day):
    client, m = api
    sid = make_session(client, m, busy_day)
    assert client.get(f"/api/session/{sid}/budget").json()["monthly"] is None


# ---------- „bez wieczoru”, gdy wolny czas zaczyna się wieczorem ----------

def test_no_evening_when_free_only_in_evening_keeps_plan(api, busy_day):
    client, m = api
    sid = make_session(client, m, busy_day, when={"date": busy_day, "from": "18:00", "to": "23:30"})
    before = client.post(f"/api/session/{sid}/plan", json={"kind": "day"}).json()
    r = client.post(f"/api/session/{sid}/plan/modify", json={"command": "bez wieczoru"}).json()
    assert r["applied"][0]["op"] == "kept" and r["applied"][0]["reason"] == "set_to"
    assert r["plan"]["window"] == before["window"], "okno nie zamienia się w dobę 18:00 → 18:00"


def test_until_after_midnight_still_extends_window(api, busy_day):
    client, m = api
    sid = make_session(client, m, busy_day, when={"date": busy_day, "from": "20:00", "to": "23:00"})
    r = client.post(f"/api/session/{sid}/plan/modify", json={"command": "do 2:00"}).json()
    assert r["applied"][0]["op"] == "set_to"
    assert r["plan"]["window"]["to"][11:16] == "02:00" and r["plan"]["window"]["to"][:10] > busy_day
