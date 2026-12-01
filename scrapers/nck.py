"""Nadbałtyckie Centrum Kultury – publiczny kalendarz wydarzeń."""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from backend.models import Event
from scrapers.base import clean, fetch, local_iso, now_iso, parse_price
from scrapers.venues import NCK_PLACES, nck_place_names

SOURCE = "nck.org.pl"
CAL_URL = "https://www.nck.org.pl/pl/kalendarium"
MAX_PAGES = 5
_DATE = re.compile(r"(?:(\d{1,2})(?:\.(\d{1,2}))?\s*[-–]\s*)?(\d{1,2})[/.](\d{1,2})/(\d{4})")
_CLOCK = r"(?:[01]?\d|2[0-3]):[0-5]\d"
_HOURS = re.compile(rf"\bgodz\.?\s*({_CLOCK})(?:\s*([-–]|i|,)\s*({_CLOCK}))?", re.I)


def _dates(text: str) -> tuple[date, date] | None:
    match = _DATE.fullmatch(text)
    if not match:
        return None
    d1, m1, d2, m2, year = (int(value) if value else None for value in match.groups())
    try:
        first = date(year, m1 or m2, d1 or d2)
        last = date(year + int(bool(m1 and m1 > m2)), m2, d2)
    except ValueError:
        return None
    return (first, last) if first <= last else None


def _text(card, selector: str) -> str | None:
    el = card.select_one(selector)
    return clean(el.get_text(" ")) if el else None


def _local_time(day: date, clock: str) -> str:
    hours, minutes = map(int, clock.split(":"))
    return local_iso(day.isoformat(), hours, minutes)


def parse_calendar(html: str, fetched_at: str) -> tuple[list[Event], bool, date | None]:
    soup = BeautifulSoup(html, "html.parser")
    events: list[Event] = []
    latest = None
    for card in soup.select("article.c-event--teaser"):
        link = card.select_one("h2 a[href]")
        raw_dates = _text(card, ".c-event--teaser__date")
        dates = _dates(raw_dates or "")
        if not dates or not link:
            continue
        first, last = dates
        latest = max(last, latest) if latest is not None else last
        href = link["href"]
        match = re.fullmatch(r"/pl/wydarzenie/(\d+)/[^/?#]+/?", href)
        title = clean(link.get_text(" "))
        if not match or not title:
            continue

        label = _text(card, ".c-event--teaser__place")
        places = nck_place_names(label or "")
        if not places and not re.search(r"\bw Gdańsku\b|,\s*Gdańsk\b", label or "", re.I):
            continue
        venue = places[0] if len(places) == 1 else label
        address = NCK_PLACES[venue] if venue in NCK_PLACES else None

        summary = _text(card, ".c-event--teaser__desc")
        term = re.search(r"Termin:\s*(.*?)(?:Miejsce wydarzenia:|Wstęp:|$)", summary or "", re.I)
        hours = _HOURS.search(term[1]) if term else None
        clock, separator, last_clock = hours.groups() if hours else (None, None, None)
        tags = [el.get_text(" ", strip=True) for el in card.select(".c-event--teaser__tags li")]
        admission = re.search(
            r"Wstęp:\s*(wolny|bezpłatn\w*(?: bilety)?|(?:bilety\s+)?\d+(?:[,.]\d{1,2})?"
            r"(?:\s*[-–/]\s*\d+(?:[,.]\d{1,2})?)?\s*zł\b)", summary or "", re.I
        )
        price = parse_price(f"Wstęp {admission[1].replace('/', ' – ')}") if admission else {}
        if admission:
            price["price_text"] = admission[1]
        if price.get("is_free") is None and "wydarzenia bezpłatne" in tags:
            price["is_free"] = True
        img = card.select_one("img[src]")
        schedules = [(None, None)]
        if first == last and clock:
            if separator in {"i", ","}:
                schedules = [(clock, None), (last_clock, None)]
            else:
                schedules = [(clock, last_clock)]

        for start, end in schedules:
            start_at = _local_time(first, start) if start else None
            end_at = _local_time(first, end) if end else None
            stable_date = first.isoformat()
            events.append(Event(
                id=f"{SOURCE}:{match[1]}:{start_at or stable_date}",
                source=SOURCE, source_url=urljoin(CAL_URL, href), fetched_at=fetched_at,
                title=title, description=summary, date_from=stable_date, date_to=last.isoformat(),
                start=start_at, end=end_at if end_at and end_at > start_at else None,
                time_text=hours[0] if hours else None,
                venue_name=venue, address=address, tags=tags,
                image_url=urljoin(CAL_URL, img["src"]) if img else None,
                **{k: v for k, v in price.items() if v is not None},
            ))
    return events, soup.select_one('a[rel="next"]') is not None, latest


def scrape(days: int = 7, start: date | None = None) -> list[Event]:
    start = start or date.today()
    first, last = start.isoformat(), (start + timedelta(days=days - 1)).isoformat()
    fetched_at = now_iso()
    events: dict[str, Event] = {}
    for page in range(MAX_PAGES):
        try:
            html = fetch(CAL_URL, params={"page": page} if page else None)
        except httpx.HTTPError as exc:
            if page == 0:
                raise
            print(f"[{SOURCE}] pominięto kolejne strony: {exc}")
            break
        batch, more, latest = parse_calendar(html, fetched_at)
        for event in batch:
            if event.date_from <= last and event.date_to >= first:
                events[event.id] = event
        if not more or (latest is not None and latest < start):
            break
    print(f"[{SOURCE}] {len(events)} rekordów")
    return list(events.values())
