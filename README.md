# GDApka – Gdańsk na dziś

**„Tinder dla wolnego czasu”**: krótka ankieta (albo rozmowa z asystentem głosowym) → przesuwasz karty z prawdziwymi wydarzeniami w Gdańsku → dostajesz plan dnia z godzinami, dojazdem ZTM, przerwami i planem B na deszcz.

## a) Jak uruchomić

Wymagany Python 3.11+.

```powershell
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -3 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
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

**Asystent głosowy (opcjonalnie):** wpisz `ELEVENLABS_API_KEY` i `ELEVENLABS_AGENT_ID` do `.env`, raz uruchom `python scripts/setup_elevenlabs_agent.py` (prompt i narzędzia agenta) i zrestartuj serwer. Szczegóły: [docs/elevenlabs.md](docs/elevenlabs.md). Klucz zostaje na serwerze – przeglądarka dostaje tylko jednorazowy podpisany adres rozmowy. Mikrofon działa na `localhost` albo przez `https` (np. tunel `cloudflared tunnel --url http://localhost:8000`). Bez kluczy cała reszta aplikacji działa normalnie.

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

Testy (`tests/`) sprawdzają: parser poleceń zmiany planu (PL/UA/EN), ceny ze źródeł (bez zgadywania), pomijanie odwołanych wydarzeń, importery (na zapisanych stronach, bez internetu), geokodowanie, planer (brak nakładania, dojazd i przerwy, budżet, kolizje, „Zamiast tego możesz”, plan B na deszcz), tylko osiągalne wydarzenia, wyszukiwanie połączeń ZTM z przesiadką (pomijane, gdy rozkład nie jest pobrany) oraz cały przepływ przez API na prawdziwym snapshocie. Uruchom je przed scaleniem zmian do `main`.

### Publiczny link (bez instalowania czegokolwiek u odbiorcy)

```bash
bash scripts/tunnel.sh
```

Skrypt uruchamia serwer i tunel Cloudflare (bez konta) i wypisuje link `https://….trycloudflare.com`, który działa na
każdym telefonie i komputerze – razem z asystentem głosowym (mikrofon wymaga https). Klucz ElevenLabs zostaje na
komputerze z serwerem. Komputer musi być włączony; po ponownym uruchomieniu link jest inny. Każda rozmowa
z asystentem zużywa kredyty ElevenLabs właściciela klucza.

## b) Co to jest i dla kogo

Cyfrowy pomocnik mieszkańca Gdańska, który odpowiada na pytanie *„Mam trochę wolnego czasu. Co ciekawego mogę dziś zrobić?”*. Uwzględnia czas, punkt startu, budżet, zainteresowania i potrzeby (laska/wózek, bez schodów, bez przesiadek, dzieci, senior, język interfejsu PL/EN). Pierwsze propozycje są po 2 kliknięciach – ankietę można pominąć.

Myśleliśmy o konkretnych osobach: pani Krystyna (Orunia, laska), Kuba (student, 0 zł, od 18:00), rodzina Nowaków (dzieci, wózek, deszcz) i Olena (UA/EN).

## c) Nasze funkcjonalności

**Od pytania do propozycji**

| Funkcja | Problem | Dla kogo |
|---|---|---|
| Swipe kart (gest + duże przyciski + strzałki na klawiaturze, „Cofnij”) | Lista kilkuset wydarzeń przytłacza; decyzja „tak/nie” jest prosta | wszyscy, zwłaszcza osoby słabiej obeznane z technologią |
| Ranking uczący się ze swipe'ów (deterministyczny, bez AI) | Propozycje lepiej pasują po kilku kartach | wszyscy |
| Tylko wydarzenia, na które zdążysz | Karta o 22:00 po drugiej stronie miasta przy wolnym od 22:00 jest bezużyteczna – pokazujemy tylko te, na które da się dojechać (start okna + dojazd) | wszyscy |
| Dowolny dzień z 7 albo cały tydzień | „Gdzie mogę pójść w tym tygodniu?” – plan na każdy dzień i suma kosztów | Olena, rodziny |
| Mapa wydarzeń (jedna pinezka na wydarzenie, pozostałe godziny w opisie) | Widać, co jest blisko | wszyscy |
| Kalendarz wybranych (.ics + Google Calendar) | Plan ląduje w telefonie | wszyscy |
| Szybka zmiana ustawień 📅 📍 💰 przy kartach i planie | Bez wchodzenia do profilu | wszyscy |

**Plan dnia (C1)**

| Funkcja | Problem | Dla kogo |
|---|---|---|
| Plan wieczoru / dnia / tygodnia z wybranych | Z kilku „chcę” powstaje harmonogram: punkty się nie nakładają, z przerwami (posiłek), powrotem do domu i kosztem wobec budżetu; trasa na mapie | wszyscy |
| Prawdziwa komunikacja ZTM | Dojazd z rozkładu GTFS: pieszo do przystanku → tramwaj/autobus (trasa po ulicach), max 1 przesiadka, pojazdy niskopodłogowe, wyraźne „Wyjdź o …”. Bez połączenia – szacunek oznaczony „szacunkowo” i link do trasy w mapach | pani Krystyna („bez przesiadek”), Kuba |
| Zmiana planu jednym zdaniem | „coś bliżej”, „bez wieczoru”, „taniej”, „za darmo”, „zamień 2”, „usuń pierwszy”, „od 14”, „dodaj coś”, „od nowa” – wystarczy powiedzieć to asystentowi głosowemu (narzędzie `modify_plan`), a plan i mapa zmieniają się na żywo w trakcie rozmowy; PL/UA/EN. Gdy zmiana usunęłaby cały plan, plan zostaje i aplikacja mówi dlaczego | wszyscy |
| Kolizje od razu przy „Chcę” | Czerwony pasek „Kolizja w czasie” (nakłada się / nie zdążysz dojechać) z wyborem: „Usuń kolidujące, zostaw nowe” / „Usuń nowe, zostaw wcześniejsze” / „Zostaw wszystkie”; nic nie blokuje – plan sam wybiera | wszyscy |
| „Zamiast tego możesz” i „Nie zmieściło się” z powodem | Uczciwie mówimy, co odpadło i dlaczego (kolizja, dojazd, brak godziny w źródle, budżet); alternatywę wybierasz jednym kliknięciem | wszyscy |
| Propozycje w luki planu | Wydarzenia, które zmieszczą się między punktami (z dojazdem), dodawane jednym kliknięciem | wszyscy |
| Budżet na wyjście, budżet miesięczny i ceny ze zniżkami | Ile zostało; „jak wrócić do budżetu” – co usunąć. Ceny i ulgi (student, Karta Mieszkańca, senior) tylko, gdy podaje je źródło | Kuba, studenci, seniorzy |

**Plan B, dostępność, asystent**

| Funkcja | Problem | Dla kogo |
|---|---|---|
| Plan B na deszcz (C4) | Prognoza Open-Meteo dla każdego punktu; tryb deszczowy układa plan z wydarzeń pod dachem, „Zamień” podsuwa zamiennik, gdy coś odpada | rodzina Nowaków |
| Bariery (C3) | Schody, winda, toaleta, pętla indukcyjna – tylko z OpenStreetMap albo z tekstu źródła (z cytatem); inaczej „brak danych” | pani Krystyna, rodziny z wózkiem |
| Tryb ułatwionego dostępu, interfejs PL/EN | Jedno ustawienie: większy tekst, duże przyciski i wolniejsze tempo asystenta; interfejs po polsku i angielsku | seniorzy, Olena |
| Asystent głosowy ElevenLabs (C2) | Rozmowa po polsku zamiast ankiety: agent sam woła nasze narzędzia (`save_profile`, `search`, `plan_day/evening/week`, `modify_plan`, `travel_time`, `set_start`, `like_event`, …), dopytuje o braki, daje sobie przerwać, a karty, plan i mapa trasy zmieniają się na ekranie w trakcie rozmowy. Dla seniorów i w trybie „Duży tekst” mówi wolniej i krócej | osoby, którym łatwiej mówić niż klikać |

Planer jest deterministyczny (ważone planowanie przedziałów z czasem dojazdu) – AI nie wybiera ani nie dopisuje wydarzeń. Źródła rzadko podają godzinę końca, więc czas trwania szacujemy według kategorii i oznaczamy „~ koniec szacunkowo”.

## d) Źródła danych

| Źródło | Sposób | Uwagi |
|---|---|---|
| [Trójmiasto.pl – Imprezy](https://www.trojmiasto.pl/imprezy/) | HTML listingu dziennego (filtr: Gdańsk, „wstęp wolny”, „dla dzieci”, listingi kategorii) + schema.org JSON-LD + ceny ze stron wydarzeń | robots.txt zezwala na /imprezy/; nie używamy zablokowanych /_ajax/, /*.ical |
| [Gdański Archipelag Kultury](https://gak.gda.pl/kalendarz-wydarzen/) | HTML kalendarza + strony wydarzeń (data, godzina, wstęp, adres, dla kogo) | robots.txt bez ograniczeń |
| [Nadbałtyckie Centrum Kultury](https://www.nck.org.pl/pl/kalendarium) | HTML kalendarza (daty, godziny, lokalizacje) | wydarzenia w Gdańsku |
| [gdansk.pl – Wydarzenia](https://www.gdansk.pl/wydarzenia) | HTML listy + strony szczegółów | API portalu wymaga tokena z przeglądarki, więc go nie używamy |
| [Politechnika Gdańska – Wydarzenia](https://pg.edu.pl/wydarzenia) | HTML listy + strony wydarzeń (daty w `<time>`, godziny, schema.org Event) | wykłady, warsztaty, konferencje – często bezpłatne; JSON-LD podaje zawsze adres uczelni, więc adres wprost podany w opisie ma pierwszeństwo; ceny brak → „brak danych” |
| [Rozkład ZTM Gdańsk – GTFS](https://ckan.multimediagdansk.pl/dataset/tristar) (Otwarte Dane Gdańsk, CC-BY) | pobierany raz na dobę do `data/cache/` (poza repo), dzień wczytywany w tle (~2 s) | prawdziwe odjazdy, linie, przesiadki i pojazdy niskopodłogowe w planie dnia; bez rozkładu planer wraca do szacunku oznaczonego „szacunkowo” |
| [OpenStreetMap / Nominatim](https://nominatim.org/) | geokodowanie adresów i dzielnic (także adresu wpisanego w nazwę miejsca) | 1 zapytanie/s, cache w `data/geocache.json` |
| [OpenStreetMap API](https://wiki.openstreetmap.org/wiki/API_v0.6) | tagi `wheelchair`, `toilets:wheelchair`, `elevator`, `hearing_loop`, `indoor` miejsc wydarzeń | bariery i „pod dachem” tylko z tagów; brak tagu → „brak danych” |
| [Open-Meteo](https://open-meteo.com/) | prognoza godzinowa (temperatura, opad) | plan B na deszcz; bez klucza |
| [routing.openstreetmap.de (OSRM)](https://routing.openstreetmap.de/) | trasy piesze po ulicach na mapie | tylko do rysowania dojść; czasy dojazdu z rozkładu ZTM albo szacunku |

Zdjęcia na ekranie powitalnym (`frontend/img/hero-4…6`, z Wikimedia Commons, bez zmian poza skalowaniem):
[Andrzej Otrębski – Gdańsk, jarmark świąteczny](https://commons.wikimedia.org/wiki/File:Gdansk_jarmark_swiateczny_1.jpg) i [MOs810 – Christmas market Gdańsk 2015](https://commons.wikimedia.org/wiki/File:Christmas_market_Gdansk_2015.JPG), licencja [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0);
[stockpressphoto.eu – Baltic Sail Gdańsk 2020](https://commons.wikimedia.org/wiki/File:Baltic_Sail_Gda%C5%84sk_2020.jpg), licencja [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0).
Neptun w asystencie głosowym (`frontend/img/neptune.jpg`, wycinek): [Felix55kerstan – Fontanna Neptuna Gdańsk](https://commons.wikimedia.org/wiki/File:Fontanna_Neptuna_Gdansk.jpg), [CC0](https://creativecommons.org/publicdomain/zero/1.0/).

Po odświeżeniu danych `/api/venues` zwraca katalog rozpoznanych miejsc. Wydarzenia wskazują je przez `venue_id`, jeśli nazwa i adres pozwalają na pewne dopasowanie.

Odwołane wydarzenia (tytuł „odwołane”) i duplikaty z kilku źródeł pomijamy; przy duplikacie zostaje link do każdego źródła.

Zasady: każde wydarzenie ma `source_url`. Pól, których źródło nie podaje (cena, zniżka, godzina, dostępność), **nie uzupełniamy**, tylko pokazujemy „brak danych”. Czas dojazdu to szacunek z odległości, oznaczony w aplikacji jako „szacunkowo”.

## Struktura

```
scrapers/   base.py (HTTP + cache + parsowanie cen), trojmiasto.py, gak.py, gdansk_pl.py, nck.py, pg.py,
            osm_access.py (bariery z OSM), venues.py (katalog miejsc), run_all.py (scalanie, deduplikacja, geokodowanie)
backend/    main.py (FastAPI), models.py (wspólny format), scoring.py (ranking, osiągalność), planner.py (plan dnia),
            commands.py (polecenia „coś bliżej”…), transit.py (rozkład ZTM GTFS), weather.py (Open-Meteo),
            geo.py (Nominatim, szacunek dojazdu), streets.py (trasy po ulicach)
frontend/   index.html, css/app.css, js/app.js, js/i18n.js, js/voice.js (asystent)   (bez kroku budowania)
scripts/    setup_elevenlabs_agent.py (prompt i narzędzia agenta ElevenLabs)
tests/      pytest – patrz „Testy”
data/       snapshot.json, districts.json, geocache.json
```
