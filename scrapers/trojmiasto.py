"""Trójmiasto.pl – imprezy w Gdańsku, listing dzienny (HTML + schema.org JSON-LD).

robots.txt: /imprezy/ dozwolone (zablokowane m.in. /*.ical, /_ajax/, /bilety_online/).
Pobieramy uprzejmie (1 req/s, cache 6 h) i zawsze linkujemy do źródła.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from bs4 import BeautifulSoup

from backend.models import Event
from scrapers.base import clean, fetch, now_iso, parse_price, pl_month, local_iso

SOURCE = "trojmiasto.pl"
LIST_URL = "https://www.trojmiasto.pl/imprezy/dzien,{day},miasto,gda%C5%84sk{flt}.html"
# Listing bez AJAX-a (zablokowanego w robots.txt) pokazuje ~2 strony, więc dokładamy filtry,
# żeby nie zgubić darmowych i rodzinnych wydarzeń.
FILTERS = {"": None, ",wstepwolny,1_5": "wstęp wolny", ",dladzieci,1": "dzieci"}
MAX_PAGES = 8


def _ld_events(soup: BeautifulSoup) -> dict[str, dict]:
    """JSON-LD Event po identyfikatorze imprezy (impNNNN w URL)."""
    out = {}
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(d, dict) and d.get("@type") == "Event":
            m = re.search(r"imp(\d+)", d.get("url", ""))
            if m:
                out[m.group(1)] = d
    return out


def _address(ld: dict | None) -> str | None:
    if not ld:
        return None
    loc = ld.get("location") if isinstance(ld.get("location"), dict) else {}
    addr = loc.get("address") if isinstance(loc.get("address"), dict) else {}
    street = addr.get("streetAddress") or ""
    # Format źródła: "Nazwa miejsca, Gdańsk, Ulica 1"
    parts = [p.strip() for p in street.split(",")]
    if "Gdańsk" in parts:
        parts = parts[parts.index("Gdańsk") + 1 :]
    street_only = ", ".join(p for p in parts if p)
    if not street_only:
        return None
    pc = addr.get("postalCode")
    return f"{street_only}, {pc + ' ' if pc else ''}Gdańsk"


def _date_range(text: str, year_hint: int) -> tuple[str | None, str | None]:
    """'13 listopada - 6 grudnia 2026' / '1 - 18 grudnia 2026' -> (od, do)."""
    m = re.match(r"(\d{1,2})\s*([a-ząćęłńóśźż]+)?\s*(\d{4})?\s*-\s*(\d{1,2})\s+([a-ząćęłńóśźż]+)\s+(\d{4})", text)
    if not m:
        return None, None
    d1, mon1, y1, d2, mon2, y2 = m.groups()
    m2 = pl_month(mon2)
    m1 = pl_month(mon1) if mon1 else m2
    if not (m1 and m2):
        return None, None
    y2 = int(y2)
    y1 = int(y1) if y1 else (y2 if m1 <= m2 else y2 - 1)
    return date(y1, m1, int(d1)).isoformat(), date(y2, m2, int(d2)).isoformat()


def parse_listing(html: str, day: str, fetched_at: str) -> list[Event]:
    soup = BeautifulSoup(html, "html.parser")
    lds = _ld_events(soup)
    events: list[Event] = []
    for card in soup.select("div.event__item[data-imp-id]"):
        imp = card["data-imp-id"]
        a = card.select_one("a.event__item__title")
        if not a:
            continue
        url = a["href"]
        title = clean(a.get_text())
        ld = lds.get(imp)

        date_el = card.select_one("p.event__item__date")
        date_text = clean(date_el.get_text(" ")) if date_el else ""
        hour_el = card.select_one(".event__item__date__hour strong")
        times = re.findall(r"\d{1,2}:\d{2}", hour_el.get_text()) if hour_el else []

        venue_el = card.select_one(".event__item__location__place")
        cat_el = card.select_one(".event__item__category a")
        tags = [clean(t.get_text()) for t in card.select(".event__item__types__link")]
        img = card.select_one(".event__item__img img")

        price_el = card.select_one(".event__item__offers__price")
        price_raw = None
        if price_el:
            label = price_el.select_one(".event__price__label")
            info = price_el.select_one(".event__price__info")
            price_raw = " ".join(x.get_text(" ") for x in (label, info) if x)
        price = parse_price(price_raw)
        if "wstęp wolny" in date_text.lower():
            price = parse_price("wstęp wolny")

        base = dict(
            title=title,
            description=clean((ld or {}).get("description")),
            time_text=", ".join(times) or None,
            venue_name=clean(venue_el.get_text()) if venue_el else None,
            address=_address(ld),
            category=clean(cat_el.get_text()) if cat_el else None,
            tags=[t for t in tags if t],
            image_url=img.get("src") if img else None,
            source=SOURCE,
            source_url=url,
            fetched_at=fetched_at,
            **{k: v for k, v in price.items() if v is not None},
        )
        if "dla dzieci" in " ".join(base["tags"]).lower() or (base["category"] or "").lower().startswith("dla dzieci"):
            base["tags"].append("dzieci")
        if any("plener" in t.lower() for t in base["tags"]):
            base["indoor"] = False
            base["indoor_source_url"] = url

        d_from, d_to = _date_range(date_text, int(day[:4]))
        if times:
            for t in times:
                hh, mm = t.split(":")
                events.append(Event(
                    id=f"{SOURCE}:{imp}:{day}T{int(hh):02d}{mm}",
                    start=local_iso(day, int(hh), int(mm)),
                    date_from=day, date_to=day, **base,
                ))
        elif d_from:
            events.append(Event(id=f"{SOURCE}:{imp}", date_from=d_from, date_to=d_to, **base))
        else:
            events.append(Event(id=f"{SOURCE}:{imp}:{day}", date_from=day, date_to=day, **base))
    return events


def scrape(days: int = 7, start: date | None = None) -> list[Event]:
    start = start or date.today()
    fetched_at = now_iso()
    seen: dict[str, Event] = {}
    for i in range(days):
        day = (start + timedelta(days=i)).isoformat()
        for flt, tag in FILTERS.items():
            for page in range(MAX_PAGES):
                url = LIST_URL.format(day=day, flt=flt)
                html = fetch(url, params={"strona": page} if page else None)
                batch = parse_listing(html, day, fetched_at)
                if not batch:
                    break
                for e in batch:
                    e = seen.setdefault(e.id, e)
                    if tag == "wstęp wolny" and e.is_free is None:
                        # Źródło umieściło wydarzenie w filtrze "Wstęp wolny".
                        e.is_free, e.price_min, e.price_max, e.price_normal = True, 0.0, 0.0, 0.0
                        e.price_text = e.price_text or "wstęp wolny (filtr źródła)"
                    if tag and tag not in e.tags:
                        e.tags.append(tag)
                if f"strona={page + 1}" not in html:
                    break
        print(f"[trojmiasto] {day}: {len(seen)} rekordów łącznie")
    return list(seen.values())


if __name__ == "__main__":
    evs = scrape(days=1)
    for e in evs[:5]:
        print(e.model_dump_json(indent=1)[:800])
    print(len(evs))
