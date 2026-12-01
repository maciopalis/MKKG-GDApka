"""Trasy po ulicach (pieszo / autem) z OSRM na danych OpenStreetMap – do rysowania na mapie, nie linią prostą.

Serwer: routing.openstreetmap.de (FOSSGIS). Lekkie użycie: własny User-Agent, cache w pamięci i na dysku,
krótki timeout. Gdy serwer nie odpowie – zwracamy None, a UI rysuje odcinek przerywany i opisuje go jako szacunek.
Odległość/czas z OSRM służą tylko do rysowania i porównania „autem”; czasy komunikacji biorą się z rozkładu ZTM.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import httpx

try:
    from scrapers.base import USER_AGENT
except Exception:  # pragma: no cover
    USER_AGENT = "GDApka-hackathon/1.0"

BASE = {"foot": "https://routing.openstreetmap.de/routed-foot/route/v1/driving",
        "car": "https://routing.openstreetmap.de/routed-car/route/v1/driving"}
CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "state" / "street_cache.json"
MAX_POINTS = 300

_lock = threading.Lock()
_cache: dict[str, dict | None] = {}
_loaded = False


def _load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        _cache.update(json.loads(CACHE_FILE.read_text("utf-8")))
    except Exception:
        pass


def _save() -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps(_cache, ensure_ascii=False), "utf-8")
    except Exception:
        pass


def _key(mode: str, a: tuple[float, float], b: tuple[float, float]) -> str:
    return f"{mode}:{a[0]:.5f},{a[1]:.5f}:{b[0]:.5f},{b[1]:.5f}"


def route(mode: str, a: tuple[float, float], b: tuple[float, float]) -> dict | None:
    """{path: [[lat, lon], ...], km, minutes} po ulicach albo None (brak połączenia z serwerem tras)."""
    if mode not in BASE:
        raise ValueError(mode)
    k = _key(mode, a, b)
    with _lock:
        _load()
        if k in _cache and _cache[k] is not None:
            return _cache[k]
    url = f"{BASE[mode]}/{a[1]:.6f},{a[0]:.6f};{b[1]:.6f},{b[0]:.6f}"
    try:
        r = httpx.get(url, params={"overview": "full", "geometries": "geojson"},
                      headers={"User-Agent": USER_AGENT}, timeout=6)
        r.raise_for_status()
        rt = r.json()["routes"][0]
    except Exception:
        return None  # nie cache'ujemy błędu – może następnym razem się uda
    pts = [[round(lat, 6), round(lon, 6)] for lon, lat in rt["geometry"]["coordinates"]]
    if len(pts) > MAX_POINTS:
        step = len(pts) / MAX_POINTS
        pts = [pts[int(i * step)] for i in range(MAX_POINTS)] + [pts[-1]]
    out = {"path": [[a[0], a[1]]] + pts + [[b[0], b[1]]], "km": round(rt["distance"] / 1000, 2),
           "minutes": max(1, round(rt["duration"] / 60))}
    with _lock:
        _cache[k] = out
        _save()
    return out
