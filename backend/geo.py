"""Geokodowanie (Nominatim/OSM, 1 req/s, cache) i szacunek czasu dojazdu.

Polityka Nominatim: max 1 zapytanie/s, własny User-Agent, cache wyników.
Czas dojazdu to SZACUNEK z odległości (oznaczany w UI jako "szacunkowo").
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
GEOCACHE = ROOT / "data" / "geocache.json"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
# Gdańsk: lon_min, lat_max, lon_max, lat_min
VIEWBOX = "18.42,54.45,18.96,54.27"

_lock = threading.Lock()
_last = [0.0]
_cache: dict[str, dict | None] | None = None


def _load() -> dict:
    global _cache
    if _cache is None:
        _cache = json.loads(GEOCACHE.read_text(encoding="utf-8")) if GEOCACHE.exists() else {}
    return _cache


def save_cache() -> None:
    GEOCACHE.parent.mkdir(parents=True, exist_ok=True)
    GEOCACHE.write_text(json.dumps(_load(), ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


def _district(addr: dict) -> str | None:
    for k in ("suburb", "quarter", "city_district", "neighbourhood"):
        if addr.get(k):
            return addr[k]
    return None


def geocode(query: str, *, user_agent: str | None = None) -> dict | None:
    """Zwraca {lat, lon, district, display_name} albo None. Wynik ograniczony do Gdańska."""
    q = re.sub(r"\s+", " ", query).strip()
    if not q:
        return None
    cache = _load()
    if q in cache:
        return cache[q]
    from scrapers.base import USER_AGENT  # jeden User-Agent dla całego projektu

    with _lock:
        wait = 1.1 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            r = httpx.get(
                NOMINATIM,
                params={"q": q, "format": "jsonv2", "addressdetails": 1, "limit": 1,
                        "viewbox": VIEWBOX, "bounded": 1, "countrycodes": "pl"},
                headers={"User-Agent": user_agent or USER_AGENT, "Accept-Language": "pl"},
                timeout=20,
            )
            _last[0] = time.time()
            r.raise_for_status()
            data = r.json()
        except Exception as ex:  # brak sieci -> nie zapisujemy w cache, spróbujemy później
            print(f"[geo] błąd dla '{q}': {ex}")
            return None
    res = None
    if data:
        d = data[0]
        res = {
            "lat": float(d["lat"]), "lon": float(d["lon"]),
            "district": _district(d.get("address", {})),
            "display_name": d.get("display_name"),
            "osm_url": f"https://www.openstreetmap.org/{d.get('osm_type')}/{d.get('osm_id')}" if d.get("osm_type") else None,
        }
    cache[q] = res
    return res


def _place_parts(text: str) -> list[str]:
    """„Fundacja X, ul. Wita Stwosza 23 (III p.), Gdańsk” -> ["Fundacja X", "Wita Stwosza 23", "Gdańsk"]."""
    a = re.sub(r"\(.*?\)|\[.*?\]", "", text)
    a = re.sub(r"\bul\.\s*", "", a, flags=re.I)
    return [p.strip() for p in a.split(",") if p.strip()]


def _is_street(part: str) -> bool:
    return bool(re.search(r"\d", part)) and not re.fullmatch(r"\d{2}-\d{3}.*", part)


def address_candidates(address: str | None, venue: str | None) -> list[str]:
    """Kolejne zapytania do geokodera: od najdokładniejszego do najogólniejszego."""
    out: list[str] = []
    if address:
        parts = _place_parts(address)
        street = [p for p in parts if _is_street(p)]
        if street:
            out.append(f"{street[0]}, Gdańsk")
        out.append(", ".join(parts))
    if venue and not address and "," in venue:
        # #17: gdansk.pl podaje adres w nazwie miejsca, np. „NOMUS, ul. Stefana Jaracza 14, Gdańsk”.
        # Ulica z numerem; bez niej pozostałe człony (np. „Targ Węglowy”); na końcu sama nazwa miejsca.
        name, *rest = _place_parts(venue)
        rest = [p for p in rest if not p.lower().startswith("gdańsk")]
        streets = [p for p in rest if _is_street(p)]
        out += [f"{p}, Gdańsk" for p in (streets or rest)]
        out.append(f"{name}, Gdańsk")
    elif venue:
        out.append(f"{venue}, Gdańsk")
    return list(dict.fromkeys(out))


def locate(address: str | None, venue: str | None) -> dict | None:
    for q in address_candidates(address, venue):
        res = geocode(q)
        if res:
            return res
    return None


# ---------- odległość i dojazd ----------

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def travel_estimate(lat1, lon1, lat2, lon2, *, slow_walker: bool = False) -> dict:
    """Szacunek: pieszo do ~1.2 km, dalej komunikacja (średnio 15 km/h + 8 min na dojście i czekanie)."""
    km = haversine_km(lat1, lon1, lat2, lon2) * 1.3  # współczynnik krętości ulic
    walk_speed = 3.0 if slow_walker else 4.5
    walk_min = km / walk_speed * 60
    if km <= (0.8 if slow_walker else 1.2):
        return {"mode": "pieszo", "minutes": round(walk_min), "km": round(km, 1), "estimated": True}
    transit_min = km / 15 * 60 + 8
    return {"mode": "komunikacja", "minutes": round(transit_min), "km": round(km, 1), "estimated": True}
