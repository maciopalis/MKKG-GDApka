# GDApka – Gdańsk na dziś

GDApka pomaga znaleźć wydarzenia w Gdańsku i ułożyć z nich plan dnia. Po krótkiej ankiecie lub rozmowie z asystentem wybierasz wydarzenia na kartach lub mapie. Plan uwzględnia godziny, budżet, dojazdy i przerwy oraz może zaproponować wariant na deszcz.

## a) Jak uruchomić

### Wersja konkursowa w przeglądarce

Jeśli wolisz uruchomić GDApkę bez pobierania repozytorium i instalowania Pythona, otwórz publiczny link https://abilities-lab-compressed-obligation.trycloudflare.com/. Link działa na komputerze i telefonie. Aby skorzystać z asystenta głosowego, pozwól przeglądarce użyć mikrofonu.

**Dostęp przez link wyłączymy po zakończeniu konkursu.** GDApkę nadal będzie można uruchomić lokalnie z repozytorium.

### Uruchomienie lokalne

Wymagany Python 3.11 lub nowszy. Jeśli masz już repozytorium, przejdź do jego katalogu. W przeciwnym razie pobierz je poleceniami:

```bash
git clone https://github.com/maciopalis/MKKG-GDApka.git
cd MKKG-GDApka
```

Na Windowsie otwórz PowerShell w katalogu repozytorium i uruchom:

```powershell
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -3 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
$env:REFRESH_HOURS = "0"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app
```

Na Linuxie lub macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
REFRESH_HOURS=0 .venv/bin/python -m uvicorn backend.main:app
```

Otwórz [http://localhost:8000](http://localhost:8000). Aplikacja użyje zapisanych wydarzeń z `data/snapshot.json`. Powyższe polecenia wyłączają automatyczne scrapowanie. Mapa, zdjęcia ze źródeł, prognoza, pobranie rozkładu i rozmowa głosowa korzystają z usług online.

**Asystent głosowy jest opcjonalny.** Do uruchomienia rozmowy wpisz `ELEVENLABS_API_KEY` i `ELEVENLABS_AGENT_ID` we własnym `.env`. Jeśli konfigurujesz nowego agenta, uruchom skrypt `scripts/setup_elevenlabs_agent.py` interpreterem z `.venv`, a następnie zrestartuj backend. Klucz API pozostaje na serwerze. Przeglądarka otrzymuje podpisany adres sesji. Zobacz [instrukcję konfiguracji ElevenLabs](docs/elevenlabs.md).

### Odświeżanie wydarzeń

Aby pobrać wydarzenia na kolejne 7 dni, zatrzymaj serwer i uruchom z katalogu repozytorium:

```powershell
.\.venv\Scripts\python.exe -m scrapers.run_all --days 7
```

Na Linuxie i macOS użyj `.venv/bin/python -m scrapers.run_all --days 7`. Po odświeżeniu uruchom ponownie aplikację. Datę danych widać w stopce i w `/api/meta`. Aby włączyć odświeżanie w tle, ustaw dodatnią wartość `REFRESH_HOURS` zamiast `0`.

### Udostępnienie linku przez zespół

Na Linuxie można użyć `bash scripts/tunnel.sh` po zainstalowaniu zależności aplikacji. Na Windowsie uruchom backend i w drugim terminalu, z zainstalowanym `cloudflared`, wykonaj:

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

Udostępnij publiczny adres HTTPS wypisany przez tunel. Link jest tymczasowy i może się zmienić po restarcie tunelu. Po konkursie zamknij tunel, żeby wyłączyć dostęp online.

### Testy

Na Windowsie:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

Na Linuxie i macOS użyj `.venv/bin/python` zamiast `.\.venv\Scripts\python.exe`. Testy obejmują m.in. import z zapisanych stron, API, planowanie, kolizje, budżet i osiągalność wydarzeń. Testy połączeń ZTM wymagają pobranego rozkładu.

## b) Co to jest i dla kogo

Cyfrowy pomocnik mieszkańca Gdańska, który odpowiada na pytanie *„Mam trochę wolnego czasu. Co ciekawego mogę dziś zrobić?”*. Uwzględnia czas, punkt startu, budżet, zainteresowania i potrzeby (laska/wózek, bez schodów, bez przesiadek, dzieci, senior, język interfejsu PL/EN). Pierwsze propozycje są po 2 kliknięciach – ankietę można pominąć.

Myśleliśmy o konkretnych osobach: pani Krystyna (Orunia, laska), Kuba (student, 0 zł, od 18:00), rodzina Nowaków (dzieci, wózek, deszcz) i Olena (korzysta z angielskiego interfejsu).

## c) Nasze funkcjonalności

**Od pytania do propozycji**

| Funkcja | Problem | Dla kogo |
|---|---|---|
| Swipe kart (gest + duże przyciski + strzałki na klawiaturze, „Cofnij”) | Lista kilkuset wydarzeń przytłacza; decyzja „tak/nie” jest prosta | wszyscy, zwłaszcza osoby słabiej obeznane z technologią |
| Ranking uczący się ze swipe'ów (deterministyczny, bez AI) | Propozycje lepiej pasują po kilku kartach | wszyscy |
| Tylko wydarzenia, na które zdążysz | Karta o 22:00 po drugiej stronie miasta przy wolnym od 22:00 jest bezużyteczna – gdy znamy obie lokalizacje, filtrujemy propozycje na podstawie początku okna i szacowanego dojazdu | wszyscy |
| Dowolny dzień z 7 albo cały tydzień | „Gdzie mogę pójść w tym tygodniu?” – plan na każdy dzień i suma kosztów | Olena, rodziny |
| Mapa wydarzeń (jedna pinezka na wydarzenie danego dnia, pozostałe pory w szczegółach) | Widać, co jest blisko | wszyscy |
| Kalendarz wybranych (.ics + Google Calendar) | Plan ląduje w telefonie | wszyscy |
| Szybka zmiana ustawień 📅 📍 💰 przy kartach i planie | Bez wchodzenia do profilu | wszyscy |

**Plan dnia (C1)**

| Funkcja | Problem | Dla kogo |
|---|---|---|
| Plan wieczoru / dnia / tygodnia z wybranych | Z kilku „chcę” powstaje harmonogram: punkty się nie nakładają, z przerwami (posiłek), powrotem do domu i kosztem wobec budżetu; trasa na mapie | wszyscy |
| Prawdziwa komunikacja ZTM | Dojazd z rozkładu GTFS: pieszo do przystanku → tramwaj/autobus (trasa po ulicach), max 1 przesiadka, pojazdy niskopodłogowe, wyraźne „Wyjdź o …”. Bez połączenia – szacunek oznaczony „szacunkowo” i link do trasy w mapach | pani Krystyna („bez przesiadek”), Kuba |
| Zmiana planu jednym zdaniem | „coś bliżej”, „bez wieczoru”, „taniej”, „za darmo”, „zamień 2”, „usuń pierwszy”, „od 14”, „dodaj coś”, „od nowa” – polecenie można wpisać albo powiedzieć po polsku do asystenta głosowego (`modify_plan`). Plan i mapa aktualizują się w trakcie rozmowy. Gdy zmiana usunęłaby cały plan, plan zostaje i aplikacja mówi dlaczego | wszyscy |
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
| Asystent głosowy ElevenLabs (C2) | Rozmowa po polsku zamiast ankiety: agent sam woła nasze narzędzia (`save_profile`, `search`, `plan_day/evening/week`, `modify_plan`, `travel_time`, `set_start`, `like_event`, …), dopytuje o braki, daje sobie przerwać, a karty, plan i mapa trasy zmieniają się na ekranie w trakcie rozmowy. Dla seniorów i w trybie ułatwionego dostępu mówi wolniej i krócej | osoby, którym łatwiej mówić niż klikać |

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

Zasady: każde wydarzenie ma `source_url`. Pól, których źródło nie podaje (cena, zniżka, godzina, dostępność), **nie uzupełniamy**, tylko pokazujemy „brak danych”. Czas dojazdu pochodzi z rozkładu ZTM, gdy dostępne jest połączenie. Szacunki aplikacja oznacza jako „szacunkowo”.

## Struktura

```
scrapers/   base.py (HTTP + cache + parsowanie cen), trojmiasto.py, gak.py, gdansk_pl.py, nck.py, pg.py,
            osm_access.py (bariery z OSM), venues.py (katalog miejsc), run_all.py (scalanie, deduplikacja, geokodowanie)
backend/    main.py (FastAPI), models.py (wspólny format), scoring.py (ranking, osiągalność), planner.py (plan dnia),
            commands.py (polecenia „coś bliżej”…), transit.py (rozkład ZTM GTFS), weather.py (Open-Meteo),
            geo.py (Nominatim, szacunek dojazdu), streets.py (trasy po ulicach)
frontend/   index.html, css/app.css, js/app.js, js/i18n.js, js/voice.js (asystent)   (bez kroku budowania)
scripts/    setup_elevenlabs_agent.py (prompt i narzędzia agenta), tunnel.sh (tymczasowy link HTTPS)
tests/      pytest – patrz „Testy”
data/       snapshot.json, districts.json, geocache.json
```
