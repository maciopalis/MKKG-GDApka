"""Geokodowanie (#17): zapytania do Nominatim budowane z adresu albo z nazwy miejsca. Bez sieci."""
from backend import geo


def test_address_from_source_goes_first():
    q = geo.address_candidates("ul. Dworska 29a, Brzeźno, Gdańsk", "GAK Brzeźno")
    assert q[0] == "Dworska 29a, Gdańsk"
    assert q[-1] == "GAK Brzeźno, Gdańsk"


def test_street_is_taken_from_venue_when_address_missing():
    """gdansk.pl: adres siedzi w nazwie miejsca – bierzemy ulicę z numerem, bez dopisków w nawiasach."""
    q = geo.address_candidates(None, "Fundacja LEKKOŚĆ, ul. Wita Stwosza 23 (III p.), Gdańsk Oliwa")
    assert q[0] == "Wita Stwosza 23, Gdańsk"
    assert q[-1] == "Fundacja LEKKOŚĆ, Gdańsk"
    assert not any("Gdańsk Oliwa, Gdańsk" in x for x in q)


def test_place_without_number_is_tried_only_without_street():
    assert geo.address_candidates(None, "Scena Jarmarku Bożonarodzeniowego, Targ Węglowy, Gdańsk") == [
        "Targ Węglowy, Gdańsk", "Scena Jarmarku Bożonarodzeniowego, Gdańsk"]
    # przy ulicy z numerem nie szukamy członu „Duża Scena” (mógłby trafić w inne miejsce)
    assert geo.address_candidates(None, "Teatr Wybrzeże, Duża Scena, ul. Św. Ducha 2, Gdańsk") == [
        "Św. Ducha 2, Gdańsk", "Teatr Wybrzeże, Gdańsk"]


def test_name_only_venue_is_not_shortened():
    assert geo.address_candidates(None, "Duża Scena w Gdańsku") == ["Duża Scena w Gdańsku, Gdańsk"]
    assert geo.address_candidates(None, None) == []


def test_locate_stops_at_first_hit(monkeypatch):
    asked = []

    def fake(q, **_):
        asked.append(q)
        return {"lat": 54.4, "lon": 18.6, "district": "Oliwa"} if q.startswith("Wita Stwosza") else None

    monkeypatch.setattr(geo, "geocode", fake)
    res = geo.locate(None, "Fundacja LEKKOŚĆ, ul. Wita Stwosza 23, Gdańsk")
    assert res["district"] == "Oliwa" and asked == ["Wita Stwosza 23, Gdańsk"]
