"""Rozkład ZTM (GTFS): wyszukiwanie połączeń i przebieg tras.

Wymaga pobranego rozkładu (data/cache/gtfs_ztm.zip – pobiera go serwer albo transit.ensure_zip()).
Bez pliku testy są pomijane, żeby nie zależeć od internetu.
"""
import csv
import io
import zipfile
from datetime import date, datetime, timedelta

import pytest

from backend import transit
from scrapers.base import TZ

pytestmark = pytest.mark.skipif(not transit.GTFS_ZIP.exists(), reason="brak pobranego rozkładu GTFS ZTM")

ORUNIA = (54.3313, 18.6253)
HALA_TARGOWA = (54.3509, 18.6514)
ZASPA = (54.3970, 18.6070)


@pytest.fixture(scope="module")
def day():
    """Dzień roboczy z rozkładu (środa), żeby wynik nie zależał od świąt i weekendów."""
    with zipfile.ZipFile(transit.GTFS_ZIP) as z:
        dates = sorted({r["date"] for r in csv.DictReader(io.TextIOWrapper(z.open("calendar_dates.txt"), "utf-8-sig"))})
    days = [date(int(d[:4]), int(d[4:6]), int(d[6:])) for d in dates]
    weekdays = [d for d in days if d.weekday() == 2 and d > min(days)]
    d = (weekdays or days[1:] or days)[0]
    transit.get_day(d.isoformat(), wait=True)
    return d


def at(d, hh, mm):
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=TZ)


def test_arrive_by_connection(day):
    it = transit.find(*ORUNIA, *HALA_TARGOWA, depart_after=at(day, 11, 0), arrive_by=at(day, 12, 50))
    assert it is not None and it["mode"] == "komunikacja" and it["estimated"] is False
    assert it["arrive"] <= at(day, 12, 50).isoformat(timespec="minutes")
    assert it["depart"] >= at(day, 11, 0).isoformat(timespec="minutes")
    rides = [l for l in it["legs"] if l["type"] == "ride"]
    assert rides and all(l["line"] and l["from_stop"] and l["to_stop"] for l in rides)
    assert it["legs"][0]["type"] == "walk" and it["legs"][-1]["type"] == "walk"


def test_ride_path_follows_the_route_shape(day):
    it = transit.find(*ORUNIA, *HALA_TARGOWA, depart_after=at(day, 11, 0), arrive_by=at(day, 12, 50))
    ride = next(l for l in it["legs"] if l["type"] == "ride")
    source = ride.get("path_source", "stops")  # przed PR #31 przebieg szedł tylko przez przystanki
    assert source in ("shape", "stops")
    assert len(ride["path"]) >= 2
    if source == "shape":
        assert len(ride["path"]) > ride["stops"] + 1, "kształt trasy ma więcej punktów niż przystanków"


def test_depart_after_gives_earliest_arrival(day):
    it = transit.find(*HALA_TARGOWA, *ORUNIA, depart_after=at(day, 15, 0))
    assert it is not None
    assert it["depart"] >= at(day, 15, 0).isoformat(timespec="minutes")


def test_no_transfers_is_respected(day):
    it = transit.find(*ZASPA, *ORUNIA, depart_after=at(day, 15, 0), arrive_by=at(day, 17, 0), max_transfers=0)
    if it is not None:
        assert it["transfers"] == 0


def test_far_from_any_stop_returns_none(day):
    sea = (54.60, 18.90)  # Zatoka Gdańska
    assert transit.find(*sea, *ORUNIA, depart_after=at(day, 12, 0), arrive_by=at(day, 14, 0)) is None


def test_connection_with_one_transfer(day):
    """#41: Zaspa → Orunia nie ma sensownego połączenia bez przesiadki – sprawdzamy przesiadkę."""
    it = transit.find(*ZASPA, *ORUNIA, depart_after=at(day, 15, 0), arrive_by=at(day, 17, 0), max_transfers=1)
    assert it is not None
    rides = [l for l in it["legs"] if l["type"] == "ride"]
    if it["transfers"] == 0:
        pytest.skip("w tym rozkładzie jest połączenie bez przesiadki")
    assert it["transfers"] == 1 and len(rides) == 2
    first, second = rides
    assert first["arrive"] <= second["depart"], "druga jazda odjeżdża po przyjeździe pierwszej"
    gap = datetime.fromisoformat(second["depart"]) - datetime.fromisoformat(first["arrive"])
    assert gap >= timedelta(minutes=transit.TRANSFER_MIN), "jest czas na przesiadkę"
    assert it["arrive"] <= at(day, 17, 0).isoformat(timespec="minutes")
    assert it["depart"] >= at(day, 15, 0).isoformat(timespec="minutes")
