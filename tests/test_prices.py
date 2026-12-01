"""Ceny: tylko to, co wprost wynika z tekstu źródła – nic nie zgadujemy (zasada z zadania)."""
from scrapers.base import parse_price


def test_range():
    p = parse_price("bilety 109 - 139 zł")
    assert (p["price_min"], p["price_max"]) == (109.0, 139.0)
    assert p["is_free"] is False
    assert p.get("price_normal") is None  # zakres to nie jest cena normalna
    assert p.get("price_reduced") is None


def test_free_entry():
    p = parse_price("wstęp wolny")
    assert p["is_free"] is True
    assert p["price_min"] == 0.0


def test_free_variants():
    for text in ("Wstęp bezpłatny", "wydarzenie bezpłatne", "darmowe"):
        assert parse_price(text)["is_free"] is True, text


def test_normal_and_reduced():
    p = parse_price("bilety 240 zł, ulgowy 230 zł")
    assert p["price_normal"] == 240.0
    assert p["price_reduced"] == 230.0


def test_single_price():
    p = parse_price("21 zł")
    assert p["price_normal"] == 21.0 and p["price_min"] == p["price_max"] == 21.0


def test_no_price_text_means_no_data():
    p = parse_price(None)
    assert p.get("price_min") is None and p.get("is_free") is None
    p = parse_price("bilety w kasie")
    assert p.get("price_min") is None and p.get("is_free") is None


def test_source_text_is_kept():
    assert parse_price("bilety 5 - 30 zł")["price_text"] == "bilety 5 - 30 zł"
