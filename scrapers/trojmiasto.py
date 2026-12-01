"""Trójmiasto.pl – imprezy w Gdańsku, listing dzienny (HTML + schema.org JSON-LD).

robots.txt: /imprezy/ dozwolone (zablokowane m.in. /*.ical, /_ajax/, /bilety_online/).
Pobieramy uprzejmie (1 req/s, cache 6 h) i zawsze linkujemy do źródła.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from backend.models import Event
from scrapers.base import clean, fetch, now_iso, parse_price, pl_month, local_iso

SOURCE = "trojmiasto.pl"
LIST_URL = "https://www.trojmiasto.pl/imprezy/dzien,{day},miasto,gda%C5%84sk{flt}.html"
# Listing bez AJAX-a (zablokowanego w robots.txt) pokazuje ~2 strony, więc dokładamy filtry,
# żeby nie zgubić darmowych i rodzinnych wydarzeń.
FILTERS = {"": None, ",wstepwolny,1_5": "wstęp wolny", ",dladzieci,1": "dzieci"}
MAX_PAGES = 8
DETAIL_DAYS = 3
# Plakat potwierdzony na stronie organizatora (ratuszkultury.pl, wydarzenie 1849).
ORGANIZER_POSTERS = {
    "606570": "https://ratuszkultury.pl/grafika/wydarzenia/1849.jpg?202611220842=",
}
_AMOUNT = r"\d+(?:[,.]\d{1,2})?"
_PLN = r"\s*(?:zł|pln)"
_TICKET_TYPES = {
    "normal": r"(?:normaln\w*|pełnopłatn\w*)",
    "inna": r"ulgow\w*",
    "student": r"(?:dla\s+)?student\w*",
    "senior": r"(?:dla\s+)?senior\w*",
    "kmg": r"(?:(?:z|dla posiadaczy)\s+)?(?:kart[ayą]\s+(?:mieszkańca(?:\s+gdańska)?|gdańszczanina)|gdańsk[aą]\s+kart[ayą]\s+mieszkańca|kmg)",
}


def parse_detail_prices(html: str) -> dict:
    """Odczytuje wyłącznie pole biletów danego wydarzenia."""
    soup = BeautifulSoup(html, "html.parser")
    blocks = [
        text for el in soup.select(".imp-details-list-text-tickets .price")
        if (text := clean(el.get_text(" ", strip=True)))
    ]
    normal = set()
    regular_bounds = []
    discounts = []
    free = False
    for block in blocks:
        has_currency = bool(re.search(_PLN + r"\b", block, re.I))
        for fragment in re.split(r"\s*(?:(?<!\d),|,(?!\d)|[;|/])\s*", block):
            part = fragment.strip().lower()
            if re.fullmatch(r"(?:(?:wstęp|wejście)\s+)?(?:wolny|bezpłatn\w*|za darmo)", part):
                free = True
                continue
            if not has_currency:
                continue
            plain = re.fullmatch(rf"(?:bilety?\s*)?({_AMOUNT}){_PLN}", part)
            price_range = re.fullmatch(rf"({_AMOUNT})(?:{_PLN})?\s*[-–—]\s*({_AMOUNT}){_PLN}", part)
            if plain:
                normal.add(float(plain[1].replace(",", ".")))
            if price_range:
                regular_bounds.extend(float(value.replace(",", ".")) for value in price_range.groups())
            for kind, label in _TICKET_TYPES.items():
                match = re.fullmatch(rf"(?:bilet\s+)?{label}\s*[:–-]?\s*({_AMOUNT})(?:{_PLN})?", part)
                if match is None:
                    match = re.fullmatch(rf"({_AMOUNT}){_PLN}\s*\(?{label}\)?", part)
                if match is None:
                    continue
                amount = float(match[1].replace(",", "."))
                if kind == "normal":
                    normal.add(amount)
                else:
                    discount = {"type": kind, "price": amount, "source_text": fragment.strip()}
                    if discount not in discounts:
                        discounts.append(discount)
                break

    regular_prices = [*normal, *regular_bounds]
    fields = {}
    if regular_prices:
        normal_price = next(iter(normal)) if len(normal) == 1 and not regular_bounds else None
        fields.update(
            price_min=min(regular_prices), price_max=max(regular_prices),
            is_free=False, price_normal=normal_price,
        )
    elif free:
        fields.update(is_free=True, price_min=0.0, price_max=0.0, price_normal=0.0)
    if discounts:
        fields["discounts"] = discounts
        reduced = {d["price"] for d in discounts if d["type"] == "inna"}
        if len(reduced) == 1:
            fields["price_reduced"] = next(iter(reduced))
    if fields:
        fields["price_text"] = " / ".join(blocks)
    return fields


def _detail_image(html: str, event_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    event_id = re.search(r"-imp(\d+)\.html$", urlsplit(event_url).path)
    if event_id:
        image = _listing_image(None, _ld_events(soup).get(event_id[1]), event_url)
        if image:
            return image

    # Małe lub nieopisane obrazy Open Graph mogą być logotypem portalu.
    width = soup.select_one('meta[property="og:image:width"]')
    image = soup.select_one('meta[property="og:image"]')
    if width and image:
        pixels = width.get("content", "")
        if pixels.isdecimal() and int(pixels) >= 760:
            return _listing_image(None, {"image": image.get("content")}, event_url)
    return None


def _enrich_details(events: list[Event], start: date) -> None:
    end = (start + timedelta(days=DETAIL_DAYS - 1)).isoformat()
    first_day = start.isoformat()
    details: dict[str, tuple[dict, str | None]] = {}
    for event in events:
        if not event.date_from or event.date_from > end or (event.date_to or event.date_from) < first_day:
            continue
        url = urlsplit(event.source_url)
        if url.scheme != "https" or url.netloc != "www.trojmiasto.pl":
            continue
        if not re.fullmatch(r"/(?:imprezy|sport)/[^/]+-imp\d+\.html", url.path):
            continue
        detail_url = url._replace(query="", fragment="").geturl()
        if detail_url not in details:
            try:
                html = fetch(detail_url)
                details[detail_url] = (parse_detail_prices(html), _detail_image(html, detail_url))
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in {403, 429} or exc.response.status_code >= 500:
                    print(f"[trojmiasto] szczegóły biletów: HTTP {exc.response.status_code}; zostają ceny z listingu")
                    break
                details[detail_url] = ({}, None)
            except httpx.RequestError as exc:
                print(f"[trojmiasto] szczegóły biletów: {exc}; zostają ceny z listingu")
                break
        fields, image = details[detail_url]
        if image and event.image_url not in ORGANIZER_POSTERS.values():
            event.image_url = image
        if not fields or (event.is_free and not fields.get("is_free")):
            continue
        parsed = Event.model_validate({**event.model_dump(), **fields})
        for field in fields:
            setattr(event, field, getattr(parsed, field))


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


def _listing_image(img, ld: dict | None, event_url: str) -> str | None:
    """Wybierz największy wariant z listingu bez dodatkowych żądań."""
    variants = []
    if img:
        for srcset in (img.get("srcset"), img.get("data-srcset")):
            for entry in (srcset or "").split(","):
                parts = entry.split()
                if len(parts) != 2:
                    continue
                match = re.fullmatch(r"(\d+(?:\.\d+)?)([wx])", parts[1])
                if match:
                    variants.append((match[2] == "w", float(match[1]), parts[0]))

    metadata = (ld or {}).get("image")
    if not isinstance(metadata, list):
        metadata = [metadata]
    candidates = [url for _, _, url in sorted(variants, reverse=True)]
    candidates.extend(
        (image.get("contentUrl") or image.get("url")) if isinstance(image, dict) else image
        for image in metadata
    )
    if img:
        candidates.extend([img.get("data-src"), img.get("src")])
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            url = urljoin(event_url, candidate.strip())
            if urlsplit(url).scheme in {"http", "https"} and urlsplit(url).netloc:
                return url
    return None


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
            image_url=ORGANIZER_POSTERS.get(imp) or _listing_image(img, ld, url),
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
    events = list(seen.values())
    _enrich_details(events, start)
    return events


if __name__ == "__main__":
    evs = scrape(days=1)
    for e in evs[:5]:
        print(e.model_dump_json(indent=1)[:800])
    print(len(evs))
