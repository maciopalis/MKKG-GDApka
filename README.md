# MKKG – Gdańsk na dziś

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

Otwórz http://localhost:8000.

W repo jest gotowy `data/snapshot.json`, więc aplikacja działa od razu. Odświeżenie danych z prawdziwych źródeł (kilka minut, bo pobieramy uprzejmie: 1 zapytanie/s i geokodowanie Nominatim 1/s):

```powershell
python -m scrapers.run_all --days 7
```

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

Planer jest deterministyczny (ważone planowanie przedziałów z czasem dojazdu). Źródła prawie nigdy nie podają godziny końca, więc czas trwania szacujemy według kategorii i oznaczamy „~ koniec szacunkowo”.

Planowane: plan B na deszcz (Open-Meteo), zmiana planu poleceniem („coś bliżej”, „bez wieczoru”), plan tygodniowy, asystent głosowy ElevenLabs, wspólne wyjście.

## d) Źródła danych

| Źródło | Sposób | Uwagi |
|---|---|---|
| [Trójmiasto.pl – Imprezy](https://www.trojmiasto.pl/imprezy/) | HTML listingu dziennego (filtr: Gdańsk, „wstęp wolny”, „dla dzieci”) + schema.org JSON-LD | robots.txt zezwala na /imprezy/; nie używamy zablokowanych /_ajax/, /*.ical |
| [Gdański Archipelag Kultury](https://gak.gda.pl/kalendarz-wydarzen/) | HTML kalendarza + strony wydarzeń (data, godzina, wstęp, adres, dla kogo) | robots.txt bez ograniczeń |
| [gdansk.pl – Wydarzenia](https://www.gdansk.pl/wydarzenia) | HTML listy + strony szczegółów | API portalu wymaga tokena z przeglądarki, więc go nie używamy |
| [OpenStreetMap / Nominatim](https://nominatim.org/) | geokodowanie adresów i dzielnic | 1 zapytanie/s, cache w `data/geocache.json` |

Zasady: każde wydarzenie ma `source_url`. Pól, których źródło nie podaje (cena, zniżka, godzina, dostępność), **nie uzupełniamy**, tylko pokazujemy „brak danych”. Czas dojazdu to szacunek z odległości, oznaczony w aplikacji jako „szacunkowo”.

## Struktura

```
scrapers/   base.py (HTTP + cache + parsowanie cen), trojmiasto.py, gak.py, gdansk_pl.py, run_all.py
backend/    main.py (FastAPI), models.py (wspólny format), scoring.py (ranking), geo.py (Nominatim, dojazd)
frontend/   index.html, css/app.css, js/app.js, js/i18n.js   (bez kroku budowania)
data/       snapshot.json, districts.json, geocache.json
```
