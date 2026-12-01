"""Gdański Archipelag Kultury – kalendarz wydarzeń (HTML, WordPress).

robots.txt: brak ograniczeń. Lista z /kalendarz-wydarzen/ + strona wydarzenia ze stałym
szablonem: data, godzina, wstęp, adres (z dzielnicą), dla kogo.
"""
from __future__ import annotations

import re
from datetime import date

from bs4 import BeautifulSoup

from backend.models import Event
from scrapers.base import clean, fetch, local_iso, now_iso, parse_price, pl_month

SOURCE = "gak.gda.pl"
CAL_URL = "https://gak.gda.pl/kalendarz-wydarzen/"

# Nazwy dzielnic Gdańska, które GAK dopisuje po przecinku w adresie.
_DISTRICT_RE = re.compile(r",\s*([A-ZĄĆĘŁŃÓŚŹŻ][\wąćęłńóśźż\- ]+)$")


def _card_dates(card) -> tuple[str | None, str | None]:
    nums = [n.get_text(strip=True) for n in card.select(".gak-black-date__number")]
    mons = [m.get_text(strip=True) for m in card.select(".gak-black-date__text")]
    if not nums or not mons:
        return None, None
    today = date.today()

    def mk(d, mon, ref_year):
        m = pl_month(mon)
        return date(ref_year, m, int(d)) if m else None

    d1 = mk(nums[0], mons[0], today.year)
    d2 = mk(nums[-1], mons[-1], today.year) if len(nums) > 1 else d1
    if d1 and d2 and d2 < d1:  # zakres przez Nowy Rok
        d2 = d2.replace(year=d2.year + 1)
    return (d1.isoformat() if d1 else None), (d2.isoformat() if d2 else None)


def _details(html: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    out = {}
    for el in soup.select(".gak-event-details__element"):
        ps = el.find_all("p")
        if len(ps) >= 2:
            out[clean(ps[0].get_text()).lower().rstrip("?")] = clean(ps[1].get_text(" "))
    cat = soup.select_one(".gak-event-category span")
    if cat:
        out["_category"] = clean(cat.get_text())
    body = soup.select_one(".gak-event-editable")
    if body:
        out["_description"] = clean(body.get_text(" "))[:600]
    return out


def scrape() -> list[Event]:
    fetched_at = now_iso()
    soup = BeautifulSoup(fetch(CAL_URL), "html.parser")
    events: list[Event] = []
    seen = set()
    for card in soup.select("a.gak-news-card__link"):
        url = card["href"]
        if url in seen:
            continue
        seen.add(url)
        title_el = card.select_one(".gak-news-card-box__title")
        img = card.select_one("img[data-src]") or card.select_one("img")
        d_from, d_to = _card_dates(card)
        det = _details(fetch(url, ttl_hours=12))

        time_text = det.get("godzina")
        times = re.findall(r"\d{1,2}[:.]\d{2}", time_text or "")
        address = det.get("adres")
        venue_name = None
        if address:
            prefix, _, street_address = address.partition(",")
            if re.fullmatch(r"GAK\.?\s+(?!i\b)\S.*", prefix, re.I) and re.match(
                r"\s*ul\.\s+\S", street_address, re.I
            ):
                venue_name = prefix
                address = street_address.strip()
        district = None  # ustalane przy geokodowaniu (Nominatim) – jednolicie dla wszystkich źródeł
        price = parse_price(("wstęp " + det["wstęp"]) if det.get("wstęp") else None)

        start = end = None
        single_day = d_from and d_from == d_to
        if single_day and times:
            h, mi = map(int, re.split(r"[:.]", times[0]))
            start = local_iso(d_from, h, mi)
            if len(times) > 1:
                h2, m2 = map(int, re.split(r"[:.]", times[1]))
                end = local_iso(d_from, h2, m2)

        tags = ["GAK"]
        if not single_day:
            tags.append("cykliczne – dni w źródle")
        audience = det.get("dla kogo")
        if audience and re.search(r"dziec|rodzin", audience, re.I):
            tags.append("dzieci")
        if audience and re.search(r"senior", audience, re.I):
            tags.append("seniorzy")

        slug = url.rstrip("/").rsplit("/", 1)[-1]
        events.append(Event(
            id=f"{SOURCE}:{slug}",
            title=clean(title_el.get_text()) if title_el else slug,
            description=det.get("_description"),
            start=start, end=end, date_from=d_from, date_to=d_to, time_text=time_text,
            venue_name=venue_name,
            address=(address if "Gdańsk" in address else address + ", Gdańsk") if address else None,
            district=district,
            category=det.get("_category"),
            tags=tags,
            audience=audience,
            image_url=(img.get("data-src") or img.get("src")) if img else None,
            source=SOURCE, source_url=url, fetched_at=fetched_at,
            **{k: v for k, v in price.items() if v is not None},
        ))
    print(f"[gak] {len(events)} rekordów")
    return events


if __name__ == "__main__":
    evs = scrape()
    for e in evs[:3]:
        print(e.model_dump_json(indent=1, exclude_defaults=True))
