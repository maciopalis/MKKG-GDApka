# GDApka – Gdańsk na dziś

**„Tinder dla wolnego czasu”**: krótka ankieta → przesuwasz karty z prawdziwymi wydarzeniami w Gdańsku → z polubionych powstaje lista, mapa, a docelowo plan dnia.

## a) Jak uruchomić

Wymagany Python 3.11+ (Node nie jest potrzebny).

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env          # klucze opcjonalne na start
uvicorn backend.main:app --reload
```

Linux / macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # klucze opcjonalne na start
uvicorn backend.main:app --reload
```

Otwórz http://localhost:8000.

W repo jest gotowy `data/snapshot.json`, więc aplikacja działa od razu, także bez internetu.

**Dane aktualizują się same:** serwer w tle sprawdza co 10 min, czy snapshot jest starszy niż `REFRESH_HOURS` (domyślnie 6 h). Jeśli tak, uruchamia scrapery, geokoduje nowe adresy i podmienia dane w pamięci bez restartu. Gdy jakieś źródło nie odpowie, zostają jego poprzednie, wciąż aktualne rekordy. Godzina ostatniego pobrania jest w stopce aplikacji i w `/api/meta`. `REFRESH_HOURS=0` wyłącza odświeżanie.

Ręczne odświeżenie (kilka minut, bo pobieramy uprzejmie: 1 zapytanie/s i geokodowanie Nominatim 1/s):

```powershell
python -m scrapers.run_all --days 7     # Linux/macOS: python3 -m scrapers.run_all --days 7
```

### Testy

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

Testy (`tests/`) sprawdzają: parser poleceń zmiany planu (PL/UA/EN), ceny ze źródeł (bez zgadywania), planer (brak nakładania, dojazd i przerwy, budżet, kolizje i „Zamiast tego możesz”), wyszukiwanie połączeń ZTM (pomijane, gdy rozkład nie jest pobrany) oraz cały przepływ przez API na prawdziwym snapshocie. Uruchom je przed scaleniem zmian do `main`.

## b) Co to jest i dla kogo

Cyfrowy pomocnik mieszkańca Gdańska, który odpowiada na pytanie *„Mam trochę wolnego czasu. Co ciekawego mogę dziś zrobić?”*. Uwzględnia czas, punkt startu, budżet, zainteresowania i potrzeby (laska/wózek, bez przesiadek, dzieci, senior, język PL/UA/EN).

Myśleliśmy o konkretnych osobach: pani Krystyna (Orunia, laska), Kuba (student, 0 zł, od 18:00), rodzina Nowaków (dzieci, wózek, deszcz) i Olena (UA/EN).

## c) Nasze funkcjonalności

| Funkcja | Problem | Dla kogo |
|---|---|---|
| Swipe kart (gest + duże przyciski + strzałki na klawiaturze) | Lista 600 wydarzeń przytłacza; decyzja „tak/nie” jest prosta | wszyscy, zwłaszcza osoby słabiej obeznane z technologią |
| Ranking uczący się ze swipe'ów (deterministyczny, bez AI) | Propozycje lepiej pasują po kilku kartach | wszyscy |
| Uczciwe ceny i zniżki | Ceny i ulgi pokazujemy tylko, gdy podaje je źródło; w innym przypadku „brak danych o zniżce” | studenci, seniorzy, posiadacze Karty Mieszkańca |
| Dojazd i dystans od dzielnicy/przystanku/GPS | „Za daleko” to najczęstszy powód rezygnacji | pani Krystyna, rodziny |
| Duży tekst / tryb uproszczony, interfejs PL/UA/EN | Dostępność i bariera językowa | seniorzy, Olena |
| Plan wieczoru / całego dnia z polubionych | Z kilku „chcę” powstaje harmonogram: punkty się nie nakładają, z dojazdem (pieszo/komunikacją), przerwami, powrotem do domu i kosztem wobec budżetu; trasa na mapie | wszyscy, zwłaszcza rodziny i seniorzy |
| Propozycje „pasuje w wolny czas” | Plan z dwóch punktów ma luki – podpowiadamy wydarzenia, które się w nie zmieszczą (z dojazdem), dodawane jednym kliknięciem | wszyscy |
| „Nie zmieściło się” z powodem | Uczciwie mówimy, dlaczego coś odpadło: koliduje z X, nie zdążysz dojechać, brak godziny w źródle, ponad budżet | wszyscy |

Planer jest deterministyczny (ważone planowanie przedziałów z czasem dojazdu). Gotowy harmonogram dostaje **prawdziwe połączenia z rozkładu ZTM** (pieszo do przystanku → tramwaj/autobus, max 1 przesiadka, „bez przesiadek” z ankiety) i wyraźne „Wyjdź o …”. Źródła prawie nigdy nie podają godziny końca, więc czas trwania szacujemy według kategorii i oznaczamy „~ koniec szacunkowo”.

| Zmiana planu jednym zdaniem | „coś bliżej”, „bez wieczoru”, „taniej”, „za darmo”, „zamień 2”, „usuń pierwszy”, „od 14”, „dodaj coś”, „od nowa” – po polsku, ukraińsku lub angielsku, wpisane albo jednym przyciskiem. Parser jest deterministyczny (bez AI), a ten sam endpoint obsłuży agenta głosowego | wszyscy; szybkie przyciski dla osób, które nie chcą pisać |
| Zamiennik, gdy coś odpada | „Zamień” przy punkcie planu wstawia najlepiej dopasowane wydarzenie z tej samej luki czasowej | wszyscy |

Planowane: plan B na deszcz (Open-Meteo), plan tygodniowy, informacje o barierach z OSM, asystent głosowy ElevenLabs, wspólne wyjście.

## d) Źródła danych

| Źródło | Sposób | Uwagi |
|---|---|---|
| [Trójmiasto.pl – Imprezy](https://www.trojmiasto.pl/imprezy/) | HTML listingu dziennego (filtr: Gdańsk, „wstęp wolny”, „dla dzieci”) + schema.org JSON-LD | robots.txt zezwala na /imprezy/; nie używamy zablokowanych /_ajax/, /*.ical |
| [Gdański Archipelag Kultury](https://gak.gda.pl/kalendarz-wydarzen/) | HTML kalendarza + strony wydarzeń (data, godzina, wstęp, adres, dla kogo) | robots.txt bez ograniczeń |
| [Nadbałtyckie Centrum Kultury](https://www.nck.org.pl/pl/kalendarium) | HTML kalendarza (daty, godziny, lokalizacje) | wydarzenia w Gdańsku |
| [gdansk.pl – Wydarzenia](https://www.gdansk.pl/wydarzenia) | HTML listy + strony szczegółów | API portalu wymaga tokena z przeglądarki, więc go nie używamy |
| [Politechnika Gdańska – Wydarzenia](https://pg.edu.pl/wydarzenia) | HTML listy + strony wydarzeń (daty w `<time>`, godziny, schema.org Event) | wykłady, warsztaty, konferencje – często bezpłatne; JSON-LD podaje zawsze adres uczelni, więc adres wprost podany w opisie ma pierwszeństwo; ceny brak → „brak danych” |
| [Rozkład ZTM Gdańsk – GTFS](https://ckan.multimediagdansk.pl/dataset/tristar) (Otwarte Dane Gdańsk, CC-BY) | pobierany raz na dobę do `data/cache/` (poza repo), dzień wczytywany w tle (~2 s) | prawdziwe odjazdy, linie, przesiadki i pojazdy niskopodłogowe w planie dnia; bez rozkładu planer wraca do szacunku oznaczonego „szacunkowo” |
| [OpenStreetMap / Nominatim](https://nominatim.org/) | geokodowanie adresów i dzielnic | 1 zapytanie/s, cache w `data/geocache.json` |

Zdjęcia na ekranie powitalnym (`frontend/img/`, z Wikimedia Commons, bez zmian poza skalowaniem):
[Diego Delso – Długie Pobrzeże (DD 06)](https://commons.wikimedia.org/wiki/File:Calle_Dlugie_Pobrzeze,_Gdansk,_Polonia,_2013-05-20,_DD_06.jpg) i [(DD 08)](https://commons.wikimedia.org/wiki/File:Calle_Dlugie_Pobrzeze,_Gdansk,_Polonia,_2013-05-20,_DD_08.jpg), licencja [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0);
[Miha Peče – Długie Pobrzeże Street in Gdańsk](https://commons.wikimedia.org/wiki/File:D%C5%82ugie_Pobrze%C5%BCe_Street_in_Gda%C5%84sk.jpg), licencja [CC BY 4.0](https://creativecommons.org/licenses/by/4.0).
Neptun w asystencie głosowym (`frontend/img/neptune.jpg`, wycinek): [Felix55kerstan – Fontanna Neptuna Gdańsk](https://commons.wikimedia.org/wiki/File:Fontanna_Neptuna_Gdansk.jpg), [CC0](https://creativecommons.org/publicdomain/zero/1.0/).

Po odświeżeniu danych `/api/venues` zwraca katalog rozpoznanych miejsc. Wydarzenia wskazują je przez `venue_id`, jeśli nazwa i adres pozwalają na pewne dopasowanie.

Zasady: każde wydarzenie ma `source_url`. Pól, których źródło nie podaje (cena, zniżka, godzina, dostępność), **nie uzupełniamy**, tylko pokazujemy „brak danych”. Czas dojazdu to szacunek z odległości, oznaczony w aplikacji jako „szacunkowo”.

## Struktura

```
scrapers/   base.py (HTTP + cache + parsowanie cen), trojmiasto.py, gak.py, gdansk_pl.py, run_all.py
backend/    main.py (FastAPI), models.py (wspólny format), scoring.py (ranking), geo.py (Nominatim, dojazd)
frontend/   index.html, css/app.css, js/app.js, js/i18n.js   (bez kroku budowania)
data/       snapshot.json, districts.json, geocache.json
```
