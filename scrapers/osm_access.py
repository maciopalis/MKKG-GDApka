"""Wzbogacenie wydarzeń o bariery z OpenStreetMap (Overpass API) i cytaty ze źródła (C3).

Zasada: zero zgadywania. Brak tagu w OSM -> None ("brak danych").
Uruchomienie na istniejącym snapshocie:
    python -m scrapers.osm_access
    python -m scrapers.osm_access --lookup-venues   # dodatkowo szuka POI po nazwie miejsca (Nominatim 1/s)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path

import httpx

from backend import geo
from backend.models import Accessibility, Event
from scrapers.base import DATA, USER_AGENT, now_iso

SNAPSHOT = DATA / "snapshot.json"
OSM_CACHE = DATA / "osm_access_cache.json"
OSM_API = "https://api.openstreetmap.org/api/0.6"
_OSM_URL_RE = re.compile(r"openstreetmap\.org/(node|way|relation)/(\d+)")
_GENERIC_VENUES = {"gdańsk", "gdansk", "online", "plener", "całe miasto"}

_TEXT_PATTERNS = [
    ("PJM", re.compile(r"[^.!?\n]*(?:\bpjm\b|j[ęe]zyk\w*\s+migow\w*)[^.!?\n]*", re.I)),
    ("pętla indukcyjna", re.compile(r"[^.!?\n]*p[ęe]tl[aęiy]\s+indukcyjn\w*[^.!?\n]*", re.I)),
    ("audiodeskrypcja", re.compile(r"[^.!?\n]*audiodeskrypcj\w*[^.!?\n]*", re.I)),
]
_NEG_RE = re.compile(r"\b(brak|nie\s+ma|bez\s+p[ęe]tli|niedost[ęe]pn)\b", re.I)

_INDOOR_AMENITY = {
    "theatre", "cinema", "library", "arts_centre", "community_centre",
    "music_venue", "planetarium", "exhibition_centre", "social_centre",
    "conference_centre", "events_venue", "concert_hall",
    "cafe", "restaurant", "pub", "bar", "nightclub", "place_of_worship",
}
_INDOOR_TOURISM = {"museum", "gallery", "aquarium"}
_INDOOR_LEISURE = {"sports_centre", "fitness_centre", "bowling_alley", "escape_game", "indoor_play"}
_OUTDOOR_LEISURE = {"park", "garden", "playground", "beach_resort", "nature_reserve", "pitch", "stadium", "track"}


def tags_to_indoor(tags: dict[str, str]) -> bool | None:
    ind = (tags.get("indoor") or "").strip().lower()
    if ind == "yes":
        return True
    if ind == "no":
        return False
    if tags.get("amenity") in _INDOOR_AMENITY:
        return True
    if tags.get("tourism") in _INDOOR_TOURISM:
        return True
    if tags.get("leisure") in _INDOOR_LEISURE:
        return True
    if tags.get("leisure") in _OUTDOOR_LEISURE or tags.get("natural") in {"beach", "wood"}:
        return False
    return None

def _load_cache() -> dict[str, dict]:
    if OSM_CACHE.exists():
        try:
            return json.loads(OSM_CACHE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def _save_cache(cache: dict[str, dict]) -> None:
    OSM_CACHE.parent.mkdir(parents=True, exist_ok=True)
    OSM_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def _parse_osm_ref(url: str | None) -> tuple[str, int] | None:
    if not url:
        return None
    m = _OSM_URL_RE.search(url)
    return (m.group(1), int(m.group(2))) if m else None


def _osm_url(ref: tuple[str, int]) -> str:
    return f"https://www.openstreetmap.org/{ref[0]}/{ref[1]}"


def _bool_tag(val: str | None) -> bool | None:
    if not val:
        return None
    v = val.strip().lower()
    if v in ("yes", "designated"):
        return True
    if v == "no":
        return False
    return None  # np. "limited" nie jest jednoznaczne -> nie zgadujemy


def tags_to_accessibility(tags: dict[str, str], source_url: str) -> Accessibility | None:
    step_free = _bool_tag(tags.get("wheelchair"))
    toilet = _bool_tag(tags.get("toilets:wheelchair"))
    elevator = _bool_tag(tags.get("elevator"))
    loop = _bool_tag(tags.get("hearing_loop") or tags.get("induction_loop"))
    if all(x is None for x in (step_free, toilet, elevator, loop)):
        return None
    return Accessibility(
        step_free=step_free,
        elevator=elevator,
        toilet=toilet,
        induction_loop=loop,
        source_url=source_url,
    )


def _fetch_single(obj_type: str, oid: int) -> dict[str, str]:
    url = f"{OSM_API}/{obj_type}/{oid}.json"
    r = httpx.get(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=15)
    if r.status_code in (404, 410):
        return {}
    r.raise_for_status()
    els = r.json().get("elements") or []
    return (els[0].get("tags") or {}) if els else {}


def _fetch_type_batch(obj_type: str, ids: list[int]) -> dict[str, dict[str, str]]:
    plural = f"{obj_type}s"
    url = f"{OSM_API}/{plural}.json"
    r = httpx.get(
        url,
        params={plural: ",".join(map(str, ids))},
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=20,
    )
    if r.status_code in (404, 410):
        # Któreś ID z geocache mogło zostać usunięte w OSM -> dopytujemy pojedynczo
        out = {}
        for oid in ids:
            try:
                out[f"{obj_type}/{oid}"] = _fetch_single(obj_type, oid)
            except Exception as ex:
                print(f"[osm] błąd {obj_type}/{oid}: {ex}")
            time.sleep(0.2)
        return out
    r.raise_for_status()
    out = {f"{obj_type}/{oid}": {} for oid in ids}
    for el in r.json().get("elements") or []:
        out[f"{el['type']}/{el['id']}"] = el.get("tags") or {}
    return out


def fetch_osm_tags(refs: set[tuple[str, int]]) -> dict[str, dict[str, str]]:
    cache = _load_cache()
    missing = sorted(r for r in refs if f"{r[0]}/{r[1]}" not in cache)
    if not missing:
        return cache
    print(f"[osm] pobieram tagi dla {len(missing)} obiektów z OSM API...")
    by_type: dict[str, list[int]] = {"node": [], "way": [], "relation": []}
    for t, oid in missing:
        if t in by_type:
            by_type[t].append(oid)

    batch_size = 25
    for obj_type, ids in by_type.items():
        for i in range(0, len(ids), batch_size):
            batch = ids[i : i + batch_size]
            try:
                got = _fetch_type_batch(obj_type, batch)
                cache.update(got)
                _save_cache(cache)
            except Exception as ex:
                print(f"[osm] błąd paczki {obj_type} ({len(batch)}): {ex}")
            time.sleep(0.4)
    return cache


def _candidate_refs(e: Event, geocache: dict, *, lookup_venues: bool = False) -> list[tuple[str, int]]:
    """Zbiera kandydatów OSM: najpierw POI po nazwie miejsca (częściej ma tagi), potem adres."""
    refs: list[tuple[str, int]] = []
    venue = (e.venue_name or "").strip()
    if venue and venue.lower() not in _GENERIC_VENUES:
        vq = f"{venue}, Gdańsk"
        res = geo.geocode(vq) if lookup_venues else geocache.get(vq)
        ref = _parse_osm_ref((res or {}).get("osm_url"))
        if ref:
            refs.append(ref)

    if e.osm_url:
        ref = _parse_osm_ref(e.osm_url)
        if ref and ref not in refs:
            refs.append(ref)

    for q in geo.address_candidates(e.address, e.venue_name):
        res = geocache.get(q)
        ref = _parse_osm_ref((res or {}).get("osm_url"))
        if ref and ref not in refs:
            refs.append(ref)
    return refs


def _extract_from_description(e: Event) -> None:
    """Opcjonalne: jawne wzmianki w opisie źródła (PJM, pętla indukcyjna, audiodeskrypcja)."""
    desc = e.description or ""
    if not desc:
        return
    for tag, pattern in _TEXT_PATTERNS:
        m = pattern.search(desc)
        if not m:
            continue
        quote = re.sub(r"\s+", " ", m.group(0)).strip(" ,;:-")[:180]
        if _NEG_RE.search(quote):
            continue
        if tag not in e.tags:
            e.tags.append(tag)
        note = f"{tag}: „{quote}”"
        if note not in e.accessibility.notes:
            e.accessibility.notes.append(note)
        if tag == "pętla indukcyjna" and e.accessibility.induction_loop is None:
            e.accessibility.induction_loop = True
            if not e.accessibility.source_url:
                e.accessibility.source_url = e.source_url


def enrich_accessibility(
    events: list[Event], *, lookup_venues: bool = False,
    venue_access: dict[str, Accessibility] | None = None,
) -> int:
    geocache = geo._load()
    per_event_refs: list[list[tuple[str, int]]] = []
    all_refs: set[tuple[str, int]] = set()

    for i, e in enumerate(events):
        refs = _candidate_refs(e, geocache, lookup_venues=lookup_venues)
        per_event_refs.append(refs)
        all_refs.update(refs)
        if lookup_venues and i % 20 == 0:
            geo.save_cache()
    if lookup_venues:
        geo.save_cache()

    osm_tags = fetch_osm_tags(all_refs)
    filled = 0
    indoor_filled = 0
    for e, refs in zip(events, per_event_refs):
        best: Accessibility | None = None
        best_count = 0
        for ref in refs:
            key = f"{ref[0]}/{ref[1]}"
            acc = tags_to_accessibility(osm_tags.get(key) or {}, _osm_url(ref))
            if not acc:
                continue
            cnt = sum(x is not None for x in (acc.step_free, acc.elevator, acc.toilet, acc.induction_loop))
            if cnt > best_count:
                best, best_count = acc, cnt
        if best:
            if venue_access is not None:
                venue_access[e.id] = best.model_copy(deep=True)
            e.accessibility = best
            if not e.osm_url:
                e.osm_url = best.source_url
        elif refs and not e.osm_url:
            e.osm_url = _osm_url(refs[0])

        tags_joined = " ".join(e.tags or []).lower()
        if "plener" in tags_joined:
            e.indoor = False
            e.indoor_source_url = e.source_url
        elif e.indoor is None:
            for ref in refs:
                ind = tags_to_indoor(osm_tags.get(f"{ref[0]}/{ref[1]}") or {})
                if ind is not None:
                    e.indoor = ind
                    e.indoor_source_url = _osm_url(ref)
                    break
        if e.indoor is not None:
            indoor_filled += 1

        _extract_from_description(e)
        if any(x is not None for x in (
            e.accessibility.step_free, e.accessibility.elevator,
            e.accessibility.toilet, e.accessibility.induction_loop,
        )) or e.accessibility.notes:
            filled += 1

    print(f"[osm] dostępność: {filled}/{len(events)}, indoor/plener: {indoor_filled}/{len(events)}")
    return filled


def main(lookup_venues: bool = False) -> None:
    from scrapers.venues import build_catalog

    snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    events = [Event(**e) for e in snap["events"]]
    venue_access: dict[str, Accessibility] = {}
    enrich_accessibility(events, lookup_venues=lookup_venues, venue_access=venue_access)
    snap["venues"] = {key: venue.model_dump() for key, venue in build_catalog(events, venue_access).items()}
    snap["events"] = [e.model_dump() for e in events]
    snap["accessibility_enriched_at"] = now_iso()
    tmp = SNAPSHOT.with_suffix(".tmp")
    tmp.write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, SNAPSHOT)
    print(f"[osm] zaktualizowano {SNAPSHOT}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lookup-venues", action="store_true", help="Szukaj w Nominatim także nazw obiektów (POI)")
    main(ap.parse_args().lookup_venues)