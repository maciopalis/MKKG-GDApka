"""Scraper PG: adres z opisu ma pierwszeństwo przed domyślnym adresem uczelni z JSON-LD."""
from scrapers.pg import _ADDR_RE, _times


def test_address_from_description():
    m = _ADDR_RE.search("Obrady zaplanowano na 3–4 grudnia w Kunszcie Wodnym, przy Targu Rakowym 11 w Gdańsku.")
    assert m and m.group(1).strip() == "Targu Rakowym 11"


def test_no_address_in_description():
    assert _ADDR_RE.search("Warsztat odbędzie się w budynku uczelni.") is None


def test_times_with_dot_and_colon():
    assert _times("09.00 - 18.00") == [(9, 0), (18, 0)]
    assert _times("17:00-19:00") == [(17, 0), (19, 0)]
    assert _times(None) == []
