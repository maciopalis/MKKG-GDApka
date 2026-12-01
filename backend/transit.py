"""Prawdziwa komunikacja miejska z rozkładu GTFS ZTM Gdańsk (#8, etap B).

Źródło: Otwarte Dane Gdańsk – zbiór „tristar”, rozkład GTFS ZTM w Gdańsku (licencja CC-BY),
https://ckan.multimediagdansk.pl/dataset/tristar

- Rozkład pobieramy raz na dobę do data/cache/ (nie trafia do repo).
- Dzień wczytujemy leniwie w tle (~1,5 s) – zanim się wczyta, planer używa szacunku z odległości.
- Wyszukiwanie: dojście pieszo do przystanków w pobliżu, kurs bezpośredni albo z 1 przesiadką.
  Bez trasy pieszej po ulicach: dojście liczone z odległości (×1,25 na krętość ulic).
"""
from __future__ import annotations

import bisect
import csv
import io
import math
import pickle
import threading
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from scrapers.base import CACHE, TZ, USER_AGENT

GTFS_URL = ("https://ckan.multimediagdansk.pl/dataset/c24aa637-3619-4dc2-a171-a23eec8f2172/resource/"
            "30e783e4-2bec-4a7d-bb22-ee3e3b26ca96/download/gtfsgoogle.zip")
SOURCE_URL = "https://ckan.multimediagdansk.pl/dataset/tristar"
GTFS_ZIP = CACHE / "gtfs_ztm.zip"
MAX_AGE_H = 24

WINDOW_MIN = 150         # jak daleko w czasie szukamy kursów
TRANSFER_MIN = 2         # minimalny czas na przesiadkę
TRANSFER_RADIUS_M = 180  # przesiadka na pobliski słupek
TRANSFER_PENALTY = 8 * 60  # „koszt” przesiadki przy porównywaniu połączeń (s)
VEHICLE = {"900": "tramwaj", "0": "tramwaj", "700": "autobus", "3": "autobus"}

_lock = threading.Lock()
_days: dict[str, "Day | None"] = {}
_loading: set[str] = set()
_static: dict | None = None


# ---------------------------------------------------------------- pobieranie i wczytanie

def ensure_zip(force: bool = False) -> bool:
    """Pobiera GTFS, jeśli brak lub starszy niż MAX_AGE_H. Zwraca True, gdy plik jest dostępny."""
    fresh = GTFS_ZIP.exists() and (time.time() - GTFS_ZIP.stat().st_mtime) < MAX_AGE_H * 3600
    if fresh and not force:
        return True
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = GTFS_ZIP.with_suffix(".tmp")
        with httpx.stream("GET", GTFS_URL, headers={"User-Agent": USER_AGENT}, timeout=120, follow_redirects=True) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
        tmp.replace(GTFS_ZIP)
        with _lock:  # nowy rozkład -> stare dni do ponownego wczytania
            _days.clear()
            global _static
            _static = None
        for old in CACHE.glob("gtfs_day_*.pkl"):
            old.unlink(missing_ok=True)
        print("[gtfs] pobrano nowy rozkład ZTM")
        return True
    except Exception as ex:
        print(f"[gtfs] nie udało się pobrać rozkładu: {ex}")
        return GTFS_ZIP.exists()


def _rows(z: zipfile.ZipFile, name: str):
    return csv.DictReader(io.TextIOWrapper(z.open(name), "utf-8-sig"))


def _sec(hms: str) -> int:
    h, m, s = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def _load_static(z: zipfile.ZipFile) -> dict:
    global _static
    if _static is None:
        stops = {r["stop_id"]: (r["stop_name"], float(r["stop_lat"]), float(r["stop_lon"])) for r in _rows(z, "stops.txt")}
        routes = {r["route_id"]: (r["route_short_name"], VEHICLE.get(r["route_type"], "autobus")) for r in _rows(z, "routes.txt")}
        _static = {"stops": stops, "routes": routes}
    return _static


class Day:
    """Kursy jednego dnia: listy przystanków i czasów (sekundy od północy tego dnia) + kształty tras."""

    def __init__(self, day: str, trips: list[dict], stops: dict, routes: dict, shapes: dict | None = None):
        self.day = day
        self.trips = trips
        self.stops = stops
        self.routes = routes
        self.shapes: dict[str, list[tuple[float, float]]] = shapes or {}
        self.deps: dict[str, list[tuple[int, int, int]]] = {}
        for ti, t in enumerate(trips):
            for pos, sid in enumerate(t["stops"]):
                self.deps.setdefault(sid, []).append((t["dep"][pos], ti, pos))
        for lst in self.deps.values():
            lst.sort()
        self.stop_ids = list(stops.keys())


def _build_day(day: str) -> Day | None:
    pkl = CACHE / f"gtfs_day_v2_{day}.pkl"  # v2: z kształtami tras (shapes.txt)
    if pkl.exists() and GTFS_ZIP.exists() and pkl.stat().st_mtime >= GTFS_ZIP.stat().st_mtime:
        try:
            return pickle.loads(pkl.read_bytes())
        except Exception:
            pass
    if not ensure_zip():
        return None
    d = date.fromisoformat(day)
    prev = (d - timedelta(days=1)).strftime("%Y%m%d")
    cur = d.strftime("%Y%m%d")
    with zipfile.ZipFile(GTFS_ZIP) as z:
        static = _load_static(z)
        services = {cur: 0, prev: -86400}  # kursy z poprzedniej doby po 24:00 też jadą „dziś”
        active = {}
        for r in _rows(z, "calendar_dates.txt"):
            if r["exception_type"] == "1" and r["date"] in services:
                active[r["service_id"]] = services[r["date"]]
        trips: dict[str, dict] = {}
        for r in _rows(z, "trips.txt"):
            if r["service_id"] in active:
                wc = r.get("wheelchair_accessible")
                trips[r["trip_id"]] = {"route": r["route_id"], "headsign": r["trip_headsign"],
                                       "shape": r.get("shape_id") or None,
                                       "wheelchair": True if wc == "1" else (False if wc == "2" else None),
                                       "shift": active[r["service_id"]], "rows": []}
        with z.open("stop_times.txt") as f:
            header = f.readline().decode("utf-8-sig").strip().split(",")
            i_tid, i_arr, i_dep = header.index("trip_id"), header.index("arrival_time"), header.index("departure_time")
            i_stop, i_seq = header.index("stop_id"), header.index("stop_sequence")
            for line in io.TextIOWrapper(f, "utf-8"):
                tid = line[: line.index(",")]
                t = trips.get(tid)
                if t is None:
                    continue
                p = line.rstrip("\n").split(",")
                t["rows"].append((int(p[i_seq]), p[i_stop], _sec(p[i_arr]), _sec(p[i_dep])))
        # kształty tras (przebieg po ulicach i torach) – tylko te, których używają dzisiejsze kursy
        needed = {t["shape"] for t in trips.values() if t["shape"]}
        raw: dict[str, list[tuple[int, float, float]]] = {}
        if "shapes.txt" in z.namelist():
            for r in _rows(z, "shapes.txt"):
                if r["shape_id"] in needed:
                    raw.setdefault(r["shape_id"], []).append(
                        (int(r["shape_pt_sequence"]), round(float(r["shape_pt_lat"]), 6), round(float(r["shape_pt_lon"]), 6)))
        shapes = {sid: [(la, lo) for _, la, lo in sorted(pts)] for sid, pts in raw.items()}
    out = []
    for t in trips.values():
        rows = sorted(t["rows"])
        if len(rows) < 2:
            continue
        shift = t["shift"]
        arr = [r[2] + shift for r in rows]
        dep = [r[3] + shift for r in rows]
        if dep[-1] < 0:  # kurs z poprzedniej doby, który skończył się przed północą
            continue
        out.append({"route": t["route"], "headsign": t["headsign"], "wheelchair": t["wheelchair"], "shape": t["shape"],
                    "stops": [r[1] for r in rows], "arr": arr, "dep": dep})
    result = Day(day, out, static["stops"], static["routes"], shapes)
    try:
        pkl.write_bytes(pickle.dumps(result))
    except Exception:
        pass
    print(f"[gtfs] wczytano {day}: {len(out)} kursów")
    return result


def get_day(day: str, wait: bool = False) -> Day | None:
    """Zwraca wczytany dzień albo None (wtedy zaczyna wczytywanie w tle, jeśli trzeba)."""
    with _lock:
        if day in _days:
            return _days[day]
        start = day not in _loading
        if start:
            _loading.add(day)

    def load():
        try:
            d = _build_day(day)
        except Exception as ex:
            print(f"[gtfs] błąd wczytywania {day}: {ex}")
            d = None
        with _lock:
            _days[day] = d
            _loading.discard(day)

    if start:
        if wait:
            load()
        else:
            threading.Thread(target=load, daemon=True).start()
    elif wait:
        while day in _loading:
            time.sleep(0.1)
    with _lock:
        return _days.get(day)


def status() -> dict:
    with _lock:
        return {"loaded": sorted(k for k, v in _days.items() if v), "loading": sorted(_loading),
                "zip": GTFS_ZIP.exists(), "source_url": SOURCE_URL}


# ---------------------------------------------------------------- wyszukiwanie połączeń

def _dist_m(lat1, lon1, lat2, lon2) -> float:
    k = 111_320.0
    dx = (lon2 - lon1) * k * math.cos(math.radians((lat1 + lat2) / 2))
    dy = (lat2 - lat1) * k
    return math.hypot(dx, dy)


def _walk_sec(m: float, slow: bool) -> int:
    speed = (3.0 if slow else 4.5) / 3.6  # m/s
    return int(m * 1.25 / speed)


def _near(day: Day, lat, lon, radius, slow) -> dict[str, int]:
    out = {}
    for sid, (_, slat, slon) in day.stops.items():
        if abs(slat - lat) > 0.01 or abs(slon - lon) > 0.016:
            continue
        m = _dist_m(lat, lon, slat, slon)
        if m <= radius:
            out[sid] = _walk_sec(m, slow)
    return out


def _sod(dt: datetime) -> int:
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def _at(day: str, sec: int) -> datetime:
    d = date.fromisoformat(day)
    return datetime(d.year, d.month, d.day, tzinfo=TZ) + timedelta(seconds=sec)


def find(o_lat, o_lon, d_lat, d_lon, *, depart_after: datetime, arrive_by: datetime | None = None,
         max_transfers: int = 1, slow: bool = False, wait: bool = False) -> dict | None:
    """Najlepsze połączenie komunikacją.

    arrive_by podane -> najpóźniejszy wyjazd, który zdąży na czas (i nie wcześniej niż depart_after).
    arrive_by puste  -> najwcześniejszy przyjazd po wyjściu o depart_after (np. powrót do domu).
    Zwraca None, gdy rozkład nie jest wczytany albo nie ma połączenia.
    """
    day_str = depart_after.astimezone(TZ).date().isoformat()
    day = get_day(day_str, wait=wait)
    if day is None:
        return None
    radius = 400 if slow else 600
    origins = _near(day, o_lat, o_lon, radius, slow)
    dests = _near(day, d_lat, d_lon, radius, slow)
    if not origins or not dests:
        return None
    t0 = _sod(depart_after.astimezone(TZ))
    t_end = _sod(arrive_by.astimezone(TZ)) if arrive_by else t0 + WINDOW_MIN * 60
    if arrive_by and arrive_by.astimezone(TZ).date() != depart_after.astimezone(TZ).date():
        t_end += 86400
    t_start = max(t0, t_end - WINDOW_MIN * 60) if arrive_by else t0

    # kursy, które dojeżdżają do celu na czas: trip -> [(pozycja, przyjazd do celu pieszo)]
    dest_trip: dict[int, list[tuple[int, int, str]]] = {}
    for sid, w in dests.items():
        lst = day.deps.get(sid, [])
        for dep, ti, pos in lst[bisect.bisect_left(lst, (t_start, -1, -1)):]:
            arr_dest = day.trips[ti]["arr"][pos] + w
            if dep > t_end:
                break
            if arr_dest <= t_end:
                dest_trip.setdefault(ti, []).append((pos, arr_dest, sid))
    if not dest_trip:
        return None
    # przystanki, z których da się wsiąść w taki kurs (do przesiadki)
    board_to_dest: dict[str, list[tuple[int, int, int]]] = {}
    for ti, ends in dest_trip.items():
        last = max(p for p, _, _ in ends)
        t = day.trips[ti]
        for pos in range(last):
            board_to_dest.setdefault(t["stops"][pos], []).append((t["dep"][pos], ti, pos))
    for lst in board_to_dest.values():
        lst.sort()

    best = None  # (klucz, opis)

    def consider(key, legs):
        nonlocal best
        if best is None or key > best[0]:
            best = (key, legs)

    def score(leave, arrive, transfers):
        # arrive_by: jak najpóźniej wyjść; inaczej: jak najwcześniej dotrzeć
        return (leave - transfers * TRANSFER_PENALTY) if arrive_by else (-arrive - transfers * TRANSFER_PENALTY)

    for osid, wo in origins.items():
        lst = day.deps.get(osid, [])
        for dep, ti, pos in lst[bisect.bisect_left(lst, (t_start + wo, -1, -1)):]:
            if dep > t_end:
                break
            leave = dep - wo
            t = day.trips[ti]
            # 1) bez przesiadki
            for pd, arr_dest, dsid in dest_trip.get(ti, []):
                if pd > pos:
                    consider(score(leave, arr_dest, 0), [("ride", ti, pos, pd, osid, dsid, wo, dests[dsid])])
            if max_transfers < 1:
                continue
            # 2) jedna przesiadka
            for p in range(pos + 1, len(t["stops"])):
                a = t["arr"][p]
                if a >= t_end:
                    break
                s1 = t["stops"][p]
                lat1, lon1 = day.stops[s1][1], day.stops[s1][2]
                for s2 in _transfer_stops(day, s1, lat1, lon1):
                    walk = 0 if s2 == s1 else _walk_sec(_dist_m(lat1, lon1, day.stops[s2][1], day.stops[s2][2]), slow)
                    ready = a + walk + TRANSFER_MIN * 60
                    cand = board_to_dest.get(s2)
                    if not cand:
                        continue
                    for dep2, ti2, pos2 in cand[bisect.bisect_left(cand, (ready, -1, -1)):]:
                        if dep2 > t_end:
                            break
                        if ti2 == ti:
                            continue
                        for pd, arr_dest, dsid in dest_trip[ti2]:
                            if pd > pos2:
                                consider(score(leave, arr_dest, 1),
                                         [("ride", ti, pos, p, osid, s1, wo, 0), ("ride", ti2, pos2, pd, s2, dsid, walk, dests[dsid])])
                                break
    if best is None:
        return None
    return _itinerary(day, best[1])


_transfer_cache: dict[tuple[str, str], list[str]] = {}


def _transfer_stops(day: Day, sid: str, lat: float, lon: float) -> list[str]:
    key = (day.day, sid)
    if key not in _transfer_cache:
        _transfer_cache[key] = [s for s, (_, la, lo) in day.stops.items()
                                if abs(la - lat) < 0.003 and abs(lo - lon) < 0.005
                                and _dist_m(lat, lon, la, lo) <= TRANSFER_RADIUS_M]
    return _transfer_cache[key]


def _itinerary(day: Day, rides: list[tuple]) -> dict:
    legs = []
    first = rides[0]
    t_first = day.trips[first[1]]
    leave = t_first["dep"][first[2]] - first[6]
    legs.append({"type": "walk", "minutes": max(1, round(first[6] / 60)), "to": day.stops[first[4]][0]})
    for i, (_, ti, pb, pa, sb, sa, walk_before, walk_after) in enumerate(rides):
        t = day.trips[ti]
        if i > 0 and walk_before:
            legs.append({"type": "walk", "minutes": max(1, round(walk_before / 60)), "to": day.stops[sb][0], "transfer": True})
        name, vehicle = day.routes.get(t["route"], (t["route"], "autobus"))
        legs.append({
            "type": "ride", "line": name, "vehicle": vehicle, "headsign": t["headsign"],
            "from_stop": day.stops[sb][0], "depart": _at(day.day, t["dep"][pb]).isoformat(timespec="minutes"),
            "to_stop": day.stops[sa][0], "arrive": _at(day.day, t["arr"][pa]).isoformat(timespec="minutes"),
            "stops": pa - pb, "wheelchair": t["wheelchair"],
            **_path(day, t, pb, pa),
        })
    last = rides[-1]
    t_last = day.trips[last[1]]
    arrive = t_last["arr"][last[3]] + last[7]
    legs.append({"type": "walk", "minutes": max(1, round(last[7] / 60)), "to": None})
    return {
        "mode": "komunikacja", "estimated": False, "source": "Rozkład ZTM Gdańsk (GTFS, CC-BY)", "source_url": SOURCE_URL,
        "depart": _at(day.day, leave).isoformat(timespec="minutes"),
        "arrive": _at(day.day, arrive).isoformat(timespec="minutes"),
        "minutes": round((arrive - leave) / 60), "transfers": len(rides) - 1, "legs": legs,
    }


# ---------------------------------------------------------------- przebieg trasy (shapes.txt)

MAX_PATH_POINTS = 400


def _nearest(pts: list[tuple[float, float]], lat: float, lon: float, lo: int, hi: int) -> int:
    best, best_d = lo, float("inf")
    for i in range(max(0, lo), min(len(pts), hi)):
        d = (pts[i][0] - lat) ** 2 + ((pts[i][1] - lon) * 0.58) ** 2  # cos(54,4°) ≈ 0,58
        if d < best_d:
            best, best_d = i, d
    return best


def _path(day: Day, t: dict, pb: int, pa: int) -> dict:
    """Przebieg przejazdu od przystanku wsiadania do wysiadania.

    Z kształtu trasy (po ulicach/torach), gdy jest; inaczej linia przez kolejne przystanki.
    """
    stop_path = [[day.stops[s][1], day.stops[s][2]] for s in t["stops"][pb : pa + 1]]
    pts = getattr(day, "shapes", {}).get(t.get("shape") or "")
    if not pts or len(pts) < 2:
        return {"path": stop_path, "path_source": "stops"}
    n_stops, n = len(t["stops"]), len(pts)
    # szukamy w okolicy miejsca wynikającego z numeru przystanku – trasy pętlowe mijają te same punkty
    def near_stop(pos: int, lo_bound: int) -> int:
        _, lat, lon = day.stops[t["stops"][pos]]
        guess = int(pos / max(1, n_stops - 1) * (n - 1))
        span = max(30, n // 3)
        return _nearest(pts, lat, lon, max(lo_bound, guess - span), guess + span + 1)
    i0 = near_stop(pb, 0)
    i1 = near_stop(pa, i0 + 1)
    if i1 <= i0:
        return {"path": stop_path, "path_source": "stops"}
    seg = pts[i0 : i1 + 1]
    if len(seg) > MAX_PATH_POINTS:  # mniej punktów = lżejsza odpowiedź; kształt zostaje czytelny
        step = len(seg) / MAX_PATH_POINTS
        seg = [seg[int(k * step)] for k in range(MAX_PATH_POINTS)] + [seg[-1]]
    path = [stop_path[0]] + [[la, lo] for la, lo in seg] + [stop_path[-1]]
    return {"path": path, "path_source": "shape"}
