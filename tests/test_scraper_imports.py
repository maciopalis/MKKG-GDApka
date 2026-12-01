from datetime import date
from pathlib import Path

from backend.models import Accessibility
from scrapers import nck, trojmiasto, venues
from scrapers.run_all import dedupe

FIXTURES = Path(__file__).parent / "fixtures"
FETCHED_AT = "2026-12-01T10:00:00+00:00"
DAY = "2026-12-03"


def _html(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def _nck():
    return nck.parse_calendar(_html("nck_calendar.html"), FETCHED_AT)[0]


def _trojmiasto():
    return trojmiasto.parse_listing(_html("trojmiasto_listing.html"), DAY, FETCHED_AT)


def test_separate_occurrences_across_days_and_times(monkeypatch):
    monkeypatch.setattr(nck, "fetch", lambda *args, **kwargs: _html("nck_calendar.html"))
    events = nck.scrape(days=2, start=date.fromisoformat(DAY))
    screenings = [e for e in events if e.title == "Seans filmowy"]
    assert {e.start for e in screenings} == {
        "2026-12-03T16:00:00+01:00", "2026-12-03T18:00:00+01:00", "2026-12-04T17:00:00+01:00",
    }
    assert len({e.id for e in screenings}) == 3
    assert {e.date_from for e in screenings} == {"2026-12-03", "2026-12-04"}
    assert all("Ustce" not in (e.venue_name or "") for e in events)


def test_time_range_retains_end_and_source():
    event = _nck()[0]
    assert event.start == "2026-12-03T12:00:00+01:00"
    assert event.end == "2026-12-03T15:00:00+01:00"
    assert event.source_url == "https://www.nck.org.pl/pl/wydarzenie/7001/spotkanie"
    assert event.is_free is True


def test_missing_venue_is_not_invented():
    event = _trojmiasto()[1]
    assert event.venue_name is None and event.address is None
    assert venues.build_catalog([event], {}) == {}
    assert event.venue_id is None


def test_duplicate_from_two_sources_keeps_both_links():
    other = _trojmiasto()[0]
    nck_event = _nck()[0]
    events = dedupe([nck_event, other])
    assert [e.id for e in events] == [other.id]
    assert events[0].source_url == other.source_url
    assert events[0].other_sources == [nck_event.source_url]
    assert events[0].address == nck_event.address
    assert events[0].end == nck_event.end


def test_catalog_combines_confirmed_venue_aliases_with_osm_provenance():
    first = _nck()[0]
    second = first.model_copy(update={
        "id": "copy", "venue_name": "NCK", "address": "ul. Korzenna 33/35, 80-851 Gdańsk",
        "lat": 54.35, "lon": 18.65, "geo_source": "nominatim (OSM)",
    })
    elsewhere = first.model_copy(update={"id": "elsewhere", "address": "Korzenna 4, Gdańsk"})
    access = Accessibility(step_free=True, source_url="https://www.openstreetmap.org/way/1")
    first.accessibility = Accessibility(induction_loop=True, source_url=first.source_url)
    catalog = venues.build_catalog([first, second, elsewhere], {second.id: access})
    assert first.venue_id == second.venue_id != elsewhere.venue_id
    venue = catalog[first.venue_id]
    assert venue.name == "Ratusz Staromiejski"
    assert (venue.lat, venue.lon) == (54.35, 18.65)
    assert venue.accessibility.step_free is True
    assert venue.accessibility.source_url == access.source_url
    assert venue.accessibility.induction_loop is None


def test_catalog_endpoint_accepts_a_snapshot_without_venues(api, monkeypatch):
    client, app_module = api
    monkeypatch.setattr(app_module, "_snapshot", {"events": []})
    response = client.get("/api/venues")
    assert response.status_code == 200
    assert response.json() == {"venues": []}


def test_trojmiasto_reads_category_listings(monkeypatch):
    """#17: listing dzienny ma ~2 strony, więc pobieramy też listingi kategorii."""
    asked = []

    def fake_fetch(url, params=None, **_):
        asked.append(url)
        return _html("trojmiasto_listing.html") if "/imprezy/koncerty/" in url else "<html></html>"

    monkeypatch.setattr(trojmiasto, "fetch", fake_fetch)
    monkeypatch.setattr(trojmiasto, "_enrich_ticket_prices", lambda *a, **k: None)
    events = trojmiasto.scrape(days=1, start=date.fromisoformat(DAY))
    assert trojmiasto.CATEGORY_URL.format(cat="koncerty", day=DAY) in asked
    assert {e.id for e in events} == {e.id for e in _trojmiasto()}
