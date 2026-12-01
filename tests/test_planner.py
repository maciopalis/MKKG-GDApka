"""Planer dnia (C1): brak nakładania, dojazd i przerwy, budżet, kolizje i „Zamiast tego możesz”.

Wydarzenia są sztuczne, ale w formacie z bazy – test sprawdza logikę planera, nie dane.
Dzień w przyszłości, żeby filtr „już się zaczęło” nie zależał od dzisiejszej godziny.
"""
import pytest

from backend import planner

DAY = "2030-06-12"
HOME = {"name": "Wrzeszcz", "lat": 54.3804, "lon": 18.6060}
# Punkty w odległości spaceru od siebie i od startu (dojazdy pieszo, bez rozkładu)
NEAR = [(54.3810, 18.6070), (54.3820, 18.6050), (54.3795, 18.6080), (54.3815, 18.6040)]


def ev(i, hh_mm, *, category="koncerty", title=None, price=0.0, end=None, at=0):
    lat, lon = NEAR[at]
    return {
        "id": f"t:{i}", "title": title or f"Wydarzenie {i}", "description": None,
        "start": f"{DAY}T{hh_mm}:00+02:00", "end": f"{DAY}T{end}:00+02:00" if end else None,
        "date_from": DAY, "date_to": DAY, "category": category, "tags": [],
        "lat": lat, "lon": lon, "venue_name": f"Miejsce {i}",
        "price_min": price, "price_max": price, "is_free": price == 0.0 if price is not None else None,
        "source": "test", "source_url": f"https://example.org/{i}",
    }


def profile(frm="12:00", to="23:00", budget=None, **needs):
    return {"interests": ["muzyka"], "when": {"date": DAY, "from": frm, "to": to},
            "start": HOME, "budget": budget, "needs": needs}


def plan_events(p):
    return [it for it in p["items"] if it["type"] == "event"]


def test_no_overlap_and_conflict_points_to_chosen(no_transit):
    a = ev("a", "18:00")            # koncert ~2 h → do 20:00
    b = ev("b", "18:30", at=1)      # koliduje z a
    c = ev("c", "21:00", at=2)      # mieści się po a
    p = planner.build_plan([a, b, c], profile(), {})
    chosen = plan_events(p)
    times = [(it["start"], it["end"]) for it in chosen]
    for (s1, e1), (s2, _) in zip(times, times[1:]):
        assert e1 <= s2, "punkty planu nie mogą się nakładać"
    ids = {it["event"]["id"] for it in chosen}
    assert len(ids) == 2 and "t:c" in ids
    conflict = [u for u in p["unscheduled"] if u["reason"] == "conflict"]
    assert len(conflict) == 1
    # #27: kolizja wie, z którym punktem planu przegrała („Zamiast tego możesz”)
    assert conflict[0]["conflict_with_id"] in ids


def test_travel_before_each_event_and_return_home(no_transit):
    p = planner.build_plan([ev("a", "14:00"), ev("b", "18:00", at=1)], profile(), {})
    kinds = [it["type"] for it in p["items"]]
    assert kinds[0] == "travel" and kinds[-1] == "travel"
    assert p["items"][-1].get("home") is True
    for i, it in enumerate(p["items"]):
        if it["type"] == "event":
            assert p["items"][i - 1]["type"] == "travel", "przed każdym wydarzeniem jest dojazd"
    assert "break" in kinds, "długa luka między punktami = jawna przerwa"


def test_pinned_alternative_wins(no_transit):
    a, b = ev("a", "18:00"), ev("b", "18:30", at=1)
    default = {it["event"]["id"] for it in plan_events(planner.build_plan([a, b], profile(), {}))}
    other = ({"t:a", "t:b"} - default).pop()
    pinned = planner.build_plan([a, b], profile(), {}, pinned_ids={other})
    assert {it["event"]["id"] for it in plan_events(pinned)} == {other}


def test_excluded_event_is_not_planned(no_transit):
    p = planner.build_plan([ev("a", "14:00"), ev("b", "18:00", at=1)], profile(), {}, exclude_ids={"t:a"})
    assert [it["event"]["id"] for it in plan_events(p)] == ["t:b"]


def test_budget_fit_drops_expensive(no_transit):
    cheap, pricey = ev("a", "14:00", price=10.0), ev("b", "18:00", price=60.0, at=1)
    p = planner.build_plan([cheap, pricey], profile(budget=30), {}, fit_budget=True)
    assert [it["event"]["id"] for it in plan_events(p)] == ["t:a"]
    assert any(u["event"]["id"] == "t:b" and u["reason"] == "over_budget" for u in p["unscheduled"])
    assert p["cost"]["total_known"] == 10.0


def test_unknown_price_is_not_guessed(no_transit):
    p = planner.build_plan([ev("a", "14:00", price=None)], profile(budget=50), {})
    assert p["cost"]["unknown_count"] == 1
    assert p["cost"]["total_known"] == 0
    assert p["cost"]["within_budget"] is None  # nie wiemy – nie udajemy, że się mieści


def test_ends_after_window_is_not_clipped(no_transit):
    # „bez wieczoru”: okno do 18:00, koncert 17:00 (~2 h) kończy się ok. 19:00 → nie mieści się
    p = planner.build_plan([ev("a", "17:00")], profile(to="18:00"), {})
    assert not plan_events(p)
    assert p["unscheduled"][0]["reason"] == "ends_too_late"


def test_known_end_from_source_is_used(no_transit):
    p = planner.build_plan([ev("a", "14:00", end="14:45")], profile(), {})
    it = plan_events(p)[0]
    assert it["end_estimated"] is False and it["end"].startswith(f"{DAY}T14:45")


def test_event_without_time_is_listed_separately(no_transit):
    e = ev("a", "14:00")
    e["start"] = None
    p = planner.build_plan([e], profile(), {})
    assert not plan_events(p)
    assert p["unscheduled"][0]["reason"] == "no_time"


@pytest.mark.parametrize("category, title, minutes", [
    ("wystawy, spotkania", "Wystawa Gdańsk szkicuje. Teatr, miasto, scena", 75),  # kategoria przed tytułem
    ("koncerty", "Jazz", 120),
    ("spektakle", "Opowieść", 120),
    (None, "Warsztaty ceramiki", 120),
    (None, "Coś innego", planner.DEFAULT_DURATION),
])
def test_duration_estimate(category, title, minutes):
    assert planner.estimate_duration({"category": category, "title": title}) == minutes


def test_rain_mode_offers_indoor_plan_b(no_transit):
    """C4: przy deszczu punkt nie pod dachem dostaje zamiennik pod dachem z tej samej luki czasowej."""
    outdoor = ev("a", "14:00")
    outdoor["indoor"] = False
    indoor = ev("b", "14:15", at=1)
    indoor["indoor"] = True
    p = planner.build_plan([outdoor], profile(), {}, extra_pool=[indoor], rain_mode=True)
    item = plan_events(p)[0]
    assert item["needs_plan_b"] is True
    assert [x["event"]["id"] if "event" in x else x.get("id") for x in item["plan_b"]] == ["t:b"]


def test_indoor_event_needs_no_plan_b(no_transit):
    e = ev("a", "14:00")
    e["indoor"] = True
    item = plan_events(planner.build_plan([e], profile(), {}, rain_mode=True))[0]
    assert item["needs_plan_b"] is False and item["plan_b"] == []


def test_no_timetable_connection_gives_map_link(no_transit):
    """#41: gdy rozkład nie ma połączenia, obok szacunku jest link do trasy (start → cel)."""
    far = dict(ev("far", "18:00"), lat=54.3313, lon=18.6253)  # Orunia – za daleko na spacer z Wrzeszcza
    p = planner.build_plan([far], profile(), {})
    to_event = p["items"][0]
    assert to_event["type"] == "travel" and to_event["mode"] != "pieszo"
    assert to_event["transit_status"] == "no_connection" and to_event["estimated"] is True
    url = to_event["map_url"]
    assert url.startswith("https://www.google.com/maps/dir/?api=1")
    assert "origin=54.38040,18.60600" in url and "destination=54.33130,18.62530" in url
    assert "travelmode=transit" in url


def test_walking_leg_has_no_map_link(no_transit):
    p = planner.build_plan([ev("a", "18:00")], profile(), {})
    assert p["items"][0]["mode"] == "pieszo" and "map_url" not in p["items"][0]
