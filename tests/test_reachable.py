"""Propozycje tylko na wydarzenia, na które zdążysz dojechać (#team-fixes A) i jedna pinezka na seans (E)."""
from datetime import datetime, timedelta

from backend import scoring
from scrapers.base import TZ

OLIWA = {"name": "Oliwa", "lat": 54.4088, "lon": 18.5568}
CENTRUM = (54.3496, 18.6525)  # Długi Targ – ok. 10 km od Oliwy


def _ev(start, end=None, lat=CENTRUM[0], lon=CENTRUM[1]):
    return {"id": "x", "title": "Test", "start": start.isoformat(), "end": end.isoformat() if end else None,
            "lat": lat, "lon": lon}


def _profile(start=OLIWA):
    return {"start": start, "needs": {}}


def test_event_at_window_start_far_away_is_unreachable():
    w_start = (datetime.now(TZ) + timedelta(days=1)).replace(hour=22, minute=0, second=0, microsecond=0)
    now = datetime.now(TZ)
    # okno od 22:00, wydarzenie o 22:00 na drugim końcu miasta – nie zdążysz
    assert not scoring.reachable(_ev(w_start), _profile(), w_start, w_start, now)
    # to samo wydarzenie godzinę później – zdążysz
    assert scoring.reachable(_ev(w_start + timedelta(hours=1)), _profile(), w_start + timedelta(hours=1), w_start, now)


def test_event_next_door_is_reachable_immediately():
    w_start = (datetime.now(TZ) + timedelta(days=1)).replace(hour=22, minute=0, second=0, microsecond=0)
    near = {"name": "Centrum", "lat": CENTRUM[0] + 0.001, "lon": CENTRUM[1]}
    st = w_start + timedelta(minutes=10)
    assert scoring.reachable(_ev(st), _profile(near), st, w_start, datetime.now(TZ))


def test_long_event_can_be_joined_later():
    w_start = (datetime.now(TZ) + timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    # wystawa od 18:00 do 21:00 – zaczyna się, zanim dojedziesz, ale trwa dalej
    e = _ev(w_start, end=w_start + timedelta(hours=3))
    assert scoring.reachable(e, _profile(), w_start, w_start, datetime.now(TZ))


def test_missing_location_is_not_rejected():
    w_start = (datetime.now(TZ) + timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    e = _ev(w_start, lat=None, lon=None)
    assert scoring.reachable(e, _profile(), w_start, w_start, datetime.now(TZ))  # brak danych ≠ „nie zdążysz”
    assert scoring.reachable(_ev(w_start), {"start": {}}, w_start, w_start, datetime.now(TZ))


def test_explore_map_one_pin_per_event_per_day(api):
    client, m = api
    r = client.get("/api/events", params={"days": 7}).json()
    keys = [(m._series(e), (e.get("start") or "")[:10]) for e in r["events"] if e.get("start")]
    assert len(keys) == len(set(keys)), "to samo wydarzenie tego samego dnia ma kilka pinezek"
    for e in r["events"]:
        for tm in e.get("other_times", []):
            assert len(tm) == 5 and tm[2] == ":"
