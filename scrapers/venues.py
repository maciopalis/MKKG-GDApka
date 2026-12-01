"""Katalog miejsc z danych wydarzeń i geokodowania."""
from __future__ import annotations

import hashlib
import re
import unicodedata

from backend.models import Accessibility, Event, Venue

NCK_CONTACT = "https://nck.org.pl/index.php/pl/kontakt"
NCK_PLACES = {
    "Ratusz Staromiejski": "Korzenna 33/35, Gdańsk",
    "Centrum św. Jana": "Świętojańska 50, Gdańsk",
}


def _words(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold().replace("ł", "l"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _address_key(address: str) -> str:
    address = re.sub(r"\b\d{2}-\d{3}\b", "", address)
    return re.sub(r"^ul ", "", _words(address))


def nck_place_names(label: str) -> list[str]:
    """Rozpoznaje pojedynczą siedzibę lub jawne połączenie obu w kalendarzu."""
    text = _words(label)
    names = [name for name in NCK_PLACES if re.search(rf"\bnck {_words(name)}\b", text)]
    if len(names) == 1 and not re.fullmatch(rf"(?:nck )?{_words(names[0])}", text):
        return []
    return names


def build_catalog(
    events: list[Event], venue_access: dict[str, Accessibility]
) -> dict[str, Venue]:
    groups: dict[tuple[str, str], list[Event]] = {}
    aliases = {
        (_words(alias), _address_key(address)): name
        for name, address in NCK_PLACES.items()
        for alias in (name, f"NCK - {name}", "NCK")
    }
    for event in events:
        event.venue_id = None
        if not event.venue_name or not event.address:
            continue
        address = _address_key(event.address)
        name = _words(event.venue_name)
        if not name or not re.search(r"\d", address):
            continue
        official = aliases.get((name, address))
        key = (_words(official) if official else name, address)
        groups.setdefault(key, []).append(event)

    catalog: dict[str, Venue] = {}
    for key, group in groups.items():
        name, address = key
        place_id = hashlib.sha256(f"{name}\n{address}".encode()).hexdigest()[:20]
        best = min(group, key=lambda e: (e.lat is None or e.lon is None, e.id))
        official = aliases.get(key)
        venue = Venue(
            id=place_id, name=official or best.venue_name,
            address=NCK_PLACES[official] if official else best.address,
            source_url=NCK_CONTACT if official else best.source_url,
            lat=best.lat, lon=best.lon, district=best.district,
            geo_source=best.geo_source, osm_url=best.osm_url,
        )
        # Udogodnienia wydarzenia (np. tłumacz PJM) nie opisują całego miejsca.
        access = [venue_access[e.id] for e in group if e.id in venue_access]
        if access:
            fields = ("step_free", "elevator", "toilet", "induction_loop")
            existing = max(access, key=lambda a: sum(getattr(a, field) is not None for field in fields))
            venue.accessibility = existing.model_copy(update={"notes": []})
        catalog[place_id] = venue
        for event in group:
            event.venue_id = place_id
    return catalog
