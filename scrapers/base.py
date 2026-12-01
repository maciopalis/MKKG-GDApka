"""Wspólne narzędzia scraperów: uprzejmy klient HTTP z cache, parsowanie cen i dat."""
from __future__ import annotations

import hashlib
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
TZ = ZoneInfo("Europe/Warsaw")

_contact = os.getenv("SCRAPER_CONTACT", "").strip()
USER_AGENT = "MKKG-GdanskNaDzis/0.1 (hackathon BEST; projekt niekomercyjny" + (f"; {_contact}" if _contact else "") + ")"

_last_request: dict[str, float] = {}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone(TZ).isoformat(timespec="seconds")


def local_iso(day: str, hh: int, mm: int) -> str:
    """'2026-12-01', 18, 0 -> '2026-12-01T18:00:00+01:00' (z poprawną strefą Europe/Warsaw)."""
    y, m, d = map(int, day.split("-"))
    return datetime(y, m, d, hh, mm, tzinfo=TZ).isoformat()


def fetch(url: str, *, ttl_hours: float = 6, delay: float = 1.0, params: dict | None = None) -> str:
    """GET z cache na dysku i odstępem `delay` s między zapytaniami do tego samego hosta."""
    full = str(httpx.URL(url, params=params)) if params else url
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(full.encode()).hexdigest()
    path = CACHE / f"{key}.html"
    if path.exists() and (time.time() - path.stat().st_mtime) < ttl_hours * 3600:
        return path.read_text(encoding="utf-8")

    host = httpx.URL(full).host
    wait = delay - (time.time() - _last_request.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    resp = httpx.get(full, headers={"User-Agent": USER_AGENT, "Accept-Language": "pl"}, timeout=30, follow_redirects=True)
    _last_request[host] = time.time()
    resp.raise_for_status()
    path.write_text(resp.text, encoding="utf-8")
    return resp.text


def clean(text: str | None) -> str | None:
    if text is None:
        return None
    t = re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()
    return t or None


_NUM = r"(\d+(?:[.,]\d{1,2})?)"


def parse_price(text: str | None) -> dict:
    """Parsuje dosłowny zapis ceny. Zwraca tylko to, co wprost wynika z tekstu."""
    out: dict = {"price_text": clean(text)}
    if not text:
        return out
    t = clean(text).lower()
    if re.search(r"wst[eę]p\s+(wolny|bezp[łl]atny)|bezp[łl]atn|darmow|free", t):
        out.update(is_free=True, price_min=0.0, price_max=0.0, price_normal=0.0)
        return out
    rng = re.search(_NUM + r"\s*[-–]\s*" + _NUM + r"\s*z[łl]", t)
    if rng:
        lo, hi = (float(x.replace(",", ".")) for x in rng.groups())
        out.update(is_free=False, price_min=lo, price_max=hi)
    red = re.search(r"ulgow\w*\s*:?\s*" + _NUM, t)
    if red:
        out["price_reduced"] = float(red.group(1).replace(",", "."))
    nums = [float(x.replace(",", ".")) for x in re.findall(_NUM + r"\s*z[łl]", t)]
    if not rng and nums:
        # Pierwsza kwota bez etykiety "ulgowy" traktowana jako cena podstawowa (tak ją podaje źródło).
        first = re.search(_NUM + r"\s*z[łl]", t)
        before = t[: first.start()]
        if "ulgow" not in before[-15:]:
            out["price_normal"] = nums[0]
        out.update(is_free=False, price_min=min(nums), price_max=max(nums))
    return out


PL_MONTHS = {
    "stycz": 1, "lut": 2, "mar": 3, "kwie": 4, "maj": 5, "maja": 5, "czerw": 6, "lip": 7,
    "sierp": 8, "wrze": 9, "pa": 10, "list": 11, "grud": 12,
}


def pl_month(word: str) -> int | None:
    w = word.lower()
    for k, v in PL_MONTHS.items():
        if w.startswith(k):
            return v
    return None
