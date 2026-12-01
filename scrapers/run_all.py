"""Odświeżenie danych: wszystkie źródła -> wspólny format -> geokodowanie -> data/snapshot.json.

Uruchom:  python -m scrapers.run_all            (7 dni z Trójmiasto.pl)
          python -m scrapers.run_all --days 3
"""
from __future__ import annotations

import argparse
import json
import os
import re
import unicodedata
from datetime import date
from pathlib import Path

from backend import geo
from backend.models import Accessibility, Event
from scrapers import gak, gdansk_pl, nck, osm_access, pg, trojmiasto, venues
from scrapers.base import DATA, now_iso

SNAPSHOT = DATA / "snapshot.json"
DISTRICTS = DATA / "districts.json"

# Punkty startowe do ankiety. Nazwy dzielnic / osiedli Gdańska; współrzędne z Nominatim (OSM).
START_PLACES = [
    "Śródmieście", "Główne Miasto", "Wrzeszcz", "Oliwa", "Przymorze", "Zaspa", "Żabianka", "Brzeźno",
    "Nowy Port", "Letnica", "Stogi", "Orunia", "Chełm", "Morena", "Piecki-Migowo", "Suchanino",
    "Siedlce", "Ujeścisko", "Łostowice", "Jasień", "Osowa", "Matarnia", "Brętowo", "Strzyża",
    "Jelitkowo", "Wyspa Sobieszewska", "Kokoszki", "Orunia Górna", "Przeróbka", "Aniołki",
]


def _norm(title: str) -> str:
    t = unicodedata.normalize("NFKD", title.lower())
    t = "".join(c for c in t if c.isalnum())
    return t[:22]


# Odwołane wydarzenia: organizator często zmienia tylko tytuł („Wykład odwołany”), a status w danych
# źródła zostaje „zaplanowane”. Sprawdzamy wyłącznie tytuł – w opisach zdarzają się fałszywe trafienia.
# „odwołanie” (np. tytuł wystawy) nie pasuje: łapiemy tylko odwołany/-a/-e/-o.
_CANCELLED_RE = re.compile(r"\b(odwołan[ayeo]|cancell?ed)\b", re.IGNORECASE)


def _key(text: str) -> str:
    return _norm(text.replace("ł", "l").replace("Ł", "L"))  # NFKD nie zamienia „ł” na „l”


def drop_cancelled(events: list[Event]) -> tuple[list[Event], list[Event]]:
    """Pomija odwołane wydarzenia i ich kopie z innych źródeł. Zwraca (zostają, pominięte)."""
    cancelled = [e for e in events if _CANCELLED_RE.search(e.title or "")]
    if not cancelled:
        return events, []
    # Adres strony na Trójmiasto.pl zachowuje oryginalny tytuł („Kim-byl-Henryk-…-imp604475.html”),
    # więc ta sama impreza w innym źródle (pod starym tytułem, tego samego dnia) też wypada.
    originals = set()
    for e in cancelled:
        m = re.search(r"/([^/]+)-imp\d+\.html", e.source_url)
        if m:
            originals.add((e.date_from, _key(m.group(1).replace("-", " "))))
    ids = {e.id for e in cancelled}
    copies = [e for e in events if e.id not in ids and (e.date_from, _key(e.title or "")) in originals]
    removed = {e.id for e in cancelled + copies}
    return [e for e in events if e.id not in removed], cancelled + copies


def dedupe(events: list[Event]) -> list[Event]:
    """To samo wydarzenie z kilku źródeł -> jeden rekord (preferujemy ten z ceną)."""
    def richness(e: Event) -> int:
        return sum(x is not None for x in (e.price_min, e.address, e.start, e.description))

    groups: dict[tuple, list[Event]] = {}
    for e in events:
        key = (e.date_from, e.date_to or e.date_from, e.start, _key(e.title))
        groups.setdefault(key, []).append(e)
    out = []
    for group in groups.values():
        # Zachowujemy istniejący identyfikator wydarzenia, jeśli NCK potwierdza drugi wpis.
        group.sort(key=lambda e: (e.source != nck.SOURCE, richness(e)), reverse=True)
        best = group[0]
        for other in group[1:]:
            if other.source_url not in best.other_sources and other.source != best.source:
                best.other_sources.append(other.source_url)
            for url in other.other_sources:
                if url != best.source_url and url not in best.other_sources:
                    best.other_sources.append(url)
            if best.venue_name is None and other.venue_name:
                best.venue_name = other.venue_name
            if best.address is None and other.address:
                best.address = other.address
            if best.end is None and best.start and other.end:
                best.end = other.end
        out.append(best)
    return out


def enrich_geo(events: list[Event]) -> None:
    ok = 0
    for i, e in enumerate(events):
        res = None if e.source == nck.SOURCE and not e.address else geo.locate(e.address, e.venue_name)
        if res:
            e.lat, e.lon, e.district, e.geo_source = res["lat"], res["lon"], res["district"], "nominatim (OSM)"
            e.osm_url = res.get("osm_url")
            ok += 1
        if i % 25 == 0:
            geo.save_cache()
    geo.save_cache()
    print(f"[geo] zlokalizowano {ok}/{len(events)}")


def build_districts() -> list[dict]:
    out = []
    for name in START_PLACES:
        res = geo.geocode(f"{name}, Gdańsk")
        if res:
            out.append({"name": name, "lat": res["lat"], "lon": res["lon"], "osm_url": res.get("osm_url")})
    geo.save_cache()
    DISTRICTS.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[geo] punkty startowe: {len(out)}")
    return out


def _previous_events() -> list[dict]:
    if not SNAPSHOT.exists():
        return []
    try:
        return json.loads(SNAPSHOT.read_text(encoding="utf-8"))["events"]
    except (json.JSONDecodeError, KeyError):
        return []


def main(days: int) -> None:
    previous = _previous_events()
    today = date.today().isoformat()
    all_events: list[Event] = []
    sources = [("trojmiasto.pl", lambda: trojmiasto.scrape(days=days)), ("gak.gda.pl", gak.scrape), ("gdansk.pl", gdansk_pl.scrape),
               ("pg.edu.pl", pg.scrape), (nck.SOURCE, lambda: nck.scrape(days=days))]
    for name, fn in sources:
        try:
            got = fn()
        except Exception as ex:  # jedno źródło nie może zatrzymać reszty
            print(f"[{name}] BŁĄD: {ex}")
            got = []
        if not got:
            # Źródło nie odpowiedziało -> zostawiamy jego wcześniejsze, wciąż aktualne rekordy (z oryginalnym fetched_at).
            kept = [Event(**e) for e in previous if e["source"] == name and (e.get("date_to") or e.get("date_from") or "") >= today]
            print(f"[{name}] brak nowych danych – zostawiam {len(kept)} rekordów z poprzedniego pobrania")
            got = kept
        all_events += got
    all_events, cancelled = drop_cancelled(all_events)
    if cancelled:
        print(f"[run_all] pominięto {len(cancelled)} odwołanych: " + "; ".join(f"{e.source}: {e.title[:40]}" for e in cancelled))
    events = dedupe(all_events)
    print(f"[run_all] {len(all_events)} -> {len(events)} po deduplikacji")
    enrich_geo(events)
    venue_access: dict[str, Accessibility] = {}
    osm_access.enrich_accessibility(events, venue_access=venue_access)
    catalog = venues.build_catalog(events, venue_access)
    build_districts()
    # Zapis atomowy: serwer czytający snapshot nigdy nie zobaczy połowy pliku.
    tmp = SNAPSHOT.with_suffix(".tmp")
    snapshot = {
        "generated_at": now_iso(),
        "events": [e.model_dump() for e in events],
        "venues": {key: venue.model_dump() for key, venue in catalog.items()},
    }
    tmp.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    os.replace(tmp, SNAPSHOT)
    print(f"[run_all] zapisano {SNAPSHOT}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    main(ap.parse_args().days)
