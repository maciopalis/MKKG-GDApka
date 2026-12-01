"""Wspólne ustawienia testów. Uruchom z katalogu repo:  python -m pytest"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def no_transit(monkeypatch):
    """Planer bez rozkładu ZTM i bez prognozy: deterministycznie i bez sieci
    (dojazdy = szacunek z odległości, pogoda = „niedostępna”)."""
    from backend import transit, weather

    monkeypatch.setattr(transit, "find", lambda *a, **k: None)
    monkeypatch.setattr(transit, "status", lambda: {"loaded": [], "loading": [], "zip": False, "source_url": ""})
    monkeypatch.setattr(weather, "get_day", lambda day, *a, **k: {"available": False, "date": day, "hours": {}})
    monkeypatch.setattr(weather, "at_time", lambda *a, **k: None)


@pytest.fixture
def api(monkeypatch, tmp_path, no_transit):
    """Klient API z sesjami w katalogu tymczasowym (testy nie ruszają data/state/sessions.json)."""
    from fastapi.testclient import TestClient

    import backend.main as m

    monkeypatch.setattr(m, "SESSIONS", {})
    monkeypatch.setattr(m, "_sessions_file", tmp_path / "sessions.json")
    return TestClient(m.app), m  # bez `with`: nie startuje wątek odświeżania danych
