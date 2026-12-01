"""gdansk.pl – Wydarzenia w Gdańsku (oficjalny portal miasta), HTML.

API api2.multimediagdansk.pl wymaga tokenu JWT z ciasteczka przeglądarki – NIE używamy go.
Lista z /wydarzenia + strony szczegółów (Data / Godzina / Miejsce / Organizator).
Źródło nie podaje ceny w osobnym polu -> cena = brak danych (chyba że opis mówi o bezpłatnym wstępie).
"""
from __future__ import annotations

import re
from datetime import date

from bs4 import BeautifulSoup

from backend.models import Event
from scrapers.base import clean, fetch, local_iso, now_iso, parse_price, pl_month

SOURCE = "gdansk.pl"
LIST_URL = "https://www.gdansk.pl/wydarzenia"
MAX_DETAILS = 60


def _parse_dates(text: str) -> tuple[str | None, str | None]:
    """'6 grudnia 2026 r.' | '6 - 8 grudnia 2026 r.' | '28 listopada - 6 grudnia 2026 r.'"""
    t = text.lower()
    m = re.search(r"(\d{1,2})\s*([a-ząćęłńóśźż]+)?\s*(\d{4})?\s*[-–]\s*(\d{1,2})\s+([a-ząćęłńóśźż]+)\s+(\d{4})", t)
    if m:
        d1, mon1, y1, d2, mon2, y2 = m.groups()
        m2 = pl_month(mon2)
        m1 = pl_month(mon1) if mon1 else m2
        if m1 and m2:
            y2 = int(y2)
            y1 = int(y1) if y1 else (y2 if m1 <= m2 else y2 - 1)
            return date(y1, m1, int(d1)).isoformat(), date(y2, m2, int(d2)).isoformat()
    m = re.search(r"(\d{1,2})\s+([a-ząćęłńóśźż]+)\s+(\d{4})", t)
    if m and pl_month(m.group(2)):
        d = date(int(m.group(3)), pl_month(m.group(2)), int(m.group(1))).isoformat()
        return d, d
    return None, None


def _detail(url: str, fetched_at: str) -> Event | None:
    soup = BeautifulSoup(fetch(url, ttl_hours=12), "html.parser")
    box = soup.select_one(".event-details")
    if not box:
        return None
    title = clean(box.select_one("h1").get_text()) if box.select_one("h1") else None
    cat_el = box.select_one("a[href*='/wydarzenia/']")
    fields = {}
    for div in box.select("div > div"):
        span = div.find("span")
        if span and span.get_text(strip=True).endswith(":"):
            key = span.get_text(strip=True).rstrip(":").lower()
            fields[key] = clean(div.get_text(" ").replace(span.get_text(), "", 1))
    d_from, d_to = _parse_dates(fields.get("data", ""))
    times = re.findall(r"\d{1,2}[:.]\d{2}", fields.get("godzina", "") or "")

    desc_el = soup.find(string=re.compile("Szczegóły wydarzenia"))
    desc = None
    if desc_el and desc_el.parent:
        nxt = desc_el.parent.find_next("div")
        desc = clean(nxt.get_text(" "))[:600] if nxt else None
    price = {}
    if desc and re.search(r"wst[eę]p\s+(wolny|bezp[łl]atny)|bezp[łl]atn", desc, re.I):
        m = re.search(r"[^.]*(wst[eę]p\s+(wolny|bezp[łl]atny)|bezp[łl]atn)[^.]*", desc, re.I)
        price = parse_price(m.group(0))
    img = soup.select_one("meta[property='og:image']")

    start = end = None
    if times and d_from and d_from == d_to:
        h, mi = map(int, re.split(r"[:.]", times[0]))
        start = local_iso(d_from, h, mi)
        if len(times) > 1:
            h2, m2 = map(int, re.split(r"[:.]", times[1]))
            end = local_iso(d_from, h2, m2)
    m = re.search(r",w,(\d+)", url)
    return Event(
        id=f"{SOURCE}:{m.group(1) if m else url}",
        title=title or url,
        description=desc,
        start=start, end=end, date_from=d_from, date_to=d_to, time_text=fields.get("godzina"),
        venue_name=fields.get("miejsce"),
        category=clean(cat_el.get_text()) if cat_el else None,
        tags=[t for t in [fields.get("organizator") and f"org: {fields['organizator']}"] if t],
        image_url=img.get("content") if img else None,
        source=SOURCE, source_url=url, fetched_at=fetched_at,
        **{k: v for k, v in price.items() if v is not None},
    )


def scrape() -> list[Event]:
    fetched_at = now_iso()
    html = fetch(LIST_URL)
    links = list(dict.fromkeys(re.findall(r'href="(https://www\.gdansk\.pl/wydarzenia/[^"]+,w,\d+)"', html)))
    events = []
    for url in links[:MAX_DETAILS]:
        try:
            e = _detail(url, fetched_at)
        except Exception as ex:  # pojedyncza strona nie może wywrócić całego importu
            print(f"[gdansk.pl] błąd {url}: {ex}")
            continue
        if e:
            events.append(e)
    print(f"[gdansk.pl] {len(events)} rekordów")
    return events


if __name__ == "__main__":
    for e in scrape()[:4]:
        print(e.model_dump_json(indent=1, exclude_defaults=True))
