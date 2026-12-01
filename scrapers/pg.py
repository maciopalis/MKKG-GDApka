"""Politechnika Gdańska – wydarzenia (pg.edu.pl/wydarzenia), HTML + schema.org Event.

robots.txt: /wydarzenia dozwolone (blokady tylko m.in. /admin, /search, /user).
Lista z /wydarzenia + strona każdego wydarzenia:
- daty: znaczniki <time datetime> w nagłówku, godziny: pole „page-header__event-time”,
- miejsce: JSON-LD podaje zawsze adres uczelni (Narutowicza 11/12), także gdy wydarzenie jest gdzie
  indziej. Jeśli opis wprost podaje inny adres („przy Targu Rakowym 11”), bierzemy adres z opisu.
- cena: PG jej nie podaje -> brak danych; „bezpłatny” tylko gdy tak pisze w treści.
"""
from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from backend.models import Event
from scrapers.base import clean, fetch, local_iso, now_iso, parse_price

SOURCE = "pg.edu.pl"
BASE = "https://pg.edu.pl"
LIST_URL = BASE + "/wydarzenia"
CAMPUS = "ul. Gabriela Narutowicza 11/12, 80-233 Gdańsk"

# „przy Targu Rakowym 11”, „ul. Długa 35” – adres podany wprost w opisie
_ADDR_RE = re.compile(r"\b(?:przy|ul\.)\s+((?:[A-ZĄĆĘŁŃÓŚŹŻ][\wąćęłńóśźż\-]*\s+){0,3}\d+[A-Za-z]?(?:/\d+)?)")


def _ld_event(soup: BeautifulSoup) -> dict:
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(d, dict) and d.get("@type") == "Event":
            return d
    return {}


def _times(text: str | None) -> list[tuple[int, int]]:
    return [(int(h), int(m)) for h, m in re.findall(r"\b(\d{1,2})[:.](\d{2})\b", text or "")]


def _detail(path: str, fetched_at: str) -> Event | None:
    url = BASE + path
    soup = BeautifulSoup(fetch(url, ttl_hours=12), "html.parser")
    h1 = soup.select_one("h1.page-header__title") or soup.find("h1")
    if not h1:
        return None
    dates = [t.get("datetime") for t in soup.select(".page-header__event-date time[datetime]")]
    dates = [d[:10] for d in dates if d]
    if not dates:
        return None
    d_from, d_to = dates[0], dates[-1]
    time_el = soup.select_one(".page-header__event-time")
    time_text = clean(time_el.get_text()) if time_el else None
    times = _times(time_text)

    start = end = None
    if times and d_from == d_to:
        start = local_iso(d_from, *times[0])
        if len(times) > 1:
            end = local_iso(d_from, *times[1])

    lead = soup.select_one(".lead")
    body = soup.select_one(".event-page")
    full_text = clean(body.get_text(" ")) if body else ""
    description = clean(lead.get_text(" ")) if lead else (full_text[:600] or None)

    ld = _ld_event(soup)
    loc = ld.get("location") if isinstance(ld.get("location"), dict) else {}
    venue, address = loc.get("name") or "Politechnika Gdańska", CAMPUS
    m = _ADDR_RE.search(full_text)
    if m and "Narutowicza" not in m.group(1):
        venue, address = None, f"{m.group(1).strip()}, Gdańsk"  # miejsce z opisu; nazwy nie zgadujemy

    price: dict = {}
    pm = re.search(r"[^.]*\b(bezpłatn\w*|wstęp wolny)[^.]*\.?", full_text, re.I)
    if pm:
        price = parse_price(pm.group(0))
    img = soup.select_one(".event-page figure img")
    idm = re.search(r"/wydarzenia/(\d+)-", path)
    return Event(
        id=f"{SOURCE}:{idm.group(1) if idm else path}",
        title=clean(h1.get_text()),
        description=description[:600] if description else None,
        start=start, end=end, date_from=d_from, date_to=d_to, time_text=time_text,
        venue_name=venue, address=address,
        category="wydarzenia PG",  # sekcja źródła; tematu nie dopisujemy
        tags=["Politechnika Gdańska"],
        image_url=img.get("src") if img else None,
        source=SOURCE, source_url=url, fetched_at=fetched_at,
        **{k: v for k, v in price.items() if v is not None},
    )


def scrape() -> list[Event]:
    fetched_at = now_iso()
    html = fetch(LIST_URL)
    paths = list(dict.fromkeys(re.findall(r'href="(/wydarzenia/\d+-[^"#?]+)"', html)))
    events = []
    for path in paths:
        try:
            e = _detail(path, fetched_at)
        except Exception as ex:  # pojedyncza strona nie może wywrócić importu
            print(f"[pg] błąd {path}: {ex}")
            continue
        if e:
            events.append(e)
    print(f"[pg] {len(events)} rekordów")
    return events


if __name__ == "__main__":
    for e in scrape():
        print(e.date_from, e.date_to, e.time_text, "|", e.title[:50], "|", e.venue_name, "|", e.address, "|", e.price_text)
