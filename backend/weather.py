"""Prognoza godzinowa Open-Meteo (bez klucza, cache ~1 h) dla Gdańska (C4)."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime

import httpx

from scrapers.base import CACHE, TZ, USER_AGENT, now_iso

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
SOURCE_URL = "https://open-meteo.com/"
CACHE_FILE = CACHE / "weather.json"
CACHE_TTL_SEC = 3600
GDANSK_LAT = 54.352
GDANSK_LON = 18.6466

_lock = threading.Lock()
_mem: dict[str, dict] | None = None
_parsed: dict[tuple[str, float], dict[str, dict[str, dict]]] = {}
_fail_until: dict[str, float] = {}

RAIN_CODES = set(range(51, 68)) | set(range(71, 78)) | set(range(80, 87)) | {95, 96, 99}


def _wmo_meta(code: int | None) -> tuple[str, str]:
    if code is None:
        return "🌡", "w_unknown"
    if code == 0:
        return "☀️", "w_clear"
    if code in (1, 2):
        return "⛅", "w_partly"
    if code == 3:
        return "☁️", "w_cloudy"
    if code in (45, 48):
        return "🌫", "w_fog"
    if code in (51, 53, 55, 56, 57):
        return "🌦", "w_drizzle"
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return "🌧", "w_rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "🌨", "w_snow"
    if code in (95, 96, 99):
        return "⛈", "w_storm"
    return "☁️", "w_cloudy"


def _load_cache() -> dict[str, dict]:
    global _mem
    if _mem is None:
        if CACHE_FILE.exists():
            try:
                _mem = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                _mem = {}
        else:
            _mem = {}
    return _mem


def _save_cache(data: dict[str, dict]) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CACHE_FILE)


def _index_payload(payload: dict) -> dict[str, dict[str, dict]]:
    """Zamienia JSON z Open-Meteo na mapę {YYYY-MM-DD: {HH: {...}}}."""
    h = (payload or {}).get("hourly") or {}
    times = h.get("time") or []
    temps = h.get("temperature_2m") or []
    precs = h.get("precipitation") or []
    probs = h.get("precipitation_probability") or []
    codes = h.get("weather_code") or []

    days: dict[str, dict[str, dict]] = {}
    for i, t_str in enumerate(times):
        day_iso, hh = t_str[:10], t_str[11:13]
        temp = temps[i] if i < len(temps) else None
        prec = precs[i] if i < len(precs) else 0.0
        prob = probs[i] if i < len(probs) else None
        code = codes[i] if i < len(codes) else None
        is_rain = bool((prec or 0) >= 0.3 or (prob is not None and prob >= 55) or code in RAIN_CODES)
        icon, cond = _wmo_meta(code)
        days.setdefault(day_iso, {})[hh] = {
            "hour": f"{hh}:00",
            "temp_c": round(temp, 1) if temp is not None else None,
            "precip_mm": round(prec or 0.0, 1),
            "precip_prob": prob,
            "code": code,
            "icon": icon,
            "condition": cond,
            "is_rain": is_rain,
        }
    return days


def _get_entry(lat: float | None = None, lon: float | None = None) -> tuple[dict | None, dict[str, dict[str, dict]]]:
    la = GDANSK_LAT if lat is None else lat
    lo = GDANSK_LON if lon is None else lon
    key = f"{round(la, 1)},{round(lo, 1)}"  # siatka ~10 km wystarcza dla całego Gdańska
    now = time.time()

    with _lock:
        cache = _load_cache()
        entry = cache.get(key)
        fresh = entry is not None and (now - entry.get("ts", 0)) < CACHE_TTL_SEC
        backoff = now < _fail_until.get(key, 0)

    if not fresh and not backoff:
        try:
            r = httpx.get(
                OPEN_METEO,
                params={
                    "latitude": round(la, 4),
                    "longitude": round(lo, 4),
                    "hourly": "temperature_2m,precipitation,precipitation_probability,weather_code",
                    "timezone": "Europe/Warsaw",
                    "forecast_days": 14,
                },
                headers={"User-Agent": USER_AGENT},
                timeout=10,
            )
            r.raise_for_status()
            entry = {"ts": now, "fetched_at": now_iso(), "payload": r.json()}
            with _lock:
                cache = _load_cache()
                cache[key] = entry
                _save_cache(cache)
        except Exception as ex:
            print(f"[weather] błąd Open-Meteo: {ex}")
            with _lock:
                _fail_until[key] = now + 120  # nie zawieszaj zapytań przy braku sieci

    if not entry:
        return None, {}
    pkey = (key, entry.get("ts", 0))
    if pkey not in _parsed:
        _parsed[pkey] = _index_payload(entry.get("payload") or {})
    return entry, _parsed[pkey]


def get_day(day_iso: str, lat: float | None = None, lon: float | None = None) -> dict:
    """Prognoza godzinowa i podsumowanie dla dnia YYYY-MM-DD."""
    entry, days = _get_entry(lat, lon)
    hours = days.get(day_iso) or {}
    if not entry or not hours:
        return {"available": False, "date": day_iso, "source": "Open-Meteo", "source_url": SOURCE_URL, "hours": {}}

    day_hours = [v for k, v in hours.items() if 8 <= int(k) <= 22] or list(hours.values())
    t_vals = [x["temp_c"] for x in day_hours if x["temp_c"] is not None]
    rain_hours = [x["hour"] for x in day_hours if x["is_rain"]]
    worst = max(day_hours, key=lambda x: (x["is_rain"], x["precip_mm"], x["precip_prob"] or 0))
    return {
        "available": True,
        "date": day_iso,
        "source": "Open-Meteo",
        "source_url": SOURCE_URL,
        "fetched_at": entry.get("fetched_at"),
        "summary": {
            "rainy": bool(rain_hours),
            "rain_hours": rain_hours,
            "max_precip_mm": max(x["precip_mm"] for x in day_hours),
            "max_precip_prob": max((x["precip_prob"] or 0) for x in day_hours),
            "temp_min": min(t_vals) if t_vals else None,
            "temp_max": max(t_vals) if t_vals else None,
            "icon": worst["icon"],
            "condition": worst["condition"],
        },
        "hours": hours,
    }


def at_time(iso_dt: str | None, lat: float | None = None, lon: float | None = None) -> dict | None:
    """Prognoza dla konkretnej godziny ISO wydarzenia (działa dla całego 14-dniowego zakresu)."""
    if not iso_dt:
        return None
    try:
        dt = datetime.fromisoformat(iso_dt).astimezone(TZ)
    except ValueError:
        return None
    _, days = _get_entry(lat, lon)
    return (days.get(dt.date().isoformat()) or {}).get(f"{dt.hour:02d}")